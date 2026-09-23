"""
Visual Agent Forge - Live Steps View
====================================
Incrementally renders the execution steps (thinking / tool calls) of a running
agent job, as delivered by StreamUpdateEvent.steps. New steps are appended
(collapsing the previous ones), existing steps only get their content updated,
so streaming stays visible and expansion state is not lost on every update.

Extracted from ChatUI._render_live_job so the flow run view can reuse it.
"""

from __future__ import annotations

from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.approval_card import ApprovalCard, Decider
from visual_agent_forge.frontend.components.chat_ui.render_message_step import (
    render_message_step,
)


class LiveStepsView:
    def __init__(self, container: ui.column, on_decide: Decider | None = None) -> None:
        self.container = container
        self._on_decide = on_decide
        self._rendered: list[dict[str, Any]] = []
        self._answer_md: ui.markdown | None = None
        self._answer_text: str = ""
        self._finished = False

    def reset(self) -> None:
        self.container.clear()
        self._rendered = []
        self._answer_md = None
        self._answer_text = ""
        self._finished = False

    def update(self, steps: list[dict[str, Any]]) -> None:
        """Applies the complete current step list (not a delta)."""
        # The running answer text (content/content_live) is not an execution
        # step and sits at the end of the list while it grows; filtering it
        # keeps the indices of real steps stable.
        answer = next(
            (
                s.get("content") or ""
                for s in steps
                if str(s.get("type", "")).lower() in ("content", "content_live")
            ),
            "",
        )
        steps = [
            s for s in steps
            if str(s.get("type", "")).lower() not in ("content", "content_live")
        ]
        appended = False
        if self._finished:
            return
        with self.container:
            while len(self._rendered) < len(steps):
                appended = True
                step_data = steps[len(self._rendered)]
                for entry in self._rendered:
                    if entry["exp"] is not None:
                        entry["exp"].value = False

                raw_type = str(step_data.get("type", "thinking")).lower()
                if raw_type == "approval":
                    card = ApprovalCard(step_data, self._on_decide)
                    self._rendered.append({"exp": None, "md": None, "type": raw_type, "last": None, "card": card})
                    continue
                # render_message_step only knows "thinking"/"thought"; running
                # thinking blocks arrive as "thinking_live".
                normalized = dict(step_data)
                if raw_type == "thinking_live":
                    normalized["type"] = "thinking"

                exp, md = render_message_step(normalized, is_active=True)
                self._rendered.append({"exp": exp, "md": md, "type": raw_type, "last": None})

            for entry, step_data in zip(self._rendered, steps):
                if entry.get("card") is not None:
                    entry["card"].update(step_data)
                    continue
                md = entry["md"]
                if md is None:
                    continue
                if "tool" in entry["type"]:
                    result = step_data.get("result")
                    text = f"```json\n{result}\n```" if result else None
                else:
                    text = step_data.get("content") or ""
                if text and text != entry["last"]:
                    md.set_content(text)
                    entry["last"] = text

            if self._answer_md is not None and appended:
                self._answer_md.move(self.container)  # keep the answer last
            if answer and answer != self._answer_text:
                if self._answer_md is None:
                    self._answer_md = ui.markdown(answer).classes(
                        "w-full text-sm text-slate-800 bg-sky-50/70 border "
                        "border-sky-200 rounded-lg p-3 break-words"
                    )
                else:
                    self._answer_md.set_content(answer)
                self._answer_text = answer

    def finish(self) -> None:
        """Called once the job is done: collapses the steps and removes the
        streamed answer (the caller shows the final result instead)."""
        for entry in self._rendered:
            if entry["exp"] is not None:
                entry["exp"].value = False
        if self._answer_md is not None:
            self._answer_md.delete()
            self._answer_md = None
        self._finished = True
