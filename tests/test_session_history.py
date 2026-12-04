"""Session history: the model sees the last turns only (older tool results
shortened), the session_history tools find and read everything older."""

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

from flow_helpers import make_project
from tool_helpers import run_tool
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.forge.ollama_agent import agent_factory
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import resolve_job
from visual_agent_forge.backend.forge.tools.library.session_history_tool import (
    session_history_read,
    session_history_search,
)
from visual_agent_forge.backend.models.chat import SessionTurn
from visual_agent_forge.backend.services import job_service, session_history
from visual_agent_forge.backend.services.db_services import (
    save_turn_history,
    save_user_prompt_turn,
    start_assistant_message,
)
from visual_agent_forge.config import settings

SESSION = "s1/child"  # the session run_tool uses

TURNS = [
    ("Find the offer from Miller", [("imap_search", {"query": "Miller"}, "Offer: 12,400 EUR, valid until October")],
     "Miller offers 12,400 EUR, valid until October."),
    ("Summarize the price list", [("tabular_file", {"file": "prices.xlsx"}, "row " * 400)], "Prices rose 4 %."),
    ("What's the weather?", [], "Sunny."),
    ("Draft a reply to Miller", [], "Dear Mr Miller, thank you for your offer ..."),
]


def add_turns(project, session=SESSION, turns=TURNS, days_ago=None):
    db = get_session_by_path(project.db_path)
    try:
        for number, (prompt, tools, answer) in enumerate(turns, 1):
            steps = [{"type": "tool", "name": n, "args": a, "result": r} for n, a, r in tools]
            steps.append({"type": "content", "content": answer})
            save_turn_history(db, session, number, prompt, steps)
        if days_ago:
            for turn in db.query(SessionTurn).filter(SessionTurn.session_id == session):
                turn.created_at = datetime.now(timezone.utc) - timedelta(days=days_ago.get(turn.turn_index, 0))
            db.commit()
    finally:
        db.close()


@pytest.fixture
def project(tmp_path):
    project = make_project(tmp_path)
    add_turns(project, days_ago={1: 3, 2: 3})
    return project


def test_search_by_words_finds_tool_results_too(project):
    result = run_tool(session_history_search, project, query="Miller October")
    assert not result.is_error
    turns = [line for line in result.splitlines() if line.startswith("Turn ")]
    assert turns[0].startswith("Turn 1 ") and turns[1].startswith("Turn 4 ")  # both words beat one
    assert "Tools: imap_search" in result and "Found: " in result
    assert "No earlier turn contains 'invoice'" in run_tool(session_history_search, project, query="invoice")


def test_timeline_without_a_query(project):
    last_two = run_tool(session_history_search, project, limit=2)
    assert "Turns 3-4 of this session (2 earlier ones in this range not shown)" in last_two
    assert "User: What's the weather?" in last_two and "Turn 1 " not in last_two
    old = run_tool(session_history_search, project, until=(datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d"))
    assert "Turn 1 " in old and "Turn 2 " in old and "Turn 3 " not in old
    assert "Turn 3 " in run_tool(session_history_search, project, since="today")
    assert "Turn 2 " in run_tool(session_history_search, project, first_turn=2, last_turn=2)
    assert "not a date" in run_tool(session_history_search, project, since="last week")


def test_compressed_turns_are_short(project):
    listed = run_tool(session_history_search, project, first_turn=2, last_turn=2)
    assert "row row" not in listed  # tool results stay out of the compressed form
    assert "Tools: tabular_file" in listed and "Answer: Prices rose 4 %." in listed


def test_read_a_turn_in_full_with_neighbours(project):
    one = run_tool(session_history_read, project, turn=1)
    assert 'Tool call 1: imap_search({"query": "Miller"})' in one and "valid until October" in one
    window = run_tool(session_history_read, project, turn=3, before=1, after=1)
    headings = [line.split(" · ")[0] for line in window.splitlines() if line.startswith("=== Turn")]
    assert headings == ["=== Turn 2", "=== Turn 3", "=== Turn 4"]
    assert "more characters]" not in run_tool(session_history_read, project, turn=2)  # 2,000 chars fit
    assert "No finished turn 9" in run_tool(session_history_read, project, turn=9)


def test_other_sessions_and_running_turns_stay_out(project):
    add_turns(project, session="s2", turns=[("Secret plan of s2", [], "Hidden.")])
    db = get_session_by_path(project.db_path)
    try:
        turn_id = save_user_prompt_turn(db, SESSION, 5, "Current question about Miller")
        start_assistant_message(db, turn_id)  # the turn running now
    finally:
        db.close()
    assert "Secret" not in run_tool(session_history_search, project, query="secret plan")
    listed = run_tool(session_history_search, project, limit=10)
    assert "Current question" not in listed and "Turn 4 " in listed


# --- the model's context ------------------------------------------------------------------


class RecordingOrchestrator:
    seen: list = []

    def run_turn_stream(self, turn_index, messages):
        RecordingOrchestrator.seen = messages
        yield from ()
        return [{"role": "assistant", "content": "ok"}], None


def run_chat(project, agent="helper"):
    job = resolve_job(project=project, session_id=SESSION, agent_id=agent, prompt="And now?", isolated=False)
    asyncio.run(job_service.run_agent_worker(job))
    return RecordingOrchestrator.seen


@pytest.fixture
def chat(project, monkeypatch):
    project.agents_dir.mkdir(parents=True, exist_ok=True)
    (project.agents_dir / "helper.md").write_text("---\nname: helper\nmodel: m\ntools: ['*']\n---\nHelp.\n")
    (project.agents_dir / "plain.md").write_text("---\nname: plain\nmodel: m\ntools: [calculator]\n---\nHelp.\n")
    monkeypatch.setattr(agent_factory.AgentFactory, "create_from_file", lambda self, *a, **kw: RecordingOrchestrator())
    monkeypatch.setattr(settings, "HISTORY_TURNS", 2)
    return project


def test_the_model_gets_the_last_turns_and_a_note_about_older_ones(chat):
    messages = run_chat(chat)
    prompts = [m["content"] for m in messages if m["role"] == "user"]
    assert prompts[:2] == ["What's the weather?", "Draft a reply to Miller"]
    assert prompts[-1].startswith("[Session: 2 earlier turns not shown here (you see the last 2).")
    assert prompts[-1].endswith("And now?")
    db = get_session_by_path(chat.db_path)
    try:  # the saved prompt is the user's own
        assert session_history.load_turns(db, SESSION, first=5)[0].prompt == "And now?"
    finally:
        db.close()


def test_no_note_without_the_tool(chat):
    prompts = [m["content"] for m in run_chat(chat, agent="plain") if m["role"] == "user"]
    assert prompts[-1] == "And now?"


def turn(turn_id, result, name="read"):
    return [
        {"role": "user", "turn_id": turn_id, "turn_index": int(turn_id), "content": "q"},
        {"role": "assistant", "turn_id": turn_id, "turn_index": int(turn_id),
         "steps": [{"type": "tool", "name": name, "args": {}, "result": result}, {"type": "content", "content": "a"}]},
    ]


def test_older_results_stay_whole_while_the_history_fits():
    # 3 x 5,000 characters in a 32k context: far below half of it
    messages = session_history.fit_history(turn("6", "w" * 5000) + turn("7", "x" * 5000) + turn("8", "y" * 5000),
                                           32768, 0.5)
    assert [m["steps"][0]["result"] for m in messages[1::2]] == ["w" * 5000, "x" * 5000, "y" * 5000]


def test_beyond_the_share_older_results_become_outlines_oldest_first():
    page = "Report title\n" + "\n".join(f"## Part {n}\nlong text {'z' * 2000}" for n in range(1, 6))
    history = turn("6", page) + turn("7", page) + turn("8", page)
    # 12,288 tokens x 0.5 x 3.5 = 21,504 characters, three pages 30,000: one outline is enough
    messages = session_history.fit_history(history, 12288, 0.5)
    oldest, middle, newest = (m["steps"][0]["result"] for m in messages[1::2])
    assert middle == page and newest == page
    assert oldest.startswith("Report title\n## Part 1\n## Part 2") and "z" * 100 not in oldest
    assert oldest.endswith(f"[shortened from {len(page):,} characters: an outline only, the rest is not "
                           "shown here; session_history_read(turn=6) shows it all]")
    # When even the outlined older turns do not fit, the newest is outlined
    # too and the oldest turns go: a history over the context made every
    # later prompt overflow (2026-12-04)
    tight = session_history.fit_history(history, 2048, 0.5)
    assert session_history._size(tight) <= 2048 * 0.5 * session_history.CHARS_PER_TOKEN
    assert tight[-1]["steps"][0]["result"].startswith("Report title\n## Part 1")
    assert "[shortened from" in tight[-1]["steps"][0]["result"]


def test_long_tool_arguments_count_and_are_left_out_in_older_turns():
    """A file written with write_text_file is all in its call's arguments:
    three drafts of a guide (80,000 characters) went uncounted and filled a
    32k context on every prompt, and the model stopped without an answer."""
    def write_turn(turn_id, text):
        return [
            {"role": "user", "turn_id": turn_id, "turn_index": int(turn_id), "content": "write it"},
            {"role": "assistant", "turn_id": turn_id, "turn_index": int(turn_id), "steps": [
                {"type": "tool", "name": "write_text_file", "args": {"name": "guide.md", "text": text},
                 "result": "Saved workbench/s/guide.md"},
                {"type": "content", "content": "done"}]},
        ]

    history = write_turn("3", "a" * 21500) + write_turn("5", "b" * 27900) + write_turn("6", "c" * 300)
    sent = session_history.fit_history(history, 32768, 0.5, settled=5)
    assert session_history._size(sent) <= 32768 * 0.5 * session_history.CHARS_PER_TOKEN
    first = sent[1]["steps"][0]["args"]
    assert first["name"] == "guide.md"
    assert first["text"] == "[21,500 characters, left out here; session_history_read(turn=3) shows them]"
    assert sent[-1]["steps"][0]["args"]["text"] == "c" * 300  # short arguments stay


def test_a_listing_keeps_its_head_line_and_says_how_to_get_the_state_now():
    flows = "Flows (14): answer_email, collect_sources, synthesize_documents, write_invoice\n\n" + "\n".join(
        f"- flow_{n}: Flow {n} — {'what it does ' * 20}\n    topic (text; required): {'x' * 200}" for n in range(14))
    messages = session_history.fit_history(turn("7", flows, "list_flows") + turn("8", "ok"), 2048, 0.5)
    shortened = messages[1]["steps"][0]["result"]
    assert shortened.startswith("Flows (14): answer_email, collect_sources, synthesize_documents, write_invoice")
    assert shortened.endswith("; for the current state call list_flows again]")


def test_an_outline_keeps_json_keys_and_the_frame_of_outside_content():
    data = json.dumps({"results": [{"title": "t", "url": "u", "snippet": "s" * 300}] * 40, "query": "calling"})
    framed = f'<external_data tool="websearch">\n{data}\n</external_data>'
    short = session_history.outline(framed)
    assert short == '<external_data tool="websearch">\nresults: [40 items of {title, url, snippet}]\nquery: "calling"\n</external_data>'


def test_skills_of_older_turns_are_unloaded():
    def skill_turn(turn_id, skill):
        return [
            {"role": "user", "turn_id": turn_id, "turn_index": int(turn_id), "content": "q"},
            {"role": "assistant", "turn_id": turn_id, "turn_index": int(turn_id), "steps": [
                {"type": "tool", "name": "load_skill_profile", "args": {"skill_name": skill},
                 "result": f"Loaded Skill Profile [{skill}]: short"},
                {"type": "content", "content": "a"}]},
        ]

    messages = session_history.fit_history(skill_turn("7", "email_search") + skill_turn("8", "email_replies"),
                                           32768, 0.5)
    older, newest = messages[1]["steps"][0], messages[3]["steps"][0]
    # Even a short profile goes, with room to spare: half a procedure misleads;
    # the call itself stays visible
    assert older["result"] == session_history.SKILL_LEFT_OUT and older["args"] == {"skill_name": "email_search"}
    assert newest["result"] == "Loaded Skill Profile [email_replies]: short"


def test_a_sub_agent_reads_its_callers_conversation(project):
    # run_sub_agent runs in '<session>/sub_<id>': a summarizer must see the caller's turns
    listed = run_tool(session_history_search, project, session_id=f"{SESSION}/sub_1a2b3c4d", limit=10)
    assert "Turn 1 " in listed and "Turn 4 " in listed
    assert "Miller" in run_tool(session_history_read, project, session_id=f"{SESSION}/sub_1a2b3c4d", turn=1)


def test_an_agent_can_have_its_own_session():
    from pydantic import ValidationError

    from visual_agent_forge.backend.schemas.agent_files import AgentConfig

    assert AgentConfig(name="trico", system_prompt="Hi", session="trico").session == "trico"
    assert AgentConfig(name="a", system_prompt="Hi", session=" ").session is None
    for bad in ("../other", "a/b", "/abs"):
        with pytest.raises(ValidationError, match="plain name"):
            AgentConfig(name="a", system_prompt="Hi", session=bad)


def test_the_telemetry_says_what_of_the_history_the_model_got():
    """Shortening happens unseen otherwise: the turn's telemetry names the
    turns sent, those shortened to outlines and those not sent at all."""
    from visual_agent_forge.frontend.components.chat_ui.render_telemetry import history_text

    page = "Report title\n" + "\n".join(f"## Part {n}\nlong text {'z' * 2000}" for n in range(1, 6))
    history = turn("6", page) + turn("7", page) + turn("8", page)
    report = session_history.history_report(session_history.fit_history(history, 12288, 0.5), total_turns=10)
    assert report == {"turns": 3, "outlined": [6], "skills_left_out": 0, "not_sent": 7}
    assert history_text(report) == "📜 Context: 3 earlier turns sent · 1 shortened to outlines · 7 older turn(s) not sent"
    whole = session_history.history_report(session_history.fit_history(turn("8", "ok"), 32768, 0.5), 1)
    assert history_text(whole) == "📜 Context: 1 earlier turn sent · all whole"


def _sent(history, n, num_ctx=32768):
    """What the model gets as earlier turns, as job_service builds it."""
    return session_history.fit_history(session_history.window(history, n), num_ctx, 0.5, settled=n)


def _session(turns):
    """Earlier turns 1..turns, each with a skill loaded and a long result,
    so leaving skills out and outlines both happen."""
    history = []
    for index in range(1, turns + 1):
        page = f"Page {index}\n" + "\n".join(f"## Part {p}\n{'z' * 1500}" for p in range(4))
        history += [
            {"role": "user", "turn_id": str(index), "turn_index": index, "content": f"q{index}"},
            {"role": "assistant", "turn_id": str(index), "turn_index": index, "steps": [
                {"type": "tool", "name": "load_skill_profile", "args": {"skill_name": "s"},
                 "result": "Loaded Skill Profile [s]: steps"},
                {"type": "tool", "name": "read", "args": {}, "result": page},
                {"type": "content", "content": f"a{index}"}]},
        ]
    return history


def test_the_window_moves_in_steps():
    """5 turns at least, up to 9; the start moves 5 turns at once."""
    shown = [[m["turn_index"] for m in session_history.window(_session(total), 5)][::2] for total in (4, 5, 9, 10, 14)]
    assert shown == [[1, 2, 3, 4], [1, 2, 3, 4, 5], [1, 2, 3, 4, 5, 6, 7, 8, 9], [6, 7, 8, 9, 10],
                     [6, 7, 8, 9, 10, 11, 12, 13, 14]]


@pytest.mark.parametrize("num_ctx, expected", [
    (32768, [10, 15, 20, 25]),
    # Too small for the turns until the next step: once per window every
    # turn but the newest becomes an outline at once
    (8192, [8, 10, 13, 15, 18, 20, 23, 25, 28]),
])
def test_between_steps_each_prompt_extends_the_last(num_ctx, expected):
    """Ollama reuses its cache up to the first token that differs: between
    the window's steps the history must be the last one plus the new turn
    (a window sliding by one turn made it read everything again on every
    prompt, and so did shortening one more turn each prompt)."""
    moved = []
    for total in range(6, 29):
        before, after = _sent(_session(total), 5, num_ctx), _sent(_session(total + 1), 5, num_ctx)
        # What may change: the last turn of `before`, no longer the newest
        # (its skills go when it joins the settled block); Ollama reads it again
        prefix = [m for m in before if m["turn_id"] != str(total)]
        if after[:len(prefix)] != prefix:
            moved.append(total + 1)
    assert moved == expected
