"""
Visual Agent Forge - Job Execution Service
==========================================
Central background worker for executing agent turns, managing stream sequencing,
and persisting execution history to SQLite. Bypasses multi-turn history loading
when executed in isolated mode (e.g. for flow steps).

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
import json
import traceback
from pathlib import Path
from typing import Any

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.job_broadcaster import broadcaster
from visual_agent_forge.backend.forge.ollama_agent.agent_factory import AgentFactory
from visual_agent_forge.backend.forge.ollama_agent.stream_sequencer import (
    StreamSequencer,
)
from visual_agent_forge.backend.models import AgentJob
from visual_agent_forge.backend.models.chat import Base
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.db_services import (
    complete_turn_history,
    get_next_turn_index,
    load_formatted_history,
    save_user_prompt_turn,
)
from visual_agent_forge.config import settings

# Global in-memory task registry mapping job_id to active asyncio Tasks
RUNNING_TASKS: dict[str, asyncio.Task[Any]] = {}


async def run_agent_worker(
    job_id: str,
    agent_id: str,
    prompt: str,
    session_id: str,
    project: ProjectContext,
    response_format: dict[str, Any] | str | None = None,
    isolated: bool = False,
) -> Any:
    # Register the currently executing task
    RUNNING_TASKS[job_id] = asyncio.current_task()
    loop = asyncio.get_running_loop()
    cancel_requested = False

    def _execute():
        db_path = project.db_path
        if not db_path:
            err_msg = "Project configuration is missing 'db_path'"
            print(f"[WORKER ERROR] {err_msg}")
            asyncio.run_coroutine_threadsafe(
                broadcaster.publish(job_id, {"type": "error", "message": err_msg}),
                loop,
            )
            asyncio.run_coroutine_threadsafe(
                broadcaster.publish(job_id, {"type": "stop"}), loop
            )
            raise ValueError(err_msg)

        db = get_session_by_path(db_path)
        job_record = None
        turn_id = None
        try:
            Base.metadata.create_all(bind=db.get_bind())

            # --- AUTO-CREATE OR UPDATE JOB RECORD IN DB ---
            job_record = db.query(AgentJob).filter(AgentJob.id == job_id).first()
            if not job_record:
                job_record = AgentJob(
                    id=job_id,
                    session_id=session_id,
                    agent_id=agent_id,
                    status="started",
                )
                db.add(job_record)
                db.commit()
            else:
                job_record.status = "started"
                db.commit()
            # ---------------------------------------------

            project_dir = Path(project.path)

            clean_agent_id = agent_id.removesuffix(".md")
            agents_dir = project.agents_dir or (project_dir / settings.AGENTS_DIRNAME)
            agent_file_path = agents_dir / f"{clean_agent_id}.md"

            if not agent_file_path.exists():
                err_msg = f"Agent spec file not found at {agent_file_path}"
                print(f"[WORKER ERROR] {err_msg}")

                if job_record:
                    job_record.status = "error"
                    job_record.error_message = err_msg
                    db.commit()

                asyncio.run_coroutine_threadsafe(
                    broadcaster.publish(job_id, {"type": "error", "message": err_msg}),
                    loop,
                )
                asyncio.run_coroutine_threadsafe(
                    broadcaster.publish(job_id, {"type": "stop"}), loop
                )
                raise FileNotFoundError(err_msg)

            # 1. Fetch next turn_index and load message history
            current_turn_index = get_next_turn_index(db, session_id)
            if isolated:
                messages = [{"role": "user", "content": prompt}]
            else:
                messages = load_formatted_history(db, session_id, max_turns=10)
                messages.append({"role": "user", "content": prompt})

            # Save user turn immediately
            turn_id = save_user_prompt_turn(
                db=db,
                session_id=session_id,
                turn_index=current_turn_index,
                prompt=prompt,
            )

            # 2. Instantiate AgentFactory and load runtime orchestrator
            tool_context = {
                "_work_dir": project.workbench_dir,
                "_project": project,
                "_session_id": session_id,
                "_agent_id": agent_id,
            }

            factory = AgentFactory(project_dir=project_dir)
            orchestrator = factory.create_from_file(
                agent_file_path=agent_file_path,
                tool_context=tool_context,
                response_format=response_format,
            )

            # 3. Initialize StreamSequencer
            sequencer = StreamSequencer()
            stream_gen = orchestrator.run_turn_stream(
                turn_index=current_turn_index,
                messages=messages,
                return_mode="history_only",
            )

            return_payload = None
            turn_telemetry = None

            # 4. Stream Loop with Cancellation Check
            while True:
                if cancel_requested:
                    raise asyncio.CancelledError(
                        f"Job {job_id} was cancelled during streaming."
                    )

                try:
                    event = next(stream_gen)
                    active_steps = sequencer.consume(event)

                    asyncio.run_coroutine_threadsafe(
                        broadcaster.publish(
                            job_id,
                            {
                                "type": "stream_update",
                                "steps": active_steps,
                            },
                        ),
                        loop,
                    )

                except StopIteration as e:
                    return_payload, turn_telemetry = e.value
                    break

            # 5. Extract final output result
            final_result = None
            if isinstance(return_payload, list) and len(return_payload) > 0:
                last_msg = return_payload[-1]
                if isinstance(last_msg, dict):
                    raw_content = last_msg.get("content")
                else:
                    raw_content = getattr(last_msg, "content", None)

                if isinstance(raw_content, (dict, list)):
                    final_result = raw_content
                elif isinstance(raw_content, str):
                    try:
                        final_result = json.loads(raw_content)
                    except json.JSONDecodeError:
                        final_result = raw_content
            else:
                final_result = return_payload

            # 6. Finalize sequencer execution steps
            final_steps = sequencer.finalize()
            if turn_telemetry:
                sequencer.set_telemetry(turn_telemetry)

            # 7. Complete the turn record
            if turn_id:
                complete_turn_history(
                    db=db,
                    turn_id=turn_id,
                    final_steps=final_steps,
                    telemetry=turn_telemetry,
                )

            # 8. Update job record status and publish final payload
            if job_record:
                job_record.status = "completed"
                job_record.result = final_result
                db.commit()

            telemetry_data = (
                turn_telemetry.model_dump()
                if hasattr(turn_telemetry, "model_dump")
                else turn_telemetry
            )

            asyncio.run_coroutine_threadsafe(
                broadcaster.publish(
                    job_id,
                    {
                        "type": "stop",
                        "telemetry": {
                            "project": project.slug,
                            "status": "completed",
                            "payload": final_result,
                            "steps": final_steps,
                            "metrics": telemetry_data,
                        },
                    },
                ),
                loop,
            )

            return final_result

        except asyncio.CancelledError:
            print(
                f"[WORKER THREAD CANCELLED] Cleanly aborting job thread for '{job_id}'."
            )
            raise

        except Exception as e:
            if cancel_requested:
                raise asyncio.CancelledError(f"Job {job_id} cancelled.")

            print("[WORKER EXCEPTION] Error executing background worker:")
            traceback.print_exc()

            try:
                db.rollback()
                if job_record:
                    job_record.status = "error"
                    job_record.error_message = str(e)
                    db.commit()
            except Exception as db_err:
                print(f"[WORKER ERROR] Failed to persist error status: {db_err}")

            asyncio.run_coroutine_threadsafe(
                broadcaster.publish(
                    job_id,
                    {
                        "type": "error",
                        "message": str(e),
                    },
                ),
                loop,
            )
            asyncio.run_coroutine_threadsafe(
                broadcaster.publish(job_id, {"type": "stop"}), loop
            )
            raise e
        finally:
            db.close()

    try:
        return await loop.run_in_executor(None, _execute)

    except asyncio.CancelledError:
        cancel_requested = True
        print(f"[WORKER CANCELLED] Job '{job_id}' execution cancelled.")
        db_path = project.db_path
        if db_path:
            db = get_session_by_path(db_path)
            try:
                job_record = db.query(AgentJob).filter(AgentJob.id == job_id).first()
                if job_record and job_record.status not in (
                    "completed",
                    "error",
                    "cancelled",
                ):
                    job_record.status = "cancelled"
                    db.commit()
            except Exception as cancel_err:
                print(
                    f"[WORKER ERROR] Failed to record cancellation status: {cancel_err}"
                )
            finally:
                db.close()

        # Publish stop event to SSE subscribers
        await broadcaster.publish(job_id, {"type": "stop", "reason": "cancelled"})
        raise

    finally:
        RUNNING_TASKS.pop(job_id, None)
