"""Take over all: the files a build brings are saved, a changed one over
the project's file where it is (Build a flow changes the agents and tasks
a flow uses)."""

import asyncio

from visual_agent_forge.frontend.components import definition_files


class Files:
    def __init__(self, existing):
        self.existing = existing
        self.saved = []

    async def definition_paths(self, folder):
        return self.existing.get(folder, {}), None

    async def save_file_content(self, folder, path, text):
        self.saved.append(f"{folder}/{path}")
        return {}, None


class Client:
    def __init__(self, existing):
        self.files = Files(existing)


def test_a_changed_agent_replaces_the_projects_file_a_new_task_is_added(monkeypatch):
    notes, flows = [], []
    monkeypatch.setattr(definition_files.ui, "notify", lambda text, **_: notes.append(text))
    monkeypatch.setattr(definition_files, "notify_changed", lambda *args: None)
    client = Client({"agents": {"source_rater": "research/source_rater.md"}, "tasks": {}})
    found = [("flow", "---\nname: Collect\n---\n"),
             ("agent", "---\nname: source_rater\noptions:\n  think: false\n---\nRate.\n"),
             ("task", "---\nname: rate_source\n---\nRate {{ text }}\n")]

    async def take(text):
        flows.append(text)

    asyncio.run(definition_files.take_over_all(client, found, on_flow=take))
    # Where the file is, in its sub-folder; the new one at the top
    assert client.files.saved == ["agents/research/source_rater.md", "tasks/rate_source.md"]
    assert notes == ["Saved tasks/rate_source.md. Replaced agents/research/source_rater.md (git has the old version). "
                     "The flow is in the editor, not saved yet: check it, then Save; a run starts the saved file."]
    assert flows == ["---\nname: Collect\n---\n"]
