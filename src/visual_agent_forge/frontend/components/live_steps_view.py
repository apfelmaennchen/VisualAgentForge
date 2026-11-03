"""
Visual Agent Forge - Live Steps View
====================================
Incrementally renders the execution steps (thinking / tool calls) of a running
agent job, as delivered by StreamUpdateEvent.steps. New steps are appended
(collapsing the previous ones), existing steps only get their content updated,
so streaming stays visible and expansion state is not lost on every update.
A step the user opened or closed stays that way: only the view's own
opening is undone, so earlier steps can be read while the model works.

Used by the chat (answer as a "FINAL ANSWER" card, `answer_title`) and by
the flow run view's step cards (the running answer text in a plain box).
"""

from __future__ import annotations

from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.approval_card import ApprovalCard, Decider
from visual_agent_forge.frontend.components.render_message_step import (
    render_message_step,
)


class LiveStepsView:
    def __init__(
        self, container: ui.column, on_decide: Decider | None = None, answer_title: str | None = None
    ) -> None:
        self.container = container
        self._on_decide = on_decide
        self._answer_title = answer_title
        self._rendered: list[dict[str, Any]] = []
        self._answer_md: ui.markdown | None = None
        self._answer_box: ui.element | None = None
        self._answer_text: str = ""
        self._finished = False
        self._collapsing = False  # True while the view itself closes steps

    def reset(self) -> None:
        self.container.clear()
        self._rendered = []
        self._answer_md = self._answer_box = None
        self._answer_text = ""
        self._finished = False

    def update(self, steps: list[dict[str, Any]], answer: str | None = None) -> None:
        """Applies the complete current step list (not a delta). `answer`:
        the answer text if the caller has it separately (chat), else it is
        taken from the steps' content."""
        # The running answer text (content/content_live) is not an execution
        # step and sits at the end of the list while it grows; filtering it
        # keeps the indices of real steps stable.
        if answer is None:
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
                self._collapse()

                raw_type = str(step_data.get("type", "thinking")).lower()
                if raw_type == "approval":
                    card = ApprovalCard(step_data, self._on_decide)
                    self._rendered.append({"exp": None, "md": None, "type": raw_type, "last": None, "card": card})
                    continue
                exp, md = render_message_step(step_data, is_active=True)
                entry = {"exp": exp, "md": md, "type": raw_type, "last": None, "user": False}
                if exp is not None:
                    exp.on_value_change(lambda e, entry=entry: self._touched(entry))
                self._rendered.append(entry)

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
                    text = step_data.get("content") or step_data.get("thought") or ""
                if text and text != entry["last"]:
                    md.set_content(text)
                    entry["last"] = text

            if self._answer_box is not None and appended:
                self._answer_box.move(self.container)  # keep the answer last
            if answer and answer != self._answer_text:
                if self._answer_md is None:
                    self._collapse()
                    self._answer_md = self._answer_element(answer)
                else:
                    self._answer_md.set_content(answer)
                self._answer_text = answer

    def _answer_element(self, answer: str) -> ui.markdown:
        """The answer's text element; `_answer_box` is what moves and goes
        (the card around it, or the text itself)."""
        if not self._answer_title:
            self._answer_box = ui.markdown(answer).classes(
                "w-full text-sm text-slate-800 bg-sky-50/70 border "
                "border-sky-200 rounded-lg p-3 break-words"
            )
            return self._answer_box
        with ui.card().classes(
            "w-full min-w-0 p-4 bg-sky-50/70 border border-sky-200 "
            "rounded-lg text-slate-900 shadow-xs overflow-hidden"
        ) as card:
            with ui.row().classes("items-center gap-2 mb-2 w-full border-b border-sky-100 pb-2"):
                ui.icon("smart_toy", color="primary").classes("text-lg")
                ui.label(self._answer_title).classes("font-bold text-xs uppercase text-sky-900 tracking-wider")
            ui.markdown(answer).classes(
                "w-full min-w-0 text-sm leading-relaxed text-slate-800 break-words "
                "whitespace-pre-wrap overflow-wrap-anywhere"
            )
        self._answer_box = card
        return card.default_slot.children[-1]

    def _touched(self, entry: dict[str, Any]) -> None:
        if not self._collapsing:
            entry["user"] = True

    def _collapse(self) -> None:
        """Closes the steps the view opened itself, not those the user toggled."""
        self._collapsing = True
        try:
            for entry in self._rendered:
                if entry["exp"] is not None and not entry.get("user"):
                    entry["exp"].value = False
        finally:
            self._collapsing = False

    def finish(self) -> None:
        """Called once the job is done: collapses the steps and removes the
        streamed answer (the caller shows the final result instead)."""
        self._collapse()
        if self._answer_box is not None:
            self._answer_box.delete()
            self._answer_box = self._answer_md = None
        self._finished = True
