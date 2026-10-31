"""
Visual Agent Forge - Rufus's welcome
====================================
The inspector beside Rufus until he needs it for something else (a
document he made, a source he cites): what he can do, a few questions to
start with, and where the project stands. A first impression, so it says
what is there rather than what could be.

What he can do follows his file: a line shows only when he has the tool
or skill for it (a project copy without knowledge_search has no line
about documents).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nicegui import ui

# (tool or skill he needs, icon, what he can do, a question to start with)
ABILITIES = (
    ("knowledge_search", "menu_book", "Answers from your documents in Knowledge, naming the file",
     "What do my documents say about "),
    ("knowledge_add", "library_add", "Takes web pages and files into Knowledge, after you approve",
     "Take this page into Knowledge: "),
    ("run_flows", "account_tree", "Finds a flow for a job, starts it and tells you how it went",
     "Which flows do I have, and what do they do?"),
    ("run_flows", "auto_awesome", "Points you to *Build a flow* when a job should run as a flow",
     "I would like to automate this: "),
    ("vaf_help", "help_outline", "Answers questions about VAF from its documentation",
     "How do review steps in a flow work?"),
    ("memory_store_fact", "psychology", "Remembers what matters to you, across conversations",
     "Here is something about me you should remember: "),
)


async def render_welcome(container: Any, api_client: Any, on_prompt: Callable[[str], None],
                         on_file: Callable[[], Any]) -> None:
    config, _ = await api_client.agents.fetch_config("rufus")
    has = set(config.tools or []) | set(config.skills or []) if config else set()
    container.clear()
    with container:
        with ui.row().classes("w-full items-center justify-between pb-2 border-b border-slate-200 flex-none"):
            ui.label("RUFUS").classes("text-xs font-bold text-slate-400 tracking-wider")
            ui.button(icon="description", on_click=on_file).props("flat round dense color=grey-7").tooltip(
                "His file: model, tools, skills and instructions")
        with ui.column().classes("w-full gap-3 overflow-y-auto"):
            ui.markdown("Talk with Rufus as with a colleague who knows this project. "
                        "One ongoing conversation: he remembers what you told him. "
                        "What he shows you appears here.").classes("text-sm text-slate-700")
            abilities = [a for a in ABILITIES if a[0] in has]
            if abilities:
                with ui.column().classes("w-full gap-1"):
                    ui.label("WHAT HE CAN DO").classes("text-[10px] font-bold text-slate-400 tracking-wider")
                    for _, icon, text, prompt in abilities:
                        with ui.row().classes("w-full items-center gap-2 no-wrap rounded-md px-2 py-1 "
                                              "hover:bg-sky-50 cursor-pointer").on(
                                "click", lambda _, p=prompt: on_prompt(p)):
                            ui.icon(icon).classes("text-sky-600 text-lg")
                            ui.markdown(text).classes("text-sm text-slate-700 flex-1")
                            ui.icon("north_east").classes("text-slate-300 text-sm").tooltip(
                                f"Into the message field: {prompt}")
            with ui.column().classes("w-full gap-1"):
                ui.label("THIS PROJECT").classes("text-[10px] font-bold text-slate-400 tracking-wider")
                for line in await project_lines(api_client):
                    ui.markdown(line).classes("text-xs text-slate-600")


async def project_lines(api_client: Any) -> list[str]:
    """Where the project stands, one fact per line, with what to do when
    something is missing."""
    lines = []
    knowledge, err = await api_client.knowledge.status()
    if not err and knowledge is not None:
        files = knowledge.counts.files
        lines.append(f"📚 {files} document(s) in Knowledge" if files else
                     "📚 No documents yet: add some in *Knowledge*, or give him a link to keep")
    flows, err = await api_client.flows.list()
    if not err and flows is not None:
        own = [f for f in flows if not f.id.startswith("vaf_")]
        lines.append(f"🔀 {len(own)} flow(s)" + (", and *Build a flow* to make more" if
                                                  any(f.id == "vaf_build_flow" for f in flows) else "")
                     if own else "🔀 No flows of your own yet: *Flows › Build a flow* writes one with you")
    dashboard, err = await api_client.dashboard.get(days=7, limit=5)
    if not err and dashboard is not None and dashboard.waiting:
        lines.append(f"✋ {len(dashboard.waiting)} thing(s) wait for you (reviews, approvals): see the dashboard")
    return lines
