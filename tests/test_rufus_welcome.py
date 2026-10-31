"""The panel beside Rufus says where the project stands, with what to do
when something is missing; his abilities follow his file."""

import asyncio
from types import SimpleNamespace as NS

from visual_agent_forge.frontend.components import rufus_welcome


def client(files=0, flows=("vaf_build_flow",), waiting=0):
    async def status():
        return NS(counts=NS(files=files)), None

    async def flow_list():
        return [NS(id=f) for f in flows], None

    async def dashboard(days, limit):
        return NS(waiting=[object()] * waiting), None

    return NS(knowledge=NS(status=status), flows=NS(list=flow_list), dashboard=NS(get=dashboard))


def test_a_new_project_says_what_to_do_first():
    lines = asyncio.run(rufus_welcome.project_lines(client()))
    assert lines == ["📚 No documents yet: add some in *Knowledge*, or give him a link to keep",
                     "🔀 No flows of your own yet: *Flows › Build a flow* writes one with you"]


def test_a_project_in_use_counts_and_names_what_waits():
    lines = asyncio.run(rufus_welcome.project_lines(client(files=12, flows=("vaf_build_flow", "invoice"), waiting=2)))
    assert lines == ["📚 12 document(s) in Knowledge", "🔀 1 flow(s), and *Build a flow* to make more",
                     "✋ 2 thing(s) wait for you (reviews, approvals): see the dashboard"]


def test_every_ability_names_a_tool_or_skill_rufus_has():
    from visual_agent_forge.backend.core import agent_loader

    rufus = agent_loader.load_from_file(agent_loader.BUILTIN_AGENTS_DIR / "rufus.md")
    has = set(rufus.tools) | set(rufus.skills)
    assert {need for need, *_ in rufus_welcome.ABILITIES} <= has
