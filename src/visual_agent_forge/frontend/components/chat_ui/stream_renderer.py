import asyncio
import logging
from typing import Any, Callable

from nicegui import Client, ui

from visual_agent_forge.frontend.api_clients.backend_api_client import (
    BackendApiClient,
)
from visual_agent_forge.frontend.components.chat_ui.render_message_step import (
    render_message_step,
)

logger = logging.getLogger(__name__)


class StreamRenderer:
    """Handles SSE stream processing, live execution rendering, and UI mounting."""

    def __init__(self, api_client: BackendApiClient):
        self.api_client = api_client
        self._event_handlers: dict[str, Callable] = {
            "stream_update": self._handle_stream_update,
            "step_progress": self._handle_stream_update,
            "step_complete": self._handle_stream_update,
            "stop": self._handle_stop,
            "error": self._handle_error,
        }

    async def stream_and_render(
        self,
        job_id: str,
        live_container: ui.column,
        rendered_steps: list[tuple[Any | None, Any | None, str]],
        client: Client | None,
        is_active_check: Callable[[], bool],
        scroll_to_bottom: Callable[[], None],
    ) -> None:
        if not client:
            return

        try:
            async for event in self.api_client.jobs.stream(job_id):
                if not is_active_check():
                    break

                if not isinstance(event, dict):
                    continue

                event_type = str(
                    event.get("type") or event.get("event") or ""
                ).lower()

                handler = self._event_handlers.get(event_type)
                if handler:
                    with client:
                        should_stop = await handler(
                            event=event,
                            live_container=live_container,
                            rendered_steps=rendered_steps,
                            scroll_to_bottom=scroll_to_bottom,
                        )
                        if should_stop:
                            break

        except asyncio.CancelledError:
            logger.info("Stream processing explicitly cancelled.")
            raise
        except Exception as ex:
            if client:
                with client:
                    ui.notify(f"Stream interrupted: {ex}", color="warning")
        finally:
            if client:
                with client:
                    self._finalize_all_steps(rendered_steps)

    def _finalize_all_steps(
        self, rendered_steps: list[tuple[Any | None, Any | None, str]]
    ) -> None:
        """Collapse all expansion panels and stop active step indicators."""
        for exp, _, _ in rendered_steps:
            if exp and hasattr(exp, "value"):
                exp.value = False

    async def _handle_stream_update(
        self,
        event: dict[str, Any],
        live_container: ui.column,
        rendered_steps: list[tuple[Any | None, Any | None, str]],
        scroll_to_bottom: Callable[[], None],
    ) -> bool:
        raw_steps = event.get("steps") or []
        if not isinstance(raw_steps, list):
            return False

        execution_steps = [
            s
            for s in raw_steps
            if isinstance(s, dict)
            and str(s.get("type", "")).lower() not in ("content_live", "content")
        ]

        total_execution = len(execution_steps)

        # Collapse previous steps when adding new ones
        while len(rendered_steps) < total_execution:
            idx = len(rendered_steps)
            step_data = execution_steps[idx]

            for prev_idx in range(idx):
                prev_exp, _, _ = rendered_steps[prev_idx]
                if prev_exp and hasattr(prev_exp, "value"):
                    prev_exp.value = False

            step_type = str(step_data.get("type", "thinking")).lower()
            if step_type == "thinking_live":
                step_data["type"] = "thinking"

            with live_container:
                exp, md = render_message_step(step_data, is_active=True)
                rendered_steps.append((exp, md, step_type))

            scroll_to_bottom()
            await asyncio.sleep(0.001)

        # Update step contents
        for idx, step_data in enumerate(execution_steps):
            if idx < len(rendered_steps):
                _, md_elem, _ = rendered_steps[idx]
                stype = str(step_data.get("type", "")).lower()

                if "thinking" in stype:
                    text = (
                        step_data.get("content")
                        or step_data.get("thought")
                        or ""
                    )
                    if md_elem and text:
                        md_elem.set_content(text)
                elif stype == "tool":
                    result_text = step_data.get("result")
                    if md_elem and result_text:
                        md_elem.set_content(f"```json\n{result_text}\n```")

        return False

    async def _handle_stop(
        self,
        event: dict[str, Any],
        live_container: ui.column,
        rendered_steps: list[tuple[Any | None, Any | None, str]],
        scroll_to_bottom: Callable[[], None],
    ) -> bool:
        self._finalize_all_steps(rendered_steps)

        telemetry_raw = event.get("telemetry") or {}
        final_payload = (
            telemetry_raw.get("payload")
            if isinstance(telemetry_raw, dict)
            else event.get("payload", "")
        )

        if final_payload:
            with live_container:
                with ui.card().classes(
                    "w-full p-4 bg-sky-50/70 border border-sky-200 "
                    "rounded-lg text-slate-900 my-2"
                ):
                    with ui.row().classes(
                        "items-center gap-2 mb-2 w-full border-b "
                        "border-sky-100 pb-2"
                    ):
                        ui.icon("smart_toy", color="primary").classes("text-lg")
                        ui.label("FINAL ANSWER").classes(
                            "font-bold text-xs uppercase text-sky-900 tracking-wider"
                        )
                    ui.markdown(final_payload).classes(
                        "w-full text-sm leading-relaxed text-slate-800 break-words"
                    )

        scroll_to_bottom()
        return True

    async def _handle_error(
        self,
        event: dict[str, Any],
        live_container: ui.column,
        rendered_steps: list[tuple[Any | None, Any | None, str]],
        scroll_to_bottom: Callable[[], None],
    ) -> bool:
        self._finalize_all_steps(rendered_steps)
        ui.notify(
            f"Backend error: {event.get('message')}",
            color="negative",
        )
        return True