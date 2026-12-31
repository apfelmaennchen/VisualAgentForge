"""
Visual Agent Forge - Flow Editor: forms
=======================================
The flow editor's form cards: the flow's declared inputs (the start form),
a review step's form fields and a decision step's questions. Moved out of
flow_editor.py by subject; FlowEditor takes them as a mixin, so they use
its document and widgets (_text_field, _reference_picker, _changed).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import (
    DECISION_FIELDS,
    DECISION_TYPES,
    FIELD_HINTS,
    FORM_FIELD_TYPES,
    HITL_FIELD_TYPES,
    criteria_text,
    new_question,
    parse_criteria,
    StepPath,
    undeclared_input_refs,
)


class FlowEditorForms:
    """Form cards of FlowEditor (a mixin: no state of its own)."""

    def _render_form(self, step: dict[str, Any], base: list, path: StepPath) -> None:
        """Editor for the fields a HITL reviewer fills in."""
        form = step.get("form")
        form = form if isinstance(form, list) else []
        form_path = base + ["form"]
        with ui.expansion(f"Form ({len(form)} fields)", icon="dynamic_form", value=True).classes(
            "w-full bg-slate-50 border border-slate-200 rounded-md"
        ).props("dense"):
            with ui.column().classes("w-full gap-1 p-1"):
                for index, spec in enumerate(form):
                    if isinstance(spec, dict):
                        self._render_form_field(spec, form_path + [index], form_path, index, path)
                ui.button(
                    "Add field", icon="add",
                    on_click=lambda p=form_path, f=form: self._add_form_field(p, f),
                ).props("flat dense size=sm color=primary no-caps").tooltip(FIELD_HINTS["form"])

    def _render_questions(self, step: dict[str, Any], base: list, path: StepPath) -> None:
        """The questions of a decision step: name, kind, the question, and
        its options / levels one per line."""
        questions = step.get("questions")
        questions = questions if isinstance(questions, dict) else {}
        q_path = base + ["questions"]
        with ui.expansion(f"Questions ({len(questions)})", icon="rule", value=True).classes(
            "w-full bg-slate-50 border border-slate-200 rounded-md"
        ).props("dense"):
            with ui.column().classes("w-full gap-1 p-1"):
                ui.label(FIELD_HINTS["questions"]).classes("text-[11px] text-slate-500")
                for name, question in questions.items():
                    if not isinstance(question, dict):
                        continue
                    kind = str(question.get("type") or "yes_no")
                    with ui.column().classes("w-full gap-1 p-1 bg-white border border-slate-200 rounded"):
                        with ui.row().classes("w-full items-center gap-1 no-wrap"):
                            ui.input("Name", value=str(name)).props("dense outlined").classes(
                                "w-32 font-mono text-xs"
                            ).tooltip("The answer is {{ steps.<step>.<name> }}").on(
                                "blur", lambda e, n=name: self._rename_input(q_path + [n], e))
                            ui.select(
                                DECISION_TYPES if kind in DECISION_TYPES else DECISION_TYPES + [kind],
                                value=kind, label="Kind",
                                on_change=lambda e, n=name: self._set_question_type(q_path + [n], e.value),
                            ).props("dense outlined options-dense").classes("w-28 text-xs")
                            instructions = self._text_field(q_path + [name, "instructions"], "Question",
                                                            classes="flex-1 min-w-[160px]")
                            self._reference_picker(instructions, path)
                            ui.button(
                                icon="delete", on_click=lambda n=name: self._set_structural(q_path + [n], None),
                            ).props("flat round dense size=sm color=red").tooltip("Remove question")
                        label = {"choice": "Options, one per line (key: description)",
                                 "score": "Levels, one per line, lowest first",
                                 "yes_no": "Optional: 'yes: …' and 'no: …'"}.get(kind, "Criteria")
                        ui.textarea(label, value=criteria_text(kind, question.get("criteria"))).props(
                            "dense outlined autogrow").classes("w-full text-xs font-mono").tooltip(
                            FIELD_HINTS["criteria"]).on(
                            "blur", lambda e, n=name, k=kind: self._set_criteria(q_path + [n], k, e.sender.value))
                        fields = ", ".join(f"{{{{ steps.{step.get('id')}.{name}.{f} }}}}"
                                           for f in DECISION_FIELDS.get(kind, []))
                        if fields:
                            ui.label(f"Answer: {fields}").classes("text-[10px] text-slate-500 font-mono")
                with ui.row().classes("gap-1"):
                    for kind in DECISION_TYPES:
                        ui.button(
                            f"Add {kind.replace('_', '/')}", icon="add",
                            on_click=lambda k=kind, qs=questions: self._add_question(q_path, qs, k),
                        ).props("flat dense size=sm color=primary no-caps")

    def _add_question(self, q_path: list, questions: dict, kind: str) -> None:
        if not self._can_edit():
            return
        number = 1
        while f"question_{number}" in questions:
            number += 1
        self.doc.set(q_path + [f"question_{number}"], new_question(kind))
        self._changed(structural=True)

    def _set_question_type(self, path: list, kind: str) -> None:
        """Another kind needs other criteria: keep them only where they fit."""
        if not self._can_edit():
            return
        criteria = self.doc.get(path + ["criteria"])
        self.doc.set(path + ["type"], kind)
        fits = (kind == "score" and isinstance(criteria, list)) or (kind == "choice" and criteria) or (
            kind == "yes_no" and isinstance(criteria, dict) and not set(criteria) - {"yes", "no"})
        if not fits:
            template = new_question(kind).get("criteria")
            if template is None:
                self.doc.delete(path + ["criteria"])
            else:
                self.doc.set(path + ["criteria"], template)
        self._changed(structural=True)

    def _set_criteria(self, path: list, kind: str, text: str) -> None:
        value = parse_criteria(kind, text)
        if value != self.doc.get(path + ["criteria"]):
            self._set_structural(path + ["criteria"], value)

    def _render_flow_inputs(self) -> None:
        """The flow's declared inputs (start form), same field editor."""
        fields = self.doc.get(["inputs"])
        fields = fields if isinstance(fields, list) else []
        missing = undeclared_input_refs(self.doc.get(["steps"]), fields)
        with ui.expansion(
            f"Flow inputs ({len(fields)})", icon="input", value=bool(fields or missing)
        ).classes("w-full bg-slate-50 border border-slate-200 rounded-md").props("dense") as box:
            box.tooltip(FIELD_HINTS["flow_inputs"])
            with ui.column().classes("w-full gap-1 p-1"):
                if not fields:
                    ui.label(
                        "Not declared: runs accept any inputs. Declare them to get a start "
                        "form and checked values."
                    ).classes("text-[11px] text-slate-500")
                for index, spec in enumerate(fields):
                    if isinstance(spec, dict):
                        self._render_form_field(spec, ["inputs", index], ["inputs"], index, None)
                with ui.row().classes("items-center gap-1"):
                    ui.button(
                        "Add input", icon="add",
                        on_click=lambda f=fields: self._add_flow_input(f),
                    ).props("flat dense size=sm color=primary no-caps")
                    if missing:
                        ui.button(
                            f"Declare from steps ({', '.join(n for n, _ in missing)})",
                            icon="playlist_add",
                            on_click=lambda m=missing: self._declare_inputs(m),
                        ).props("flat dense size=sm color=primary no-caps").tooltip(
                            FIELD_HINTS["declare_inputs"]
                        )

    def _declare_inputs(self, missing: list[tuple[str, str]]) -> None:
        if not self._can_edit():
            return
        self.doc.ensure_key_before(["inputs"], [], before="steps")
        for name, kind in missing:
            self.doc.append(["inputs"], {"name": name, "type": kind})
        ui.notify(f"Declared {', '.join(n for n, _ in missing)} — set types and defaults.", color="info")
        self._changed(structural=True)

    def _render_form_field(
        self, spec: dict[str, Any], field_path: list, form_path: list, index: int,
        path: StepPath | None,
    ) -> None:
        """One field of a HITL form (path = the step) or of the flow's
        inputs (path None: literal defaults, a description)."""
        kind = str(spec.get("type") or "text")
        flow_input = path is None
        with ui.row().classes(
            "w-full items-center gap-1 p-1 bg-white border border-slate-200 rounded"
        ):
            self._text_field(field_path + ["name"], "Name", classes="w-28", on_blur_only=True)
            types = FORM_FIELD_TYPES if flow_input else HITL_FIELD_TYPES
            ui.select(
                types if kind in types else types + [kind],
                value=kind,
                label="Type",
                on_change=lambda e, p=field_path: self._set_structural(p + ["type"], e.value),
            ).props("dense outlined options-dense").classes("w-28 text-xs")
            self._text_field(field_path + ["label"], "Label", classes="flex-1 min-w-[120px]")
            if kind in ("choice", "buttons"):
                options = spec.get("options")
                ui.input(
                    "Options (comma-separated)",
                    value=", ".join(str(o) for o in options) if isinstance(options, list) else "",
                ).props("dense outlined").classes("flex-1 min-w-[160px] text-xs").on(
                    "blur", lambda e, p=field_path: self._set_options(p, e.sender.value)
                )
            elif kind != "bool":
                if kind == "checklist":
                    items = self._text_field(field_path + ["items"], "Items", classes="flex-1 min-w-[160px]")
                    items.tooltip(FIELD_HINTS["checklist_items"])
                    if path is not None:
                        self._reference_picker(items, path)
                default = self._text_field(field_path + ["default"], "Default", classes="flex-1 min-w-[160px]")
                if flow_input:
                    default.tooltip(FIELD_HINTS["input_default"])
                else:
                    default.tooltip(FIELD_HINTS["form_default"])
                    self._reference_picker(default, path)
            if kind != "bool":
                ui.checkbox(
                    "required",
                    value=spec.get("required", True) is not False,
                    # Required is the default: only 'required: false' is written
                    on_change=lambda e, p=field_path: self._set_structural(
                        p + ["required"], None if e.value else False
                    ),
                ).props("dense").classes("text-xs")
            ui.button(
                icon="delete", on_click=lambda p=form_path, i=index: self._remove_form_field(p, i)
            ).props("flat round dense size=sm color=red").tooltip("Remove field")
            if flow_input:
                self._text_field(field_path + ["description"], "Description (shown in the start form)",
                                 classes="w-full")

    def _add_flow_input(self, fields: list) -> None:
        if self._can_edit():
            self.doc.ensure_key_before(["inputs"], [], before="steps")
            self._add_form_field(["inputs"], fields, prefix="input")

    def _add_form_field(self, form_path: list, form: list, prefix: str = "field") -> None:
        if not self._can_edit():
            return
        names = {f.get("name") for f in form if isinstance(f, dict)}
        number = 1
        while f"{prefix}_{number}" in names:
            number += 1
        self.doc.append(form_path, {"name": f"{prefix}_{number}", "type": "text"})
        self._changed(structural=True)

    def _remove_form_field(self, form_path: list, index: int) -> None:
        if not self._can_edit():
            return
        self.doc.remove(form_path, index)
        self._changed(structural=True)

    def _set_options(self, field_path: list, raw: str) -> None:
        options = [o.strip() for o in (raw or "").split(",") if o.strip()]
        if options != self.doc.get(field_path + ["options"]):
            self._set_structural(field_path + ["options"], options or None)
