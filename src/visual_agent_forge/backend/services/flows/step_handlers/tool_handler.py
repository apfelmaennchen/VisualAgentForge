"""
Visual Agent Forge - Tool Step Handler
======================================
Calls one tool without a model: the step's inputs are its arguments. The
call goes through the ToolExecutor like an agent's, so it gets the same
argument checks, context (project, the flow's session), safety rules
(path_resolver, http_utils) and tool call log; a tool tried in a chat
works the same in a flow.

The result is the tool's value: data from tools that offer it (they get
`_json_output`, which models never see; their data_note says what it
holds), JSON text read back (e.g. knowledge_file_outline), otherwise its
text. A tool error fails the step.

Approvals: there is no job with an approval card here. A tool that needs
approval (sending or deleting mail, API calls other than GET) runs only
with `approve: true` on the step; the call is written in the flow, and a
review step before it lets a person see what will happen.

Tools marked `in_flows=False` (skills, sub agents: they help a model
think) are refused; an agent step does their job.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.tools import get_all_tools_map
from visual_agent_forge.backend.forge.tools.tool_executor import (
    APPROVE_KEY,
    JSON_OUTPUT_KEY,
    TOOL_LOG_KEY,
    ToolExecutor,
)
from visual_agent_forge.backend.services.approval_service import ApprovalDecision
from visual_agent_forge.backend.services.db_services import get_next_turn_index, save_script_turn
from visual_agent_forge.backend.services.flows.step_handlers.base import BaseStepHandler, FlowExecutionContext
from visual_agent_forge.backend.services.tool_call_log import make_tool_logger
from visual_agent_forge.schemas.flows import FlowStep


def flow_agent_id(flow_id: str) -> str:
    """Who calls the tool: private memory facts of a tool step belong to its flow."""
    return f"flow:{flow_id}"


class ToolStepHandler(BaseStepHandler):
    async def execute(
        self,
        step: FlowStep,
        step_index: int,
        context: FlowExecutionContext,
        resolved_inputs: dict[str, Any],
    ) -> Any:
        name = str(step.tool or "")
        tool = get_all_tools_map().get(name)
        if tool is None:
            raise ValueError(f"Tool step '{step.id}': there is no tool '{name}'.")
        if not getattr(tool, "in_flows", True):
            # Written by hand past the check: skills and sub agents need a model
            note = getattr(tool, "flow_note", None) or "it only helps a model."
            raise ValueError(f"Tool step '{step.id}': '{name}' is not for flows: {note}")

        project = context.project
        agent_id = flow_agent_id(context.flow_config.id)
        call_id = f"{context.run.execution_id}/{context.path_for(step.id)}"
        tool_context: dict[str, Any] = {
            "_project": project,
            "_session_id": context.session_id,
            "_work_dir": project.workbench_dir,
            "_agent_id": agent_id,
            "_job_id": call_id,
            "_flow_exec_id": context.run.execution_id,
            # Flows get data from the tools that offer it (see data_note)
            JSON_OUTPUT_KEY: True,
            TOOL_LOG_KEY: make_tool_logger(project.db_path, {
                "session_id": context.session_id,
                "job_id": call_id,
                "agent_id": agent_id,
                "flow_exec_id": context.run.execution_id,
            }),
        }
        if step.approve:
            # The flow's author approved the call by writing it (see above)
            tool_context[APPROVE_KEY] = lambda _tool, _args, _reason=None: ApprovalDecision(approved=True, status="approved_by_flow")

        executor = ToolExecutor([tool], context=tool_context)
        result = await asyncio.to_thread(executor.execute, name, dict(resolved_inputs))
        if result.is_error:
            if "needs a person's approval" in result and not step.approve:
                raise PermissionError(
                    f"'{name}' needs a person's approval: set 'approve: true' on step '{step.id}' "
                    "and put a review step before it, so a person sees what will happen."
                )
            raise RuntimeError(str(result))

        if project.db_path:
            await asyncio.to_thread(self._record, project.db_path, context.session_id, name,
                                    str(result), resolved_inputs)
        return result.data

    @staticmethod
    def _record(db_path: Any, session_id: str, name: str, output: str, inputs: dict[str, Any]) -> None:
        """The call in the session history, like a script step (the agents'
        session_history tools see it)."""
        db = get_session_by_path(db_path)
        try:
            save_script_turn(
                db=db, session_id=session_id, turn_index=get_next_turn_index(db, session_id),
                script_name=f"tool {name}", output=output,
                steps_data=[{"type": "tool_execution", "tool": name,
                             "inputs": json.loads(json.dumps(inputs, default=str))}],
            )
            db.commit()
        except Exception as err:
            db.rollback()
            logger.error(f"Could not save the tool step '{name}' in session '{session_id}': {err}")
        finally:
            db.close()
