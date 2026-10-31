"""The block editor's model: steps as sentences, references as pills with
readable names, the action library."""

from types import SimpleNamespace

from visual_agent_forge.frontend.components.flow_ui.flow_blocks_model import (
    Scope,
    library,
    scope_for,
    segments,
    sentence_parts,
)

STEPS = [
    {"id": "saetze", "type": "tool", "tool": "split_text"},
    {"id": "zuordnung", "name": "Sätze zuordnen", "type": "agent"},
    {"id": "noten", "type": "loop", "item_var": "satz", "over": "{{ steps.zuordnung }}", "steps": [
        {"id": "formel", "type": "condition", "condition": "satz.bereich == 'Gesamtformel'",
         "then": [{"id": "code", "type": "script"}]},
    ]},
]


def test_a_step_reads_as_a_sentence_with_slots():
    assert sentence_parts("agent") == [("text", "Ask "), ("slot", "agent_id"), ("text", " to do "),
                                       ("slot", "task_id")]
    assert sentence_parts("condition") == [("text", "If "), ("slot", "condition")]
    assert sentence_parts("unknown") == [("text", "unknown")]


def test_references_become_pills_with_readable_names():
    scope = scope_for(STEPS, (2, 0, "then", 0))
    assert scope.item_vars == ["satz"] and scope.step_names["zuordnung"] == "Sätze zuordnen"
    parts = segments("Bewerte {{ satz.satz }} aus {{ steps.zuordnung.saetze[0].nr }} ({{ inputs.zeugnis }}), "
                     "{{ loop.index }} von {{ steps.saetze | length }}", scope)
    assert [(p.kind, p.label) for p in parts if p.kind == "ref"] == [
        ("ref", "satz › satz"), ("ref", "Sätze zuordnen › saetze › 0 › nr"), ("ref", "zeugnis"),
        ("ref", "repeat no."), ("ref", "steps.saetze | length")]
    # Nothing is lost: the pieces put together are the value as written
    assert "".join(p.text for p in parts) == ("Bewerte {{ satz.satz }} aus {{ steps.zuordnung.saetze[0].nr }} "
                                             "({{ inputs.zeugnis }}), {{ loop.index }} von {{ steps.saetze | length }}")


def test_a_condition_shows_its_references_as_pills_in_the_code():
    scope = Scope(step_names={"vor": "Vorsortieren"}, item_vars=["satz"])
    text = "not steps.formel and (steps.vor.note.confidence or 0) >= inputs.schwelle and satz.bereich != 'x'"
    parts = segments(text, scope, bare=True)
    assert [p.label for p in parts if p.kind == "ref"] == [
        "formel", "Vorsortieren › note › confidence", "schwelle", "satz › bereich"]
    assert "".join(p.text for p in parts) == text
    # A word that only looks like a variable stays text
    assert [p.kind for p in segments("satzende == 1", scope, bare=True)] == ["text"]


def test_the_library_offers_steps_and_flow_tools_not_tasks():
    tools = {"split_text": SimpleNamespace(summary="Splits a text", category_label="Documents and files", in_flows=True),
             "load_skill_profile": SimpleNamespace(summary="Loads a skill", category_label="Agent helpers",
                                                   in_flows=False)}
    groups = dict(library(tools))
    # The tools are their own entries, by area: no generic 'Use a tool'; a task goes with its agent
    assert [a.label for a in groups["Steps"]][:2] == ["Ask an agent", "If"]
    assert "Tasks" not in groups
    assert groups["Tools · Documents and files"][0].preset == {"tool": "split_text"}
    assert not any("load_skill_profile" == a.label for actions in groups.values() for a in actions)
    # Search over name, description and group
    assert [a.label for _, actions in library(tools, "split") for a in actions] == ["split_text"]
    assert [a.label for _, actions in library(tools, "repeat list") for a in actions] == ["Repeat with each"]


def test_an_action_from_the_library_goes_to_the_blue_line(monkeypatch):
    """Inserted where the target is, the tool set and its required
    arguments mapped; the next action goes after it."""
    import asyncio

    from nicegui import ui

    from visual_agent_forge.frontend.components.flow_ui.flow_block_editor import BlockEditor
    from visual_agent_forge.frontend.components.flow_ui.flow_blocks_model import Action
    from visual_agent_forge.schemas.flows import FlowInfo

    monkeypatch.setattr(ui, "notify", lambda *a, **k: None)
    flow = FlowInfo.model_validate({"id": "f", "name": "F", "file_name": "f.md", "file_path": "flows/f.md",
                                    "config": {"id": "f", "name": "F", "steps": []}})
    editor = BlockEditor(api_client=None, flow=flow)
    editor.doc.set_text("---\nname: F\nsteps:\n  - id: a\n    type: loop\n    over: '[1]'\n    steps: []\n---\n")
    editor.tools = {"move_file": SimpleNamespace(parameters=[SimpleNamespace(name="source", required=True),
                                                              SimpleNamespace(name="copy", required=False)])}
    # Into the empty loop, then after it at the top
    editor._target = ((0,), 0)
    asyncio.run(editor._add_action(Action("move_file", "", "tool", "Tools", preset={"tool": "move_file"})))
    # First in the loop: the loop's item fills its required argument
    inner = editor.doc.get(["steps", 0, "steps"])
    assert inner == [{"id": "tool_step_1", "type": "tool", "tool": "move_file",
                      "inputs": {"source": "{{ item }}"}}]
    assert editor.doc.get(["inputs"]) is None  # nothing left open
    assert editor._target == ((0,), 1) and editor.dirty
    # After the loop: its result first, the rest as declared flow inputs
    editor.tools["two"] = SimpleNamespace(parameters=[SimpleNamespace(name="text", required=True),
                                                      SimpleNamespace(name="folder", required=True)])
    editor._target = None
    asyncio.run(editor._add_action(Action("two", "", "tool", "Tools", preset={"tool": "two"})))
    assert editor.doc.get(["steps", 1, "inputs"]) == {"text": "{{ steps.a }}", "folder": "{{ inputs.folder }}"}
    assert editor.doc.get(["inputs"]) == [{"name": "folder", "type": "text"}]
    asyncio.run(editor._add_action(Action("If", "", "condition", "Steps")))
    assert [s["type"] for s in editor.doc.get(["steps"])] == ["loop", "tool", "condition"]


def test_a_new_step_takes_what_comes_before_it():
    from visual_agent_forge.frontend.components.flow_ui.flow_blocks_model import prefill, source_of

    # After a step: its result; in a loop, first: the item; first in a branch: like the condition
    assert source_of(STEPS, (1,)) == "steps.saetze"
    assert source_of(STEPS, (2, 0)) == "satz"
    assert source_of(STEPS, (2, 0, "then", 0)) == "satz"
    assert source_of(STEPS, (2, 0, "then", 1)) == "steps.code"
    assert source_of(STEPS, (0,)) is None
    # A declared input, a field of the same name, the source itself once, then flow inputs
    assert prefill(["zeugnis", "parts", "text", "by"], "steps.saetze", ["parts"], ["zeugnis"]) == {
        "zeugnis": "{{ inputs.zeugnis }}", "parts": "{{ steps.saetze.parts }}", "text": "{{ steps.saetze }}",
        "by": "{{ inputs.by }}"}
    assert prefill(["satz"], None, [], []) == {"satz": "{{ inputs.satz }}"}


def test_a_block_inserted_in_between_passes_its_result_on(monkeypatch):
    """Inserted between a and b: the new block takes a's result, b takes the
    new block's where it took a's whole; a field of a stays."""
    import asyncio

    from nicegui import ui

    from visual_agent_forge.frontend.components.flow_ui.flow_block_editor import BlockEditor
    from visual_agent_forge.frontend.components.flow_ui.flow_blocks_model import Action, rewire
    from visual_agent_forge.schemas.flows import FlowInfo

    notes = []
    monkeypatch.setattr(ui, "notify", lambda text, **k: notes.append(text))
    flow = FlowInfo.model_validate({"id": "f", "name": "F", "file_name": "f.md", "file_path": "flows/f.md",
                                    "config": {"id": "f", "name": "F", "steps": []}})
    editor = BlockEditor(api_client=None, flow=flow)
    editor.doc.set_text("---\nname: F\nsteps:\n  - id: a\n    type: tool\n    tool: split_text\n"
                        "  - id: b\n    type: tool\n    tool: merge_texts\n    inputs:\n"
                        "      parts: '{{ steps.a }}'\n      fallbacks: '{{ steps.a.parts }}'\n"
                        "  - id: c\n    type: loop\n    over: '{{ steps.b }}'\n    steps: []\n---\n")
    editor.tools = {"one": SimpleNamespace(parameters=[SimpleNamespace(name="text", required=True)])}
    editor._target = ((), 1)
    asyncio.run(editor._add_action(Action("one", "", "tool", "Tools", preset={"tool": "one"})))
    steps = editor.doc.get(["steps"])
    assert [s["id"] for s in steps] == ["a", "tool_step_1", "b", "c"]
    assert steps[1]["inputs"] == {"text": "{{ steps.a }}"}
    assert steps[2]["inputs"] == {"parts": "{{ steps.tool_step_1 }}", "fallbacks": "{{ steps.a.parts }}"}
    assert steps[3]["over"] == "{{ steps.b }}"  # only the block right after it
    assert any("'b' now takes the result of 'tool_step_1' (parts)" in n for n in notes)
    # A review in between does not: its result is the person's answer
    editor._target = ((), 2)
    asyncio.run(editor._add_action(Action("Ask a person", "", "hitl", "Steps")))
    assert editor.doc.get(["steps", 3, "inputs", "parts"]) == "{{ steps.tool_step_1 }}"
    # A repeat, a decision, a review take a whole result too; a condition's code is left alone
    assert rewire({"over": "{{steps.a}}", "state": "{{ steps.a }}", "condition": "steps.a == 1"},
                  "steps.a", "steps.x") == [(["over"], "{{ steps.x }}"), (["state"], "{{ steps.x }}")]
    # First in a repeat: what took the item now takes the new block's result
    assert rewire({"inputs": {"satz": "{{ satz }}"}}, "satz", "steps.x") == [(["inputs", "satz"], "{{ steps.x }}")]


def test_in_a_repeat_agent_task_and_script_take_the_item(monkeypatch):
    """Inside a loop: a task chosen in the block, and a new script, get the
    item; the rebuild comes after the message (it deletes the menu the
    choice was made in, a message after it has nowhere to go)."""
    import asyncio

    from nicegui import ui

    from visual_agent_forge.frontend.components.flow_ui.flow_block_editor import BlockEditor
    from visual_agent_forge.frontend.components.flow_ui.flow_blocks_model import Action, script_params
    from visual_agent_forge.schemas.flows import FlowInfo

    flow = FlowInfo.model_validate({"id": "f", "name": "F", "file_name": "f.md", "file_path": "flows/f.md",
                                    "config": {"id": "f", "name": "F", "steps": []}})
    editor = BlockEditor(api_client=None, flow=flow)
    rebuilt, in_block = [], []
    monkeypatch.setattr(editor, "_rebuild_cards", lambda: rebuilt.append(1))

    def notify(text, **kwargs):
        # From the library the message may come after: the library stays
        assert not (in_block and rebuilt), "a message after the rebuild has nowhere to go"
    monkeypatch.setattr(ui, "notify", notify)
    editor.doc.set_text("---\nname: F\nsteps:\n  - id: noten\n    type: loop\n    item_var: satz\n"
                        "    over: '[1]'\n    steps: []\n---\n")

    async def task_details(task_id):
        variables = {"bewerten": ["satz", "bereich"], "kuerzen": ["text"]}[task_id]
        editor._task_info[task_id] = (variables, ["note"])
        return editor._task_info[task_id]
    monkeypatch.setattr(editor, "_task_details", task_details)
    asked = []

    async def pick(kind):
        asked.append(kind)
        return "bewerten"
    monkeypatch.setattr(editor, "_pick", pick)

    # 'Ask an agent' asks for the task first, then the block comes filled in
    editor._target = ((0,), 0)
    asyncio.run(editor._add_action(Action("Ask an agent", "", "agent", "Steps")))
    base = ["steps", 0, "steps", 0]
    assert asked == ["tasks"] and editor.doc.get(base + ["task_id"]) == "bewerten"
    assert editor.doc.get(base + ["inputs"]) == {"satz": "{{ satz }}", "bereich": "{{ inputs.bereich }}"}
    assert editor.doc.get(["inputs"]) == [{"name": "bereich", "type": "text"}]
    # Another task chosen in the block: its variables are filled in, the message before the rebuild
    rebuilt.clear()
    in_block.append(1)
    asyncio.run(editor._on_task_selected(base, editor.doc.get(base), "kuerzen"))
    in_block.clear()
    assert editor.doc.get(base + ["inputs", "text"]) == "{{ satz }}" and rebuilt

    rebuilt.clear()
    asyncio.run(editor._add_action(Action("Run a script", "", "script", "Steps")))
    script = editor.doc.get(["steps", 0, "steps", 1])
    assert script["script"] == "script_step_1" and script["inputs"] == {"data": "{{ steps.agent_step_1 }}"}
    assert script_params(editor.doc.body, "script_step_1") == ["data"]
    # First in the repeat, a script takes the item under its name
    rebuilt.clear()
    editor._target = ((0,), 0)
    asyncio.run(editor._add_action(Action("Run a script", "", "script", "Steps")))
    assert editor.doc.get(["steps", 0, "steps", 0, "inputs"]) == {"satz": "{{ satz }}"}
    assert "def script_step_2(satz):" in editor.doc.body


def test_a_dragged_block_lands_where_it_was_dropped():
    from visual_agent_forge.frontend.components.flow_ui.flow_blocks_model import move_target

    # Down in the same list: the gap counts after taking it out; its own place is no move
    assert move_target((0,), (), 3) == ((), 2)
    assert move_target((2,), (), 0) == ((), 0)
    assert move_target((1,), (), 1) is None and move_target((1,), (), 2) is None
    # Into a repeat that comes after it: the repeat moved up by one
    assert move_target((0,), (2,), 0) == ((1,), 0)
    assert move_target((0,), (2, "then"), 1) == ((1, "then"), 1)
    # Out of a repeat to the top, into a branch before it
    assert move_target((2, 0), (), 1) == ((), 1)
    assert move_target((3,), (1, "else"), 0) == ((1, "else"), 0)
    # Never into itself
    assert move_target((2,), (2,), 0) is None and move_target((2,), (2, 0, "then"), 0) is None


def test_a_cancelled_choice_adds_no_block(monkeypatch):
    import asyncio

    from visual_agent_forge.frontend.components.flow_ui.flow_block_editor import BlockEditor
    from visual_agent_forge.frontend.components.flow_ui.flow_blocks_model import Action
    from visual_agent_forge.schemas.flows import FlowInfo

    flow = FlowInfo.model_validate({"id": "f", "name": "F", "file_name": "f.md", "file_path": "flows/f.md",
                                    "config": {"id": "f", "name": "F", "steps": []}})
    editor = BlockEditor(api_client=None, flow=flow)
    editor.doc.set_text("---\nname: F\nsteps: []\n---\n")

    async def pick(kind):
        return None
    monkeypatch.setattr(editor, "_pick", pick)
    for step_type in ("agent", "flow"):
        asyncio.run(editor._add_action(Action("x", "", step_type, "Steps")))
    assert editor.doc.get(["steps"]) == [] and not editor.dirty


def test_tools_are_grouped_by_area_with_their_summary():
    from visual_agent_forge.frontend.components.flow_ui.flow_blocks_model import tool_groups
    from visual_agent_forge.schemas.tools import ToolCategory

    tools = {
        "split_text": SimpleNamespace(summary="Splits a text", category=ToolCategory.DOCUMENTS,
                                      category_label="Documents and files", in_flows=True),
        "imap_read_emails": SimpleNamespace(summary="Reads mails", category=ToolCategory.MAIL,
                                            category_label="Mail", in_flows=True),
        "run_sub_agent": SimpleNamespace(summary="A sub-agent", category=ToolCategory.AGENT,
                                         category_label="Agent helpers", in_flows=False),
    }
    assert tool_groups(tools) == [("Mail", [("imap_read_emails", "Reads mails")]),
                                  ("Documents and files", [("split_text", "Splits a text")])]
    assert tool_groups(tools, "mails") == [("Mail", [("imap_read_emails", "Reads mails")])]


def test_dropping_a_block_moves_it_in_the_file():
    from visual_agent_forge.frontend.components.flow_ui.flow_block_editor import BlockEditor
    from visual_agent_forge.schemas.flows import FlowInfo

    flow = FlowInfo.model_validate({"id": "f", "name": "F", "file_name": "f.md", "file_path": "flows/f.md",
                                    "config": {"id": "f", "name": "F", "steps": []}})
    editor = BlockEditor(api_client=None, flow=flow)
    editor.doc.set_text("---\nname: F\nsteps:\n  - id: a\n    type: tool\n    tool: x  # keep me\n"
                        "  - id: b\n    type: tool\n    tool: y\n"
                        "  - id: c\n    type: loop\n    over: '[1]'\n    steps: []\n---\n")
    ids = lambda: [s["id"] for s in editor.doc.get(["steps"])]
    import asyncio
    drop = lambda parent, index: asyncio.run(editor._drop(parent, index))
    # a into the repeat (which moves up once a is out)
    editor._start_drag((0,))
    drop((2,), 0)
    assert ids() == ["b", "c"] and editor.doc.get(["steps", 1, "steps", 0, "id"]) == "a"
    assert "# keep me" in editor.doc.text  # the file's comments come along
    # and back out, to the top
    editor._start_drag((1, 0))
    drop((), 0)
    assert ids() == ["a", "b", "c"] and editor.doc.get(["steps", 2, "steps"]) == []
    # A repeat into its own steps: nothing happens
    editor._start_drag((2,))
    drop((2,), 0)
    assert ids() == ["a", "b", "c"]
    # An action dragged from the library goes where it is dropped, here into the repeat
    from visual_agent_forge.frontend.components.flow_ui.flow_blocks_model import Action
    editor._dragging_action = Action("If", "", "condition", "Steps")
    drop((2,), 0)
    assert editor.doc.get(["steps", 2, "steps", 0, "type"]) == "condition" and ids() == ["a", "b", "c"]


def test_the_builder_sees_the_flow_as_the_blocks_show_it(monkeypatch):
    """The builder panel's run gets the flow as the blocks show it (once it
    has steps), and the result goes into the open editor, unsaved."""
    import asyncio

    from nicegui import ui

    from visual_agent_forge.frontend.components.flow_ui.flow_block_editor import BlockEditor
    from visual_agent_forge.frontend.components.flow_ui.flow_ui import FlowUI
    from visual_agent_forge.schemas.flows import FlowInfo

    monkeypatch.setattr(ui, "notify", lambda *a, **k: None)
    flow = FlowInfo.model_validate({"id": "f", "name": "F", "file_name": "f.md", "file_path": "flows/f.md",
                                    "config": {"id": "f", "name": "F", "steps": []}})
    view = FlowUI(api_client=None, run_store=None)
    view.flow_id = "f"
    view.editor = BlockEditor(api_client=None, flow=flow)
    view.editor.doc.set_text("---\nname: F\nsteps: []\n---\n")
    # An empty flow: the builder writes a new one
    assert view._flow_for_builder() == ""
    view.editor.doc.set_text("---\nname: F\nsteps:\n  - id: a\n    type: tool\n    tool: split_text\n---\n")
    assert "tool: split_text" in view._flow_for_builder()
    # The result goes into the blocks, unsaved
    answer = "---\nname: F\nsteps:\n  - id: b\n    type: tool\n    tool: merge_texts\n---\n"
    asyncio.run(view._take_from_builder(answer))
    assert view.editor.doc.get(["steps", 0, "id"]) == "b" and view.editor.dirty


def test_a_build_beside_build_a_flow_never_replaces_it(monkeypatch):
    """Building from the editor of Build a flow put the result into that
    flow: one Save and the flow that builds flows was gone."""
    import asyncio

    from nicegui import ui

    from visual_agent_forge.frontend.components.definition_files import PROTECTED
    from visual_agent_forge.frontend.components.flow_ui.flow_block_editor import BlockEditor
    from visual_agent_forge.frontend.components.flow_ui.flow_ui import FlowUI
    from visual_agent_forge.schemas.flows import FlowInfo

    monkeypatch.setattr(ui, "notify", lambda *a, **k: None)
    flow = FlowInfo.model_validate({"id": "vaf_build_flow", "name": "Build a flow", "file_name": "vaf_build_flow.md",
                                    "file_path": "flows/vaf_build_flow.md",
                                    "config": {"id": "vaf_build_flow", "name": "Build a flow", "steps": []}})
    view = FlowUI(api_client=None, run_store=None)
    view.flow_id = "vaf_build_flow"
    view.editor = BlockEditor(api_client=None, flow=flow)
    view.editor.doc.set_text("---\nname: Build a flow\nsteps:\n  - id: blocks\n    type: tool\n    tool: split_text\n---\n")
    taken: list[str] = []

    async def take_draft(text):
        taken.append(text)

    view.take_draft = take_draft
    # Its own file is not "the flow to change", and the result becomes a new flow
    assert view._flow_for_builder() == ""
    asyncio.run(view._take_from_builder("---\nname: Reminders\nsteps: []\n---\n"))
    assert taken and view.editor.doc.get(["steps", 0, "id"]) == "blocks" and not view.editor.dirty
    # Neither it nor its tasks can be deleted
    assert {("flows", "vaf_build_flow"), ("tasks", "vaf_draft_flow"), ("tasks", "vaf_correct_flow"),
            ("tasks", "vaf_review_flow")} <= set(PROTECTED)
