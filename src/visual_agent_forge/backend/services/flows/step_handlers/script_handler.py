"""
Visual Agent Forge - Script Step Handler
========================================
Delegates script step executions to ScriptExecService and persists outputs in SQLite.
"""

from __future__ import annotations

import json
from typing import Any
from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.schemas.flows import FlowStep
from visual_agent_forge.backend.services.db_services import (
    get_next_turn_index,
    save_script_turn,
)
from visual_agent_forge.backend.services.flows.script_execution_service import (
    ScriptExecService,
)
from visual_agent_forge.backend.services.flows.step_handlers.base import (
    BaseStepHandler,
    FlowExecutionContext,
)


class ScriptStepHandler(BaseStepHandler):
    """Executes Python script steps and logs execution turns."""

    def __init__(
        self, script_exec_service: ScriptExecService | None = None
    ) -> None:
        self.script_exec_service = script_exec_service or ScriptExecService()

    async def execute(
        self,
        step: FlowStep,
        step_index: int,
        context: FlowExecutionContext,
        resolved_inputs: dict[str, Any],
    ) -> Any:
        job_id = context.tracker.step_job_ids.get(step.id)
        if not job_id:
            raise ValueError(f"No job_id registered for script step '{step.id}'")

        script_name = step.script
        if not script_name:
            raise ValueError(f"Script step '{step.id}' is missing 'script' field.")

        step_result = await self.script_exec_service.execute_script_step(
            job_id=job_id,
            script_name=script_name,
            project_dir=context.project_dir,
            task_inputs=resolved_inputs,
            execution_mode=getattr(step, "execution_mode", "auto"),
            inline_scripts=getattr(context.flow_config, "inline_scripts", {}),
            timeout=getattr(step, "timeout", None),
        )

        if context.db_session:
            self._persist_script_step_turn(
                db=context.db_session,
                session_id=context.tracker.session_id,
                script_name=script_name,
                output=step_result,
                resolved_inputs=resolved_inputs,
            )

        return step_result

    def _persist_script_step_turn(
        self,
        db: Session,
        session_id: str,
        script_name: str,
        output: Any,
        resolved_inputs: dict[str, Any],
    ) -> None:
        """Persists completed script step execution to SQLite using role='script'."""
        try:
            turn_idx = get_next_turn_index(db, session_id)
            steps_data = [
                {
                    "type": "script_execution",
                    "script_name": script_name,
                    "inputs": resolved_inputs,
                }
            ]

            output_str = (
                json.dumps(output, ensure_ascii=False)
                if isinstance(output, (dict, list))
                else str(output)
            )

            save_script_turn(
                db=db,
                session_id=session_id,
                turn_index=turn_idx,
                script_name=script_name,
                output=output_str,
                steps_data=steps_data,
            )
            db.commit()
        except Exception as e:
            db.rollback()
            logger.error(
                f"Failed to persist script turn for '{script_name}': {e}", exc_info=True
            )