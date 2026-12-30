"""Knowledge, memory and skill tools against a real project database."""

import pytest
from sqlalchemy import text

from tool_helpers import run_tool, symlink, workbench  # noqa: F401
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.forge.tools.library.knowledge_fetch_context_window import (
    knowledge_fetch_context_window,
)
from visual_agent_forge.backend.forge.tools.library.knowledge_search import (
    knowledge_list_structure,
    knowledge_search,
)
from visual_agent_forge.backend.forge.tools.library.memory_tool import (
    memory_delete_fact,
    memory_list_keys,
    memory_retrieve_fact,
    memory_store_fact,
)
from visual_agent_forge.backend.forge.tools.library.skill_loader_tool import (
    load_skill_profile,
    load_skill_resource,
)
from visual_agent_forge.backend.models.knowledge import ChunkModel
from visual_agent_forge.backend.services.knowledge import embeddings, knowledge_service, vector_index
from visual_agent_forge.backend.services.knowledge.knowledge_service import normalize_sub_path
from visual_agent_forge.config import settings

DIM = 2560  # as qwen3-embedding:4b


def one_hot(index: int) -> list[float]:
    vector = [0.0] * DIM
    vector[index] = 1.0
    return vector


# --- knowledge ---------------------------------------------------------------------------

CHUNKS = [
    # (file, content) - embedding = one_hot(position)
    ("docs/a.md", "Payment terms are 30 days."),
    ("docs/a.md", "Late payment costs a fee."),
    ("docs/a.md", "Contact the accounting team."),
    ("docs_x/b.md", "Payment terms elsewhere."),
    ("other/c.md", "Unrelated text about payment."),
]


@pytest.fixture
def knowledge(workbench, monkeypatch):
    project = workbench.project
    db = get_session_by_path(project.db_path)
    vector_index.reset(db, settings.DEFAULT_EMBEDDINGS_MODEL, DIM)
    conn = db.connection()
    for position, (path, content) in enumerate(CHUNKS):
        index = sum(1 for p, _ in CHUNKS[:position] if p == path)
        chunk = ChunkModel(file_path=path, chunk_index=index, header_path="Intro", content=content)
        db.add(chunk)
        db.flush()
        conn.execute(text("INSERT INTO chunks_tri (rowid, content, file_path) VALUES (:i, :c, :f)"),
                     {"i": chunk.id, "c": content, "f": path})
        conn.execute(text("INSERT INTO vec_chunks (chunk_id, embedding, file_path) VALUES (:i, vec_int8(:e), :f)"),
                     {"i": chunk.id, "e": vector_index.encode(one_hot(position)), "f": path})
    db.commit()
    db.close()
    for folder in ("docs/2026", "docs_x", "other", ".hidden"):
        (project.knowledge_dir / folder).mkdir(parents=True, exist_ok=True)
    # the query is "closest" to the chunk at position 3 (docs_x/b.md)
    monkeypatch.setattr(embeddings, "embed_one", lambda q, model=None: one_hot(3))
    return project


def test_search_all_and_by_folder(knowledge):
    everything = run_tool(knowledge_search, knowledge, query="payment")
    assert not everything.is_error, everything
    assert "docs_x/b.md" in everything.split("\n\n")[0]  # nearest first

    # sub_path used to fail (LIKE on a vec0 metadata column); '_' is literal
    in_docs = run_tool(knowledge_search, knowledge, query="payment", sub_path="docs")
    assert not in_docs.is_error, in_docs
    assert "docs/a.md" in in_docs and "docs_x" not in in_docs and "other/" not in in_docs

    same = run_tool(knowledge_search, knowledge, query="payment", sub_path="knowledge/docs/")
    assert same == in_docs



def test_search_reranks_when_set_and_keeps_its_order_when_the_model_fails(knowledge, monkeypatch):
    """VAF_KNOWLEDGE_RERANK: the agents' search hands its candidates to the
    reranker; a model that fails must not cost the agent its search."""
    from visual_agent_forge.backend.services.knowledge import reranker

    handed = []

    def scored(query, candidates, limit, model=None):
        handed.append(len(candidates))
        ranked = [{**hit, "rerank_score": 9.0 if "Late" in hit["content"] else 1.0, "rank_before": n}
                  for n, hit in enumerate(candidates, 1)]
        return sorted(ranked, key=lambda hit: -hit["rerank_score"])[:limit]

    monkeypatch.setattr(reranker, "rerank", scored)
    monkeypatch.setattr(settings, "KNOWLEDGE_RERANK", "model")
    out = run_tool(knowledge_search, knowledge, query="payment", limit=2)
    assert "Late payment" in out.split("\n\n")[0] and "Rerank: 9/10" in out and out.count("Chunk ID:") == 2
    assert handed == [len(CHUNKS)]  # every candidate, not only the two asked for

    def broken(*args, **kwargs):
        raise ConnectionError("model not found")

    monkeypatch.setattr(reranker, "rerank", broken)
    out = run_tool(knowledge_search, knowledge, query="payment", limit=2)
    assert not out.is_error and "docs_x/b.md" in out.split("\n\n")[0] and "Rerank" not in out

    monkeypatch.setattr(settings, "KNOWLEDGE_RERANK", "off")
    monkeypatch.setattr(reranker, "rerank", scored)
    run_tool(knowledge_search, knowledge, query="payment")
    assert handed == [len(CHUNKS)]  # off: not called

def test_search_limits_and_empty_query(knowledge):
    one = run_tool(knowledge_search, knowledge, query="payment", limit=1)
    assert one.count("Chunk ID:") == 1
    assert run_tool(knowledge_search, knowledge, query="payment", limit=9999).count("Chunk ID:") == len(CHUNKS)
    assert run_tool(knowledge_search, knowledge, query="  ").is_error


@pytest.mark.parametrize(
    "raw, expected",
    [("docs", "docs/"), ("./docs/guides/", "docs/guides/"), ("knowledge/docs", "docs/"), ("knowledge", ""), ("/docs", "docs/")],
)
def test_normalize_sub_path(raw, expected):
    assert normalize_sub_path(raw) == expected


def test_fetch_chunk_and_window(knowledge):
    alone = run_tool(knowledge_fetch_context_window, knowledge, chunk_id=2, before=0, after=0)
    assert alone.count("--- Chunk ID") == 1 and "Late payment" in alone
    assert "No chunk with ID 999" in run_tool(knowledge_fetch_context_window, knowledge, chunk_id=999)

    window = run_tool(knowledge_fetch_context_window, knowledge, chunk_id=2, before=50, after=50)
    assert window.count("--- Chunk ID") == 3 and "[ANCHOR]" in window  # same document only
    # In a flow a window beyond 10 would lose text unseen: an error naming the tool for a chapter
    error = run_tool(knowledge_fetch_context_window, knowledge, chunk_id=2, before=0, after=40, json_output=True)
    assert "at most 10 (here 0 and 40)" in error and "knowledge_fetch_chunks" in error


def test_file_outline_and_its_paths(knowledge):
    import json

    from visual_agent_forge.backend.forge.tools.library.knowledge_file_outline import knowledge_file_outline

    outline = json.loads(run_tool(knowledge_file_outline, knowledge, file_path="knowledge/docs/a.md"))
    assert outline["total_chunks"] == 3 and outline["sections"] == [
        {"header": "Intro", "first_chunk": 1, "last_chunk": 3, "chunk_count": 3}
    ]
    # Only the index is read, never a file: other paths find nothing
    for path in ("../../outside/secret.txt", "/etc/passwd", "docs"):
        result = run_tool(knowledge_file_outline, knowledge, file_path=path)
        assert result.is_error and "No indexed chunks" in result
    assert run_tool(knowledge_file_outline, knowledge, file_path="  ").is_error


def test_reading_windows_group_small_and_split_long_sections():
    from visual_agent_forge.backend.services.knowledge.knowledge_service import outline_sections, reading_windows

    # Ids are numbered across files: gaps inside one file must not matter
    rows = [{"id": i, "header_path": h} for i, h in [
        (10, "**Intro**"), (11, "A"), (12, "A"), (20, "B"), (21, "C"),
        (30, "Long"), (31, "Long"), (35, "Long"), (36, "Long"), (37, "Long"), (40, "D"),
    ]]
    sections = outline_sections(rows)
    assert [s["header"] for s in sections] == ["Intro", "A", "B", "C", "Long", "D"]
    windows = reading_windows(sections, 3)
    assert [(w["title"], w["first_chunk"], w["last_chunk"], w["chunk_count"]) for w in windows] == [
        ("Intro & A", 10, 12, 3),
        ("B & C", 20, 21, 2),
        ("Long (part 1/2)", 30, 35, 3),
        ("Long (part 2/2)", 36, 37, 2),
        ("D", 40, 40, 1),
    ]
    many = reading_windows([{"header": h, "ids": [i]} for i, h in enumerate("PQRS")], 10)
    assert many[0]["title"] == "P … S (4 sections)" and many[0]["headers"] == ["P", "Q", "R", "S"]


def test_outline_windows_and_reading_a_range(knowledge):
    import json

    from visual_agent_forge.backend.forge.tools.library.knowledge_fetch_chunks import knowledge_fetch_chunks
    from visual_agent_forge.backend.forge.tools.library.knowledge_file_outline import knowledge_file_outline

    outline = json.loads(run_tool(knowledge_file_outline, knowledge, file_path="docs/a.md", max_chunks=2))
    assert [(w["first_chunk"], w["last_chunk"]) for w in outline["windows"]] == [(1, 2), (3, 3)]
    # Without max_chunks the windows are still there (a flow loops over them): portions of up to 50
    assert json.loads(run_tool(knowledge_file_outline, knowledge, file_path="docs/a.md"))["windows"] == [
        {"title": "Intro", "headers": ["Intro"], "first_chunk": 1, "last_chunk": 3, "chunk_count": 3}]

    text = run_tool(knowledge_fetch_chunks, knowledge, first_chunk=1, last_chunk=3)
    assert text.startswith("=== docs/a.md: chunks 1-3 (3) ===") and text.count("## Intro") == 1
    assert "Payment terms are 30 days." in text and "Contact the accounting team." in text
    assert "different files" in run_tool(knowledge_fetch_chunks, knowledge, first_chunk=1, last_chunk=4)
    assert "comes after" in run_tool(knowledge_fetch_chunks, knowledge, first_chunk=3, last_chunk=1)
    assert "No chunk with ID 99" in run_tool(knowledge_fetch_chunks, knowledge, first_chunk=1, last_chunk=99)


def test_list_structure(knowledge):
    result = run_tool(knowledge_list_structure, knowledge, max_depth=1)
    assert "- docs/" in result and "- docs_x/" in result and "docs/2026" not in result and ".hidden" not in result
    assert "- docs/2026/" in run_tool(knowledge_list_structure, knowledge, max_depth=2)


# --- full-text half of the hybrid search -------------------------------------------------------

from visual_agent_forge.backend.services.knowledge.knowledge_service import build_fts_query  # noqa: E402


@pytest.mark.parametrize(
    "query, expected",
    [
        ("What are the payment terms?", '"payment" OR "terms"'),
        ("Wie hoch ist die Gebühr für Mahnungen?", '"hoch" OR "gebühr" OR "mahnungen"'),
        ('fee "; DROP TABLE chunks; --', '"fee" OR "drop" OR "table" OR "chunks"'),
        ("invoice 2026 invoice", '"invoice" OR "2026"'),
        ("Wie viele Kilo Proben brachte Apollo 11 mit?", '"viele" OR "kilo" OR "proben" OR "brachte" OR "apollo"'),
        ("kg 11", None),
        ("the and of", None),
        ("   ", None),
    ],
)
def test_build_fts_query(query, expected):
    assert build_fts_query(query) == expected


def test_keywords_find_chunks_the_vector_search_misses(knowledge, monkeypatch):
    """A question used to be searched as one phrase, so full text never
    matched; now its words are searched, and RRF combines both sides."""
    # the vector side points at the unrelated chunk (other/c.md)
    monkeypatch.setattr(embeddings, "embed_one", lambda q, model=None: one_hot(4))
    result = run_tool(knowledge_search, knowledge, query="How much is the late fee?", limit=2)
    assert "Late payment costs a fee." in result, result


def test_keyword_matches_rank_above_chunks_without_them(knowledge):
    result = run_tool(knowledge_search, knowledge, query="What are the payment terms?", limit=5)
    order = [line for line in result.splitlines() if line.startswith("Snippet:")]
    position = lambda text: next(i for i, line in enumerate(order) if text in line)  # noqa: E731
    assert "Payment terms elsewhere." in order[0]  # keywords + nearest vector
    # all other chunks are equally far from the query vector: the keywords decide
    assert position("Payment terms are 30 days.") < position("Contact the accounting team.")


def test_a_rare_word_beats_chunks_that_only_share_common_words(workbench, monkeypatch):
    """Fusion counts ranks, not scores: a novel's chunks that only contain
    "wurden" and "Erde" (BM25 ~0) used to get full-text ranks too and, with
    a vector rank on top, push out the one chunk with the rare word asked
    for. Full-text hits far below the best one no longer count."""
    novel = [f"Momo sah zur Erde, und es wurden viele Geschichten erzählt, Kapitel {i}." for i in range(12)]
    answer = "Außerdem wurden Bodenproben entnommen und 21,6 kg Gestein gesammelt."
    db = get_session_by_path(workbench.project.db_path)
    vector_index.reset(db, settings.DEFAULT_EMBEDDINGS_MODEL, DIM)
    conn = db.connection()
    for position, (path, content) in enumerate([("momo.md", t) for t in novel] + [("apollo.pdf", answer)]):
        chunk = ChunkModel(file_path=path, chunk_index=position, header_path="", content=content)
        db.add(chunk)
        db.flush()
        conn.execute(text("INSERT INTO chunks_tri (rowid, content, file_path) VALUES (:i, :c, :f)"),
                     {"i": chunk.id, "c": content, "f": path})
        conn.execute(text("INSERT INTO vec_chunks (chunk_id, embedding, file_path) VALUES (:i, vec_int8(:e), :f)"),
                     {"i": chunk.id, "e": vector_index.encode(one_hot(position)), "f": path})
    db.commit()
    monkeypatch.setattr(embeddings, "embed_one", lambda q, model=None: one_hot(0))  # nearest: the novel
    try:
        hits = knowledge_service.search_hybrid(
            db, "Wie viel kg Mondgestein und Bodenproben wurden zur Erde gebracht?", limit=3)
    finally:
        db.close()
    assert answer in [hit["content"] for hit in hits[:2]], hits
    assert all(hit["rank_fts"] is None for hit in hits if hit["file_path"] == "momo.md")


def test_a_word_finds_the_compounds_ending_in_it(workbench, monkeypatch):
    """Word tokens only match word beginnings: "Proben" never found
    "Bodenproben". The full-text table holds substrings (trigrams)."""
    texts = [f"Momo sah zur Erde, Kapitel {i}." for i in range(8)] + [
        "Außerdem wurden Bodenproben entnommen und 21,6 kg Gestein gesammelt."]
    db = get_session_by_path(workbench.project.db_path)
    vector_index.reset(db, settings.DEFAULT_EMBEDDINGS_MODEL, DIM)
    conn = db.connection()
    for position, content in enumerate(texts):
        path = "apollo.pdf" if "Boden" in content else "momo.md"
        chunk = ChunkModel(file_path=path, chunk_index=position, header_path="", content=content)
        db.add(chunk)
        db.flush()
        conn.execute(text("INSERT INTO chunks_tri (rowid, content, file_path) VALUES (:i, :c, :f)"),
                     {"i": chunk.id, "c": content, "f": path})
        conn.execute(text("INSERT INTO vec_chunks (chunk_id, embedding, file_path) VALUES (:i, vec_int8(:e), :f)"),
                     {"i": chunk.id, "e": vector_index.encode(one_hot(position)), "f": path})
    db.commit()
    monkeypatch.setattr(embeddings, "embed_one", lambda q, model=None: one_hot(0))  # nearest: the novel
    try:
        hits = knowledge_service.search_hybrid(db, "Wie viele Kilo Proben brachte Apollo 11 mit?", limit=3)
        in_folder = knowledge_service.search_hybrid(db, "Proben", sub_path="momo.md/", limit=3)
    finally:
        db.close()
    assert hits[0]["content"] == texts[-1] and hits[0]["rank_fts"] == 1, hits
    assert all(hit["rank_fts"] is None for hit in in_folder)  # the folder filter applies to it too


def test_search_queries_get_the_models_instruction():
    assert embeddings.query_text("Apollo?", "qwen3-embedding:4b").startswith("Instruct: ")
    assert embeddings.query_text("Apollo?", "qwen3-embedding:4b").endswith("\nQuery: Apollo?")
    assert embeddings.query_text("Apollo?", "mxbai-embed-large").endswith("passages: Apollo?")
    assert embeddings.query_text("Apollo?", "bge-m3") == "Apollo?"


def test_query_without_significant_words_uses_the_vector_side_only(knowledge):
    result = run_tool(knowledge_search, knowledge, query="what is it?", limit=1)
    assert not result.is_error and "docs_x/b.md" in result


# --- memory ----------------------------------------------------------------------------------


def memory(tool, project, agent="writer", session="s1", **args):
    from visual_agent_forge.backend.forge.tools import ToolExecutor, get_tool_name

    context = {"_project": project, "_session_id": session, "_agent_id": agent}
    return ToolExecutor([tool], context=context).execute(get_tool_name(tool), args)


def test_shared_and_private_facts(workbench):
    p = workbench.project
    memory(memory_store_fact, p, key="customer", value="ACME", is_private=False)
    memory(memory_store_fact, p, key="draft_style", value="formal")  # private by default
    memory(memory_store_fact, p, agent="reviewer", key="customer", value="ACME (reviewer note)", is_private=True)

    assert memory(memory_retrieve_fact, p, key="draft_style") == "formal"
    assert "Nothing stored" in memory(memory_retrieve_fact, p, agent="reviewer", key="draft_style")
    assert memory(memory_retrieve_fact, p, agent="reviewer", key="customer") == "ACME (reviewer note)"
    assert memory(memory_retrieve_fact, p, key="customer") == "ACME"

    # The values come along, so a rule is in front of the model from the first turn
    assert memory(memory_list_keys, p) == "Stored facts (2):\n- customer: ACME\n- draft_style (private): formal"
    assert memory(memory_list_keys, p, agent="reviewer") == (
        "Stored facts (1):\n- customer (private): ACME (reviewer note)")
    memory(memory_store_fact, p, key="notes", value="x" * 300)
    assert "- notes (private): (300 characters, read it with memory_retrieve_fact)" in memory(memory_list_keys, p)


def test_shared_facts_are_kept_private_ones_go_with_the_conversation(workbench):
    p = workbench.project
    assert memory(memory_store_fact, p, key="user_name", value="Stefan", is_private=False) == (
        "Stored 'user_name' (shared, kept for the project).")
    assert memory(memory_store_fact, p, key="glossary", value="Elizabeth: ch. 1") == (
        "Stored 'glossary' (private, for this conversation).")
    # The shared fact in another session, for another agent; the private one only here
    assert memory(memory_retrieve_fact, p, session="s9", agent="reviewer", key="user_name") == "Stefan"
    assert "Nothing stored" in memory(memory_retrieve_fact, p, session="s9", key="glossary")
    # A sub-agent and the passes of a loop share the conversation's (a merge list grows pass by pass)
    assert memory(memory_retrieve_fact, p, session="s1/sub_0123abcd", key="glossary") == "Elizabeth: ch. 1"
    memory(memory_store_fact, p, session="s1/summarize_3", key="glossary", value="Elizabeth: ch. 1; Clerval: ch. 4")
    assert memory(memory_retrieve_fact, p, session="s1/summarize_4/sub_0123abcd", key="glossary") == (
        "Elizabeth: ch. 1; Clerval: ch. 4")
    assert "Nothing stored" in memory(memory_retrieve_fact, p, agent="reviewer", key="glossary")
    # Deleting the conversation deletes its private facts, the shared ones stay
    from visual_agent_forge.backend.core.database import get_session_by_path
    from visual_agent_forge.backend.services.db_services import clear_session_history
    db = get_session_by_path(p.db_path)
    try:
        clear_session_history(db, "s1")
    finally:
        db.close()
    assert "Nothing stored" in memory(memory_retrieve_fact, p, key="glossary")
    assert memory(memory_retrieve_fact, p, key="user_name") == "Stefan"


def test_sharing_a_key_replaces_the_agents_private_value(workbench):
    from visual_agent_forge.backend.core.database import get_session_by_path
    from visual_agent_forge.backend.services import memory_service

    p = workbench.project
    db = get_session_by_path(p.db_path)
    try:  # a rule stored private for the project, as from 2026-09-24 to 2026-12-28
        memory_service.store_fact(db, memory_service.PROJECT, "rule_style", "long answers", agent_id="writer")
    finally:
        db.close()
    assert memory(memory_retrieve_fact, p, session="s9", key="rule_style") == "long answers"
    memory(memory_store_fact, p, key="rule_style", value="answer briefly")  # private, this conversation
    memory(memory_store_fact, p, key="rule_style", value="answer briefly", is_private=False)
    for session in ("s1", "s9"):
        assert memory(memory_retrieve_fact, p, session=session, key="rule_style") == "answer briefly"
    assert memory(memory_list_keys, p, session="s9") == "Stored facts (1):\n- rule_style: answer briefly"


def test_several_facts_in_one_call(workbench):
    p = workbench.project
    memory(memory_store_fact, p, key="user_name", value="Stefan", is_private=False)
    memory(memory_store_fact, p, key="user_city", value="Hamburg", is_private=False)
    memory(memory_store_fact, p, key="answer_style", value="short", is_private=True)
    both = memory(memory_retrieve_fact, p, key=["user_name", "answer_style", "pet"])
    assert both == (
        "[user_name]\nStefan\n\n[answer_style]\nshort\n\n"
        "Nothing stored under: pet (memory_list_keys shows the stored keys)."
    )
    # Models also write a comma-separated string, or the list as JSON text
    assert memory(memory_retrieve_fact, p, key="user_name, user_city").startswith("[user_name]\nStefan\n\n[user_city]")
    assert "[user_city]\nHamburg" in memory(memory_retrieve_fact, p, key='["user_city", "user_name"]')
    assert memory(memory_retrieve_fact, p, key=["user_name"]) == "Stefan"  # one key: just the value
    assert "At most 20 keys" in memory(memory_retrieve_fact, p, key=[f"k{i}" for i in range(21)])


def test_forget_a_fact(workbench):
    p = workbench.project
    memory(memory_store_fact, p, key="user_address", value="Main St 1", is_private=False)
    assert memory(memory_delete_fact, p, session="s9", key="user_address") == "Forgot 'user_address'."
    assert "Nothing stored" in memory(memory_retrieve_fact, p, key="user_address")
    assert "Nothing stored" in memory(memory_delete_fact, p, key="user_address")


def test_memory_input_checks(workbench):
    assert memory(memory_store_fact, workbench.project, key=" ", value="x").is_error
    assert memory(memory_store_fact, workbench.project, key="k", value="x" * 20_001).is_error


# --- skills --------------------------------------------------------------------------------------


@pytest.fixture
def skills(workbench):
    base = workbench.project.skills_dir
    for folder, name in (("mail_triage", "Mail Triage"), ("tabular_file_operations", None), ("tabular_reports", None)):
        (base / folder).mkdir(parents=True)
        header = f"name: {name}\n" if name else ""
        (base / folder / "SKILL.md").write_text(f"---\n{header}description: {folder}\n---\nInstructions for {folder}.\n")
    (base / "mail_triage" / "templates").mkdir()
    (base / "mail_triage" / "templates" / "reply.md").write_text("Dear {{ name }}")
    (base / "mail_triage" / "logo.png").write_bytes(b"\x89PNG\x00\x00binary")
    symlink(base / "mail_triage" / "link.md", workbench.outside / "secret.txt")
    (base / "broken").mkdir()
    (base / "broken" / "SKILL.md").write_text("no frontmatter")
    return workbench


def skill_tool(tool, project, allowed, **args):
    from visual_agent_forge.backend.forge.tools import ToolExecutor, get_tool_name

    context = {"_project": project}
    if allowed is not None:
        context["_allowed_skills"] = allowed
    return ToolExecutor([tool], context=context).execute(get_tool_name(tool), args)


def test_only_assigned_skills_can_be_loaded(skills):
    p = skills.project
    ok = skill_tool(load_skill_profile, p, ["mail_triage"], skill_name="Mail Triage")
    # images are not offered: they could not be loaded as text anyway (see below)
    assert "Instructions for mail_triage" in ok and "templates/reply.md" in ok and "logo.png" not in ok

    denied = skill_tool(load_skill_profile, p, ["mail_triage"], skill_name="tabular_reports")
    assert denied.is_error and "Available: Mail Triage" in denied

    assert "Instructions for tabular_reports" in skill_tool(load_skill_profile, p, ["*"], skill_name="tabular_reports")
    assert skill_tool(load_skill_profile, p, [], skill_name="mail_triage").is_error


def test_skill_lookup_is_exact_or_unambiguous(skills):
    p = skills.project
    assert "mail_triage" in skill_tool(load_skill_profile, p, None, skill_name="mail")
    assert skill_tool(load_skill_profile, p, None, skill_name="tabular").is_error  # two candidates
    assert skill_tool(load_skill_profile, p, None, skill_name="").is_error
    assert skill_tool(load_skill_profile, p, None, skill_name="m").is_error


@pytest.mark.parametrize("path", ["../tabular_reports/SKILL.md", "/etc/passwd", "link.md", "templates"])
def test_resources_stay_inside_the_skill(skills, path):
    result = skill_tool(load_skill_resource, skills.project, None, skill_name="mail_triage", resource_path=path)
    assert result.is_error and "TOP SECRET" not in result and "Instructions" not in result


def test_resource_reading(skills):
    p = skills.project
    assert "Dear {{ name }}" in skill_tool(load_skill_resource, p, None, skill_name="mail_triage", resource_path="templates/reply.md")
    assert "binary file" in skill_tool(load_skill_resource, p, None, skill_name="mail_triage", resource_path="logo.png")
    missing = skill_tool(load_skill_resource, p, None, skill_name="mail_triage", resource_path="nope.md")
    assert "templates/reply.md" in missing  # lists what exists


def test_knowledge_search_gives_flows_the_hits(monkeypatch):
    """In a flow: the hits as data, with the whole chunk text."""
    from visual_agent_forge.backend.forge.tools import ToolExecutor
    from visual_agent_forge.backend.forge.tools.library import knowledge_search as module

    rows = [{"chunk_id": 7, "file_path": "a.md", "header_path": "Intro", "rrf_score": 0.0321, "distance": 0.2,
             "content": "Full text of the chunk."}]
    rows.append({**rows[0], "chunk_id": 8, "file_path": "b.pdf"})
    monkeypatch.setattr(module, "with_knowledge", lambda project, work: (
        rows, {"a.md": "en"}, {"en": 1}, {"b.pdf": "https://arxiv.org/pdf/1201.4089v3"}))
    executor = ToolExecutor([module.knowledge_search], context={"_project": None, "_json_output": True})
    data = executor.execute("knowledge_search", {"query": "intro"}).data
    # source is always there: the URL a file was taken from, null for one that came from none
    assert data == {"hits": [
        {"chunk_id": 7, "file": "a.md", "source": None, "language": "en", "section": "Intro", "score": 0.0321,
         "text": "Full text of the chunk."},
        {"chunk_id": 8, "file": "b.pdf", "source": "https://arxiv.org/pdf/1201.4089v3", "language": None,
         "section": "Intro", "score": 0.0321, "text": "Full text of the chunk."}]}


def test_languages_of_the_knowledge_base_and_several_phrasings(knowledge):
    """Every hit names its document's language; with documents in several
    languages the result says so, and 'alternatives' searches the question
    in each (keywords only match their own language)."""
    from visual_agent_forge.backend.forge.tools.library.knowledge_search import knowledge_list_structure
    from visual_agent_forge.backend.models.knowledge import KnowledgeFile

    one = run_tool(knowledge_search, knowledge, query="accounting")
    assert "Languages of the knowledge base" not in one  # unknown languages: nothing to say
    db = get_session_by_path(knowledge.db_path)
    db.add_all([KnowledgeFile(file_path="docs/a.md", language="en"), KnowledgeFile(file_path="docs_x/b.md", language="de"),
                KnowledgeFile(file_path="other/c.md", language="en")])
    db.commit()
    db.close()

    single = run_tool(knowledge_search, knowledge, query="accounting", limit=2)
    assert single.startswith("Languages of the knowledge base: English (2 files), German (1 file). Keywords only match")
    assert "Language: en | " in single
    both = run_tool(knowledge_search, knowledge, query="accounting", alternatives=["elsewhere"], limit=2)
    assert "Keywords only match" not in both
    # Each phrasing's keyword hit is among the fused results
    assert "Contact the accounting team." in both and "Payment terms elsewhere." in both
    assert "Languages of the documents: English (2 files), German (1 file)." in run_tool(knowledge_list_structure, knowledge)


def test_chat_sources_follow_what_the_tools_return(knowledge):
    """The source chips of a chat answer parse these tools' text: read
    chunks count, search hits only if nothing was read."""
    from visual_agent_forge.backend.forge.tools.library.knowledge_fetch_chunks import knowledge_fetch_chunks
    from visual_agent_forge.schemas.knowledge_sources import Source, find_sources

    def step(name, result):
        return {"type": "tool", "name": name, "args": {}, "result": str(result), "is_error": result.is_error}

    search = step("knowledge_search", run_tool(knowledge_search, knowledge, query="payment terms"))
    hits = find_sources([search])
    files_of = {1: "docs/a.md", 2: "docs/a.md", 3: "docs/a.md", 4: "docs_x/b.md", 5: "other/c.md"}
    assert hits and all(files_of[s.chunk_id] == s.path and s.sections == ["Intro"] for s in hits)

    window = step("knowledge_fetch_context_window",
                  run_tool(knowledge_fetch_context_window, knowledge, chunk_id=2, before=1, after=1))
    assert find_sources([search, window]) == [Source("docs/a.md", 2, ["Intro"])]  # the anchor, not the hits
    chunks = step("knowledge_fetch_chunks", run_tool(knowledge_fetch_chunks, knowledge, first_chunk=1, last_chunk=3))
    assert find_sources([chunks]) == [Source("docs/a.md", 1, ["Intro"])]
    failed = step("knowledge_fetch_chunks", run_tool(knowledge_fetch_chunks, knowledge, first_chunk=1, last_chunk=99))
    assert find_sources([failed]) == []
