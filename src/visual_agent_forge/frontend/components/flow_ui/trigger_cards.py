"""
Visual Agent Forge - Trigger Cards
==================================
The "Triggers" section of the flow editor: one card per entry of the flow
file's `triggers:` list, with the fields of its kind, pickers where the
project knows the answer (flows, read-only tools, knowledge folders,
declared inputs) and a preview in words. Module functions on the
FlowEditor: they edit its document through its field helpers, so the source
view, validation and Save work as for the step cards.

Switching triggers on and off stays in the run view's trigger panel: the
switch is not part of the file.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from nicegui import ui

from visual_agent_forge.frontend.components.flow_ui import trigger_editor_model as model
from visual_agent_forge.schemas.flows import MAIL_INPUTS, TRIGGER_KINDS

if TYPE_CHECKING:
    from visual_agent_forge.frontend.components.flow_ui.flow_editor import FlowEditor

HINT = ("What starts this flow on its own. Each trigger is off until it is switched on in Run mode "
        "(Triggers panel); the switch is not in the file, so a copied or pulled flow never starts by surprise.")


def render(editor: FlowEditor) -> None:
    triggers = editor.doc.get(["triggers"])
    triggers = triggers if isinstance(triggers, list) else []
    ids = model.effective_ids(triggers)
    editor._trigger_headers = {}
    editor._triggers_box = None
    with ui.expansion(
        f"Triggers ({len(triggers)})", icon="bolt", value=editor._open.get("trigger:section", bool(triggers))
    ).classes("w-full bg-slate-50 border border-slate-200 rounded-md").props("dense") as box:
        box.on_value_change(lambda e: editor._open.__setitem__("trigger:section", e.value))
        editor._triggers_box = box
        with ui.column().classes("w-full gap-1 p-1"):
            ui.label(HINT if triggers else "None: the flow starts when someone clicks Run (or by vaf flow run). "
                     + HINT.split(". ", 1)[1]).classes("text-[11px] text-slate-500")
            for index, trigger in enumerate(triggers):
                if isinstance(trigger, dict):
                    _card(editor, trigger, index, ids[index])
            with ui.row().classes("items-center gap-1"):
                with ui.button("Add trigger", icon="add").props("flat dense size=sm color=primary no-caps"):
                    with ui.menu().props("dense"):
                        for kind in TRIGGER_KINDS:
                            with ui.menu_item(on_click=lambda _, k=kind: add(editor, k)):
                                with ui.row().classes("items-center gap-2 no-wrap"):
                                    ui.icon(model.KIND_ICON[kind]).classes("text-slate-500")
                                    ui.label(model.KIND_LABEL[kind]).classes("text-xs")


def _card(editor: FlowEditor, trigger: dict[str, Any], index: int, trigger_id: str) -> None:
    kind = model.kind_of(trigger)
    base: list = ["triggers", index]
    key = f"trigger:{index}"
    with ui.expansion(value=editor._open.get(key, False)).classes(
        "w-full border border-slate-200 rounded-lg bg-white shadow-xs text-xs"
    ).props("dense header-class='px-2 py-1'") as card:
        card.on_value_change(lambda e, k=key: editor._open.__setitem__(k, e.value))
        with card.add_slot("header"):
            with ui.row().classes("w-full items-center gap-2 no-wrap min-w-0"):
                ui.icon(model.KIND_ICON.get(kind or "", "help_outline")).classes("text-lg text-slate-500")
                ui.label(trigger_id).classes("font-bold text-xs text-slate-800 flex-none")
                summary = ui.label(model.preview(trigger)).classes("text-xs text-slate-600 truncate flex-1")
                # Marks the card while it is closed: its problems are inside
                mark = ui.icon("warning").classes("text-base text-amber-600")
                mark.set_visibility(False)
                ui.badge(model.KIND_LABEL.get(kind or "", "?"), color="grey-6").props("outline")
                with ui.row().classes("gap-0 no-wrap").on("click.stop", lambda: None):
                    ui.button(icon="delete", on_click=lambda i=index: remove(editor, i)).props(
                        "flat round dense size=sm color=negative").tooltip("Delete trigger")
        with ui.column().classes("w-full gap-2 p-2 border-t border-slate-100"):
            with ui.row().classes("w-full gap-2 items-center"):
                own = editor._text_field(base + ["id"], "Trigger id", classes="w-40", on_blur_only=True)
                own.props(f"placeholder='{trigger_id}'")
                own.tooltip("Optional name; default: its kind. Its on/off state is kept under this id, so "
                            "renaming it switches it off.")
                for spec in model.FIELDS.get(kind or "", []):
                    _field(editor, trigger, base, spec)
            if kind == "watch":
                _watch_args(editor, trigger, base)
            _inputs(editor, trigger, base, kind)
            problems = ui.label("").classes("text-xs text-rose-600 whitespace-pre-line")
    editor._trigger_headers[index] = (summary, problems, trigger_id, mark)


def _field(editor: FlowEditor, trigger: dict[str, Any], base: list, spec: model.TriggerField) -> None:
    path = base + list(spec.key)
    value = editor.doc.get(path)
    if spec.widget == "bool":
        widget = ui.checkbox(spec.label, value=bool(value), on_change=lambda e, p=path: _set(
            editor, p, True if e.value else None)).props("dense").classes("text-xs")
    elif spec.widget == "select":
        options = _options(editor, spec.source)
        if value is not None and str(value) not in options:
            options = options + [str(value)]
        widget = ui.select(
            options, value=None if value is None else str(value), label=spec.label, with_input=True,
            on_change=lambda e, p=path, k=spec.key: _select(editor, p, k, e.value or None),
        ).props("dense outlined options-dense clearable").classes("min-w-[180px] flex-1 text-xs")
    elif spec.widget == "statuses":
        current = value if isinstance(value, list) else [value] if value else []
        widget = ui.select(
            model.STATUS_OPTIONS, value=[str(v) for v in current], label=spec.label, multiple=True,
            on_change=lambda e, p=path: _set(editor, p, model.list_value(", ".join(e.value or [])), structural=True),
        ).props("dense outlined options-dense use-chips").classes("min-w-[200px] flex-1 text-xs")
    elif spec.widget == "list":
        widget = ui.input(spec.label, value=model.list_text(value)).props("dense outlined").classes(
            "min-w-[160px] flex-1 text-xs")
        widget.on_value_change(lambda e, p=path: _set(editor, p, model.list_value(e.value)))
    elif spec.widget == "json":
        widget = ui.textarea(spec.label, value=model.json_text(value)).props("dense outlined autogrow").classes(
            "w-full text-xs font-mono")
        # On leaving the field: half-typed JSON would be stored as text
        widget.on("blur", lambda e, p=path, w=widget: _set(editor, p, model.json_value(w.value), structural=True))
    else:
        widget = ui.input(spec.label, value="" if value is None else str(value)).props(
            "dense outlined").classes("min-w-[160px] flex-1 text-xs")
        widget.on_value_change(lambda e, p=path: _set(editor, p, e.value or None))
        if spec.key == ("schedule",):
            _cron_presets(widget)
    if spec.hint:
        widget.tooltip(spec.hint)


def _select(editor: FlowEditor, path: list, key: tuple, value: Any) -> None:
    """Another watched tool takes other arguments: the old ones go."""
    if key == ("watch", "tool") and editor._can_edit() and not editor._syncing \
            and value != editor.doc.get(path):
        editor.doc.delete(path[:-1] + ["args"])
    _set(editor, path, value, structural=True)


def _watch_args(editor: FlowEditor, trigger: dict[str, Any], base: list) -> None:
    """The arguments of the watched tool, one field each (as `args:`): what
    to read, which search, which URL."""
    watch = trigger.get("watch") if isinstance(trigger.get("watch"), dict) else {}
    info = editor.tools.get(str(watch.get("tool") or ""))
    if info is None or not info.parameters:
        return
    args = watch.get("args") if isinstance(watch.get("args"), dict) else {}
    with ui.expansion(f"Arguments of {info.name} ({len(args)})", icon="tune",
                      value=bool(args) or any(p.required for p in info.parameters)).classes(
        "w-full bg-slate-50 border border-slate-200 rounded-md"
    ).props("dense"):
        with ui.column().classes("w-full gap-1 p-1"):
            ui.label(info.description or info.summary).classes("text-[11px] text-slate-500")
            for param in info.parameters:
                path = base + ["watch", "args", param.name]
                value = args.get(param.name)
                label = param.name + (" *" if param.required else "")
                tip = " · ".join(t for t in (param.type, param.description,
                                             f"default: {param.default}" if param.default not in (None, "") else "")
                                 if t)
                if param.type == "true/false":
                    widget = ui.checkbox(label, value=bool(value), on_change=lambda e, p=path: _set(
                        editor, p, True if e.value else None)).props("dense").classes("text-xs")
                else:
                    shown = model.list_text(value) if param.type.startswith("list") else (
                        "" if value is None else str(value))
                    widget = ui.input(label, value=shown).props("dense outlined").classes("w-full text-xs")
                    if param.type.startswith("list"):
                        widget.props("hint='several: separated by commas'")
                    widget.on_value_change(lambda e, p=path, t=param.type: _set(editor, p, model.arg_value(t, e.value)))
                widget.tooltip(tip)


def _cron_presets(field: ui.input) -> None:
    with field.add_slot("append"):
        with ui.button(icon="schedule").props("flat round dense size=sm color=primary") as button:
            button.tooltip("Common schedules")
            with ui.menu().props("dense"):
                for label, expression in model.CRON_PRESETS:
                    ui.menu_item(f"{label}  ·  {expression}",
                                 on_click=lambda _, f=field, x=expression: f.set_value(x)).classes("text-xs")


def _options(editor: FlowEditor, source: Any) -> list[str]:
    if source == "flows":
        return ["*"] + sorted(editor.flows)
    if source == "tools":
        return sorted(name for name, info in editor.tools.items() if getattr(info, "read_only", False))
    if source == "knowledge":
        return ["."] + list(editor.knowledge_folders)
    if source == "inputs":
        return _declared(editor) or ["file"]
    return list(source or [])


def _declared(editor: FlowEditor) -> list[str]:
    fields = editor.doc.get(["inputs"])
    return [str(f.get("name")) for f in fields if isinstance(f, dict) and f.get("name")] if isinstance(
        fields, list) else []


def _inputs(editor: FlowEditor, trigger: dict[str, Any], base: list, kind: str | None) -> None:
    """The inputs its runs start with: plain values, or for the kinds that
    have something to refer to, templates ({{ data.id }})."""
    mapping = trigger.get("inputs")
    mapping = mapping if isinstance(mapping, dict) else {}
    # What the trigger hands over by itself does not need an entry
    automatic = {str(trigger.get("input") or "file")} if kind == "folder" else (
        set(MAIL_INPUTS) if kind == "mail" else set())
    missing = [n for n in _declared(editor) if n not in mapping and n not in automatic]
    references = list(model.REFERENCES.get(kind or "", []))
    if kind == "webhook" and isinstance(trigger.get("webhook"), dict):
        references += model.body_references(trigger["webhook"].get("example"))
    with ui.expansion(f"Inputs of its runs ({len(mapping)})", icon="alt_route", value=bool(mapping)).classes(
        "w-full bg-slate-50 border border-slate-200 rounded-md"
    ).props("dense"):
        with ui.column().classes("w-full gap-1 p-1"):
            if automatic:
                ui.label("Set by the trigger: " + ", ".join(sorted(automatic))
                         + (" (as far as the flow declares them)" if kind == "mail" else "")).classes(
                    "text-[11px] text-slate-500")
            for name in mapping:
                with ui.row().classes("w-full items-center gap-2 no-wrap"):
                    ui.input(value=str(name)).props("dense outlined").classes("w-1/3 font-mono text-xs").on(
                        "blur", lambda e, n=name: editor._rename_input(base + ["inputs", n], e))
                    value = editor._text_field(base + ["inputs", name], None, classes="flex-1")
                    if references:
                        _reference_menu(value, references)
                    ui.button(icon="delete", on_click=lambda n=name: editor._set_structural(
                        base + ["inputs", n], None)).props("flat round dense size=sm color=red").tooltip(
                        "Remove input")
            with ui.row().classes("gap-1"):
                ui.button("Add input", icon="add", on_click=lambda m=mapping: editor._add_input(
                    base + ["inputs"], m)).props("flat dense size=sm color=primary no-caps")
                if missing:
                    ui.button(f"Add flow inputs ({', '.join(missing)})", icon="playlist_add",
                              on_click=lambda m=missing: _add_declared(editor, base, m)).props(
                        "flat dense size=sm color=primary no-caps").tooltip(
                        "An entry for every declared flow input the trigger does not set yet")


def _reference_menu(field: ui.input, references: list[tuple[str, str]]) -> None:
    with ui.button(icon="data_object").props("flat round dense size=sm color=primary") as button:
        button.tooltip("Insert a value of the event")
        with ui.menu().props("dense"):
            for label, expression in references:
                ui.menu_item(f"{expression}  ·  {label}",
                             on_click=lambda _, f=field, x=expression: editor_insert(f, x)).classes(
                    "text-xs font-mono")


def editor_insert(field: ui.input, expression: str) -> None:
    current = (field.value or "").strip()
    field.value = expression if not current else f"{current} {expression}"


def _set(editor: FlowEditor, path: list, value: Any, structural: bool = False) -> None:
    """A field of the trigger at path[:2]; `webhook: true` becomes a mapping
    when one of its options is set."""
    if editor._syncing or not editor._can_edit():
        return
    if len(path) == 4 and path[2] == "webhook" and not isinstance(editor.doc.get(path[:3]), dict):
        if value is None:
            return
        editor.doc.set(path[:3], {})
    if structural:
        editor._set_structural(path, value)
    else:
        editor._set(path, value)


def _add_declared(editor: FlowEditor, base: list, names: list[str]) -> None:
    if not editor._can_edit():
        return
    for name in names:
        editor.doc.set(base + ["inputs", name], "")
    editor._changed(structural=True)


def add(editor: FlowEditor, kind: str) -> None:
    if not editor._can_edit():
        return
    editor.doc.ensure_key_before(["triggers"], [], before="steps")
    editor.doc.append(["triggers"], model.new_trigger(kind, sorted(editor.flows), _options(editor, "tools")))
    count = len(editor.doc.get(["triggers"]) or [])
    editor._open["trigger:section"] = True
    editor._open[f"trigger:{count - 1}"] = True
    editor._changed(structural=True)


def remove(editor: FlowEditor, index: int) -> None:
    if not editor._can_edit():
        return
    editor.doc.remove(["triggers"], index)
    if not editor.doc.get(["triggers"]):
        editor.doc.delete(["triggers"])
    # Open states are kept by position: the cards after it move up
    for i in range(index, index + 50):
        editor._open[f"trigger:{i}"] = editor._open.pop(f"trigger:{i + 1}", False)
    editor._changed(structural=True)


def refresh(editor: FlowEditor, local: list[str], server: list[Any]) -> None:
    """Updates each card's preview and problems after a change (no rebuild)."""
    triggers = editor.doc.get(["triggers"])
    triggers = triggers if isinstance(triggers, list) else []
    total: list[tuple[str, str]] = []
    for index, (summary, problems, trigger_id, mark) in getattr(editor, "_trigger_headers", {}).items():
        if index < len(triggers):
            summary.set_text(model.preview(triggers[index]))
        items = model.problems_for(index, trigger_id, local, server)
        total += items
        problems.set_text("\n".join(("✖ " if sev == "error" else "⚠ ") + msg for sev, msg in items))
        color = "text-rose-600" if any(sev == "error" for sev, _ in items) else "text-amber-700"
        problems.classes(replace=f"text-xs whitespace-pre-line {color}")
        mark_problems(mark, items)
    box = getattr(editor, "_triggers_box", None)
    if box is not None:
        box.props(f'caption="{problem_count(total)}"' if total else "remove=caption")


def problem_count(items: list[tuple[str, str]]) -> str:
    """'1 error, 2 warnings' for a closed section's caption."""
    errors = sum(sev == "error" for sev, _ in items)
    warnings = len(items) - errors
    parts = ([f"✖ {errors} error{'s' if errors != 1 else ''}"] if errors else []) + (
        [f"⚠ {warnings} warning{'s' if warnings != 1 else ''}"] if warnings else [])
    return ", ".join(parts)


def mark_problems(mark: ui.icon, items: list[tuple[str, str]]) -> None:
    mark.set_visibility(bool(items))
    if items:
        error = any(sev == "error" for sev, _ in items)
        mark.props(f'name={"error" if error else "warning"}')
        mark.classes(replace=f"text-base {'text-rose-600' if error else 'text-amber-600'}")
        mark.tooltip("\n".join(msg for _, msg in items))
