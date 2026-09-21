"""
Visual Agent Forge - Job Execution Service
==========================================
Central background worker for executing agent turns, managing stream sequencing,
and persisting execution history to SQLite. Bypasses multi-turn history loading
when executed in isolated mode (e.g. for flow steps).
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
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import JobContext
from visual_agent_forge.backend.forge.ollama_agent.stream_sequencer import (
    StreamSequencer,
)
from visual_agent_forge.backend.models import AgentJob
from visual_agent_forge.backend.models.chat import Base
from visual_agent_forge.backend.services.db_services import (
    complete_turn_history,
    get_next_turn_index,
    load_formatted_history,
    save_user_prompt_turn,
    get_ui_session_history,
)

RUNNING_TASKS: dict[str, asyncio.Task[Any]] = {}


async def run_agent_worker(job_ctx: JobContext) -> Any:
    """Executes an agent turn using a pre-validated JobContext object."""
    job_id = job_ctx.job_id
    RUNNING_TASKS[job_id] = asyncio.current_task()
    loop = asyncio.get_running_loop()
    cancel_requested = False

    def _execute():
        db = get_session_by_path(job_ctx.project.db_path)
        job_record = None
        turn_id = None
        try:
            Base.metadata.create_all(bind=db.get_bind())

            # --- AUTO-CREATE OR UPDATE JOB RECORD IN DB ---
            job_record = db.query(AgentJob).filter(AgentJob.id == job_id).first()
            if not job_record:
                job_record = AgentJob(
                    id=job_id,
                    session_id=job_ctx.session_id,
                    agent_id=job_ctx.agent_id,
                    status="started",
                )
                db.add(job_record)
                db.commit()
            else:
                job_record.status = "started"
                db.commit()

            # 1. Fetch turn index and history
            current_turn_index = get_next_turn_index(db, job_ctx.session_id)

            user_message: dict[str, Any] = {"role": "user", "content": job_ctx.prompt}
            if getattr(job_ctx, "images", None):
                user_message["images"] = job_ctx.images

            if job_ctx.isolated:
                messages = [user_message]
            else:
                # messages = load_formatted_history(db, job_ctx.session_id, max_turns=10)
                messages = get_ui_session_history(db, session_id=job_ctx.session_id, max_turns=10)
                messages.append(user_message)

            turn_id = save_user_prompt_turn(
                db=db,
                session_id=job_ctx.session_id,
                turn_index=current_turn_index,
                prompt=job_ctx.prompt,
            )

            # 2. Build Tool Context & Orchestrator
            tool_context = {
                "_work_dir": job_ctx.project.workbench_dir,
                "_project": job_ctx.project,
                "_session_id": job_ctx.session_id,
                "_agent_id": job_ctx.agent_id,
            }

            factory = AgentFactory(project_dir=Path(job_ctx.project.path))
            orchestrator = factory.create_from_file(
                agent_file_path=job_ctx.agent_file_path,
                tool_context=tool_context,
                response_format=job_ctx.response_format,
            )

            # 3. Stream Execution
            sequencer = StreamSequencer()
            stream_gen = orchestrator.run_turn_stream(
                turn_index=current_turn_index,
                messages=messages,
                return_mode="history_only",
            )

            return_payload = None
            turn_telemetry = None

            while True:
                if cancel_requested:
                    raise asyncio.CancelledError(f"Job {job_id} was cancelled during streaming.")

                try:
                    event = next(stream_gen)
                    active_steps = sequencer.consume(event)

                    asyncio.run_coroutine_threadsafe(
                        broadcaster.publish(
                            job_id,
                            {"type": "stream_update", "steps": active_steps},
                        ),
                        loop,
                    )

                except StopIteration as e:
                    return_payload, turn_telemetry = e.value
                    break

            # 4. Process Output Result
            final_result = None
            if isinstance(return_payload, list) and len(return_payload) > 0:
                last_msg = return_payload[-1]
                raw_content = last_msg.get("content") if isinstance(last_msg, dict) else getattr(last_msg, "content", None)

                if isinstance(raw_content, (dict, list)):
                    final_result = raw_content
                elif isinstance(raw_content, str):
                    try:
                        final_result = json.loads(raw_content)
                    except json.JSONDecodeError:
                        final_result = raw_content
            else:
                final_result = return_payload

            # 5. Finalize Sequencer & DB Record
            final_steps = sequencer.finalize()
            if turn_telemetry:
                sequencer.set_telemetry(turn_telemetry)

            if turn_id:
                complete_turn_history(
                    db=db,
                    turn_id=turn_id,
                    final_steps=final_steps,
                    telemetry=turn_telemetry,
                )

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
                            "project": job_ctx.project.slug,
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
            print(f"[WORKER THREAD CANCELLED] Cleanly aborting job thread for '{job_id}'.")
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
                broadcaster.publish(job_id, {"type": "error", "message": str(e)}),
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
        db_path = job_ctx.project.db_path
        if db_path:
            db = get_session_by_path(db_path)
            try:
                job_record = db.query(AgentJob).filter(AgentJob.id == job_id).first()
                if job_record and job_record.status not in ("completed", "error", "cancelled"):
                    job_record.status = "cancelled"
                    db.commit()
            except Exception as cancel_err:
                print(f"[WORKER ERROR] Failed to record cancellation status: {cancel_err}")
            finally:
                db.close()

        await broadcaster.publish(job_id, {"type": "stop", "reason": "cancelled"})
        raise

    finally:
        RUNNING_TASKS.pop(job_id, None)