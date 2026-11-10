"""
Visual Agent Forge - Create and delete definition files
=======================================================
Shared "new", "delete" and "take over" actions for agents/*.md, tasks/*.md
and flows/*.md, used by the chat UI, a flow run's result, the flow editor
and the inspectors.

After a change, the event ``definitions_changed`` is emitted on the bus
with ``{"kind", "name", "action", "client"}``; views of the same browser
tab (``client``) reload their selectors.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from nicegui import ui

from visual_agent_forge.config import settings
from visual_agent_forge.frontend.components.definition_text import extract_definitions, name_of, take_over_label
from visual_agent_forge.frontend.components.event_bus import bus
from visual_agent_forge.schemas.files import definition_slug  # the views import it from here

DEFINITIONS_CHANGED = "definitions_changed"

# Files VAF needs, with why: they cannot be deleted from the UI (the chat
# and new flows fall back to vaf_default). Built-in flows and tasks (Build a
# flow) need no entry: they are not project files, only their copies are
PROTECTED = {
    ("agents", "vaf_default"): "the fallback agent",
}

LABELS = {"agents": "agent", "tasks": "task", "flows": "flow"}



def open_definition(kind: str, text: str) -> None:
    """An agent, task, skill or flow file (from a chat answer or a flow's
    result) into its editor, unsaved."""
    if kind == "flow":
        # The Flows view opens it in Edit mode, unsaved
        bus.emit("switch_view", {"view": "flows", "draft": text})
    elif kind == "skill":
        bus.emit("open_inspector", {"mode": "skill_config", "skill_id": name_of(text), "content": text})
    elif kind == "task":
        bus.emit("open_inspector", {"mode": "task_config", "task_id": definition_slug(name_of(text)), "content": text})
    else:
        bus.emit("open_inspector", {"mode": "agent_config", "agent_id": definition_slug(name_of(text)), "content": text})


def take_over_buttons(text: str, on_flow: Callable[[str], Any] | None = None,
                      api_client: Any = None) -> None:
    """A "→ Flow editor" / "→ Task inspector" … button per definition file
    in `text`; `on_flow` takes a flow instead of the Flows view. With
    `api_client` and a flow that brings new files, "Take over all" first."""
    found = extract_definitions(text)
    if api_client is not None and len(found) > 1 and any(kind == "flow" for kind, _ in found):
        ui.button("Take over all", icon="done_all", on_click=lambda: take_over_all(api_client, found, on_flow)).props(
            "unelevated dense no-caps color=primary").classes("self-end").tooltip(
            "Saves the task and agent files (one named like a file of the project replaces it; git keeps "
            "the old one), then the flow goes into the editor, not saved yet: one click instead of three")
    for kind, file_text in found:
        label, tip = take_over_label(kind, name_of(file_text), several=len(found) > 1)
        action = (lambda t=file_text: on_flow(t)) if kind == "flow" and on_flow else \
            (lambda k=kind, t=file_text: open_definition(k, t))
        ui.button(label, icon="east", on_click=action).props(
            "dense flat no-caps color=primary").classes("self-end").tooltip(tip)


async def take_over_all(api_client: Any, found: list[tuple[str, str]],
                        on_flow: Callable[[str], Any] | None = None) -> None:
    """Saves the agents and tasks a build brings, a changed one over the
    project's file (where it is, sub-folder too: the builder changes the
    agent the flow uses, e.g. its options), and takes the flow into the
    editor, unsaved, where its check now finds them."""
    saved, replaced, kept = [], [], []
    for kind, file_text in found:
        if kind not in ("agent", "task"):
            continue
        folder = f"{kind}s"
        name = definition_slug(name_of(file_text))
        if not name:
            continue
        existing, _ = await api_client.files.definition_paths(folder)
        path = (existing or {}).get(name)
        _, err = await api_client.files.save_file_content(folder, path or f"{name}.md", file_text)
        if err:
            kept.append((kind, file_text, f"{folder}/{path or name + '.md'} ({err})"))
            continue
        (replaced if path else saved).append(f"{folder}/{path or name + '.md'}")
        notify_changed(folder, name, "saved" if path else "created")
    flow = next((text for kind, text in found if kind == "flow"), None)
    # Message first: taking the flow over may rebuild what holds this button
    parts = [f"Saved {', '.join(saved)}." if saved else "",
             f"Replaced {', '.join(replaced)} (git has the old version)." if replaced else ""]
    if kept:
        parts.append(f"Not saved: {', '.join(path for _, _, path in kept)}.")
    if flow is not None:
        # Beside the editor too: the flow looked done there, and a run started
        # the old file (the minutes flow's second pass, never saved)
        parts.append("The flow is in the editor, not saved yet: check it, then Save; a run starts the saved file.")
    ui.notify(" ".join(p for p in parts if p), color="positive" if not kept else "warning", multi_line=True)
    if flow is not None:
        if on_flow is not None:
            await on_flow(flow)
        else:
            open_definition("flow", flow)


async def definition_path(api_client: Any, kind: str, name: str) -> str:
    """The file of an agent, task or flow below its folder, e.g.
    'arbeitszeugnis/zeugnis_pruefer.md': files may sit in sub-folders, the
    id is the file name. A new one (or an unreachable backend) goes directly
    into the folder."""
    paths, _ = await api_client.files.definition_paths(kind)
    return (paths or {}).get(name) or f"{name}.md"


def grouped_options(labels: dict[str, str], paths: dict[str, str], first: str | None = None) -> dict[str, str]:
    """Selector options in folder order: the ones directly in the folder
    first, then each sub-folder's, labelled 'folder › name'; `first` (Build
    a flow, where new flows come from) ahead of all."""
    def folder(key: str) -> str:
        path = paths.get(key) or ""
        return path.rsplit("/", 1)[0] if "/" in path else ""

    ordered = sorted(labels, key=lambda key: (key != first, folder(key), str(labels[key]).lower()))
    return {key: f"{folder(key)} › {labels[key]}" if folder(key) else labels[key] for key in ordered}


def _yaml_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def new_agent_text(name: str) -> str:
    return (
        "---\n"
        f"name: {_yaml_string(name)}\n"
        f"model: {_yaml_string(settings.DEFAULT_MODEL)}\n"
        "max_tool_turns: 10\n"
        "include_thinking_history: false\n"
        "tools: []\n"
        "skills: []\n"
        "options:\n"
        "  num_ctx: default\n"
        "---\n"
        "You are a helpful assistant.\n"
    )


def new_task_text(name: str) -> str:
    return (
        "---\n"
        f"name: {_yaml_string(name)}\n"
        "description: \n"
        "input_variables:\n"
        "  - topic\n"
        "---\n"
        "Describe the task here. Use input variables like this: {{ topic }}\n"
    )


NEW_TEXT = {"agents": new_agent_text, "tasks": new_task_text}


def _walk_steps(steps: Iterable[Any] | None) -> Iterable[Any]:
    for step in steps or []:
        yield step
        for children in (step.steps, step.then_steps, step.else_steps):
            yield from _walk_steps(children)


def flows_using(flows: Iterable[Any], kind: str, name: str) -> list[str]:
    """Names of the flows (FlowInfo) whose steps use agent/task `name`."""
    attribute = {"agents": "agent_id", "tasks": "task_id"}.get(kind)
    if not attribute:
        return []
    return [
        flow.name
        for flow in flows
        if any(getattr(step, attribute, None) == name for step in _walk_steps(flow.config.steps))
    ]


def only_used_by(flows: Iterable[Any], flow_id: str) -> dict[str, list[str]]:
    """The agents and tasks the flow's steps name that no other flow uses:
    what deleting the flow would leave behind unused."""
    flows = list(flows)
    flow = next((f for f in flows if f.id == flow_id), None)
    if flow is None:
        return {"agents": [], "tasks": []}
    others = [f for f in flows if f.id != flow_id]
    found: dict[str, list[str]] = {"agents": [], "tasks": []}
    for step in _walk_steps(flow.config.steps):
        for kind, name in (("agents", step.agent_id), ("tasks", step.task_id)):
            if name and name not in found[kind] and not flows_using(others, kind, name):
                found[kind].append(name)
    return found


async def _leftovers(api_client: Any, flow_id: str) -> dict[str, list[str]]:
    """The flow's own agents and tasks that are files of this project (not
    built into VAF, not protected) and used by no other flow."""
    flows, err = await api_client.flows.list()
    if err:
        return {"agents": [], "tasks": []}
    found = only_used_by(flows or [], flow_id)
    result: dict[str, list[str]] = {}
    for kind, names in found.items():
        paths, err = await api_client.files.definition_paths(kind)
        files = (paths or {}) if not err else {}
        result[kind] = [n for n in names if n in files and (kind, n) not in PROTECTED]
    return result


async def flows_of(api_client: Any, kind: str, name: str) -> list[str] | None:
    """The flows that use an agent or task (None if flows cannot be read)."""
    flows, err = await api_client.flows.list()
    return None if err else flows_using(flows or [], kind, name)


# A small outlined chip in an inspector's header: a number at a glance,
# the details on a click (the inspector's room goes to the editor)
CHIP_PROPS = "flat dense no-caps padding='0 8px' color=grey-8"
CHIP_CLASSES = "border border-slate-300 rounded-full text-[11px] leading-5 min-h-0 h-6 flex-none"


def usage_badge(names: list[str] | None) -> None:
    """'2 flows' in the header; a click lists them."""
    if names is None:
        return
    label = f"{len(names)} flow{'s' if len(names) != 1 else ''}"
    with ui.button(label).props(CHIP_PROPS).classes(CHIP_CLASSES).tooltip(
            "The flows that use it: an edit changes them too"):
        with ui.menu().props("auto-close"), ui.column().classes("p-2 gap-1"):
            ui.label("Used in" if names else "Used in no flow").classes("text-xs font-bold text-slate-600")
            for name in names:
                ui.label(name).classes("text-xs text-slate-700")


def notify_changed(kind: str, name: str, action: str) -> None:
    try:
        client = ui.context.client
    except RuntimeError:
        client = None
    bus.emit(DEFINITIONS_CHANGED, {"kind": kind, "name": name, "action": action, "client": client})


def is_own_event(data: Any, client: Any) -> bool:
    """True if a definitions_changed event comes from this browser tab."""
    return isinstance(data, dict) and data.get("client") is client


async def create_definition(api_client: Any, kind: str, existing: Iterable[str]) -> str | None:
    """Asks for a name, writes agents/<slug>.md or tasks/<slug>.md from a
    template and returns the slug (None if cancelled or failed)."""
    label = LABELS[kind]
    existing = {str(e).removesuffix(".md") for e in existing}
    with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 min-w-[320px]"):
        ui.label(f"New {label}").classes("text-sm font-bold")
        name = ui.input("Name", placeholder=f"e.g. Invoice check").props("dense outlined autofocus")
        file_label = ui.label("").classes("text-[10px] font-mono text-slate-500")

        def show_file(e: Any) -> None:
            slug = definition_slug(e.value)
            taken = " (exists already)" if slug in existing else ""
            file_label.set_text(f"{kind}/{slug}.md{taken}" if slug else "")

        name.on_value_change(show_file)
        name.on("keydown.enter", lambda: dialog.submit(name.value))
        with ui.row().classes("w-full justify-end gap-2"):
            ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
            ui.button("Create", on_click=lambda: dialog.submit(name.value)).props("color=primary")
    display_name = await dialog
    dialog.delete()
    slug = definition_slug(display_name or "")
    if not slug:
        return None
    if slug in existing:
        ui.notify(f"A {label} '{slug}' exists already.", color="warning")
        return None
    _, err = await api_client.files.save_file_content(
        kind, f"{slug}.md", NEW_TEXT[kind](display_name.strip())
    )
    if err:
        ui.notify(f"Could not create {kind}/{slug}.md: {err}", color="negative")
        return None
    ui.notify(f"Created {kind}/{slug}.md", color="positive")
    notify_changed(kind, slug, "created")
    return slug


async def delete_definition(api_client: Any, kind: str, name: str) -> bool:
    """Asks for confirmation (listing the flows that use it) and deletes
    <kind>/<name>.md. Returns True if the file was deleted."""
    label = LABELS[kind]
    if (kind, name) in PROTECTED:
        ui.notify(f"'{name}' is {PROTECTED[(kind, name)]} and cannot be deleted ({label} files VAF needs; "
                  "`vaf examples update` restores one changed by mistake).", color="warning")
        return False
    builtin, copy = await builtin_state(api_client, kind, name)
    if builtin and not copy:
        ui.notify(f"'{name}' is built into VAF and cannot be deleted; saving it makes a project copy, "
                  "which you can delete again.", color="warning")
        return False
    if copy:
        return await _reset_copy(api_client, kind, name)

    used_in: list[str] = []
    if kind in ("agents", "tasks"):
        flows, err = await api_client.flows.list()
        if not err:
            used_in = flows_using(flows or [], kind, name)
    # A flow's own agents and tasks: offered for deletion with it, or the
    # project fills up with files no flow uses
    leftovers = await _leftovers(api_client, name) if kind == "flows" else {}
    also: dict[tuple[str, str], Any] = {}

    with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 max-w-[400px]"):
        ui.label(f"Delete {kind}/{name}.md?").classes("text-sm font-bold")
        if used_in:
            ui.label(
                f"Used by {len(used_in)} flow(s): {', '.join(used_in)}. "
                "Those steps fail until they get another " + label + "."
            ).classes("text-xs text-amber-700")
        if kind == "flows":
            ui.label(
                "Its run history stays, but runs cannot be restarted without the file."
            ).classes("text-xs text-slate-500")
            if any(leftovers.values()):
                ui.label("No other flow uses these; delete them too?").classes("text-xs font-bold pt-1")
                for task in leftovers.get("tasks", []):
                    also[("tasks", task)] = ui.checkbox(f"tasks/{task}", value=True).props("dense")
                for agent in leftovers.get("agents", []):
                    also[("agents", agent)] = ui.checkbox(f"agents/{agent}", value=False).props("dense")
                if leftovers.get("agents"):
                    ui.label("Agents also work in the chat and as sub-agents: off unless you tick them."
                             ).classes("text-[11px] text-slate-500")
        ui.label(
            "The file is removed from the project folder; if the project is a git "
            "repository and the file was committed, git can restore it."
        ).classes("text-xs text-slate-500")
        with ui.row().classes("w-full justify-end gap-2"):
            ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
            ui.button("Delete", on_click=lambda: dialog.submit(True)).props("color=negative")
    confirmed = await dialog
    dialog.delete()
    if not confirmed:
        return False

    path = await definition_path(api_client, kind, name)
    _, err = await api_client.files.delete_file(kind, path)
    if err:
        ui.notify(f"Could not delete {kind}/{path}: {err}", color="negative")
        return False
    ui.notify(f"Deleted {kind}/{path}", color="positive")
    notify_changed(kind, name, "deleted")
    for (other_kind, other), box in also.items():
        if not box.value:
            continue
        other_path = await definition_path(api_client, other_kind, other)
        _, err = await api_client.files.delete_file(other_kind, other_path)
        if err:
            ui.notify(f"Could not delete {other_kind}/{other_path}: {err}", color="negative")
            continue
        ui.notify(f"Deleted {other_kind}/{other_path}", color="positive")
        notify_changed(other_kind, other, "deleted")
    return True


async def builtin_state(api_client: Any, kind: str, name: str) -> tuple[bool, bool]:
    """(built into VAF, the project has its own copy) for a flow or task."""
    if kind == "flows":
        info, err = await api_client.flows.get(name)
        return (bool(info.builtin), bool(info.overridden)) if info and not err else (False, False)
    if kind == "tasks":
        tasks, err = await api_client.tasks.list()
        found = next((t for t in tasks or [] if t.task_id == name), None) if not err else None
        return (found.builtin, found.overridden) if found else (False, False)
    return False, False


async def _reset_copy(api_client: Any, kind: str, name: str) -> bool:
    """Deleting the project copy of a built-in flow or task: the built-in
    one, current with VAF, takes its place."""
    with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 max-w-[400px]"):
        ui.label(f"Reset {kind}/{name}.md to built-in?").classes("text-sm font-bold")
        ui.label(f"Deletes the project's copy; the built-in {LABELS[kind]}, current with VAF, takes its place. "
                 "Your changes in the copy are gone (git can restore a committed one).").classes(
            "text-xs text-slate-500")
        with ui.row().classes("w-full justify-end gap-2"):
            ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
            ui.button("Reset", on_click=lambda: dialog.submit(True)).props("color=negative")
    confirmed = await dialog
    dialog.delete()
    if not confirmed:
        return False
    path = await definition_path(api_client, kind, name)
    _, err = await api_client.files.delete_file(kind, path)
    if err:
        ui.notify(f"Could not delete {kind}/{path}: {err}", color="negative")
        return False
    ui.notify(f"{kind}/{name}.md is the built-in one again", color="positive")
    notify_changed(kind, name, "reset")
    return True


def builtin_badge(copy: bool, label: str) -> None:
    """The mark agents have in their inspector: built in, or a project copy of it."""
    ui.badge("project copy" if copy else "built-in", color="grey-6").props("outline").tooltip(
        f"This project's copy of a built-in {label}; deleting it brings the built-in one back"
        if copy else f"Ships with VAF and improves with its updates; saving creates a project copy")


def delete_button(on_click: Any, tooltip: str) -> ui.button:
    """Red dustbin, the same everywhere (sessions, runs, inspectors)."""
    return (
        ui.button(icon="delete", on_click=on_click)
        .props("flat round dense size=sm color=red")
        .tooltip(tooltip)
    )


def add_button(tooltip: str) -> ui.button:
    """Blue 'new' button for a select's append slot. Attach the handler
    with .on("click.stop", ...) so the dropdown stays closed."""
    return ui.button(icon="add_circle").props("flat round dense color=primary size=sm").tooltip(tooltip)


def with_definition(prompt: str, title: str, text: str) -> str:
    """The prompt with a definition file appended, e.g. for a review. Four
    backticks: the file's own code blocks do not end the block."""
    return f"{prompt}\n\n{title}:\n\n````markdown\n{text.rstrip()}\n````\n"


async def definition_text(api_client: Any, kind: str, name: str, shown: Callable[[str], str | None] | None) -> str | None:
    """The file as the inspector shows it (with unsaved edits), else as saved."""
    text = shown(name) if shown else None
    if text is None:
        saved, err = await api_client.files.download_as_text(kind, await definition_path(api_client, kind, name))
        text = None if err else saved
    return text or None


class IncludeBox:
    """'Include …' beside the chat input of the Agents, Tasks and Skills
    views: sends the edited file along with the next message, for the
    builder in Edit mode. Hidden in Run mode, where the agent under test
    must not see its own definition."""

    def __init__(self, label: str, what: str, load: Callable[[], Awaitable[tuple[str, str] | None]]):
        """`load()` returns (title, text) of the file or None if there is none."""
        self.label = label
        self.what = what
        self.load = load
        self.box: ui.checkbox | None = None

    def render(self, visible: bool) -> None:
        self.box = ui.checkbox(self.label).props("dense").classes("text-xs text-slate-600 flex-none").tooltip(
            f"Send the {self.what} as it is in the inspector (also unsaved edits) with this message, "
            "e.g. for a review. Unticks itself after sending."
        )
        self.set_visible(visible)

    def set_visible(self, visible: bool) -> None:
        if self.box:
            self.box.set_visibility(visible)
            if not visible:
                self.box.set_value(False)

    async def prepare(self, prompt: str) -> str:
        if not (self.box and self.box.value and self.box.visible):
            return prompt
        self.box.set_value(False)  # once: the history keeps it
        found = await self.load()
        if not found:
            ui.notify(f"There is no {self.what} to include yet.", color="warning")
            return prompt
        return with_definition(prompt, *found)
