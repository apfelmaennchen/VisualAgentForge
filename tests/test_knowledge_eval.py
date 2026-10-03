"""`vaf knowledge eval`: questions with known answers measure the knowledge
search; runs are saved and compared. No Ollama: embeddings and the
reranking model are replaced."""

import json

import pytest

from visual_agent_forge import cli
from visual_agent_forge.backend.schemas.knowledge_eval import EvalQuestion
from visual_agent_forge.backend.services.knowledge import embeddings, knowledge_eval, reranker
from visual_agent_forge.config import settings

DIM = 64

DOCS = {
    "apollo.md": "# Apollo 11\n\nDie Landefähre setzte sanft auf.\n\n"
                 "Außerdem wurden Bodenproben entnommen und 21,6 kg\nGestein gesammelt.\n\n"
                 "Der Rückflug dauerte drei Tage.\n",
    "momo.md": "# Momo\n\nMomo saß auf dem Boden und hörte zu.\n\nDie grauen Herren wurden immer mehr.\n",
}

QUESTIONS = """questions:
  - question: Wie viele Kilo Proben brachte Apollo 11 mit?
    expect: 21,6 KG gestein        # case and the line break do not matter
    file: apollo.md
  - question: Was taten die grauen Herren?
    expect: grauen Herren wurden
  - question: Wo steht das?
    expect: steht nirgends
"""


def vector(text: str) -> list[float]:
    """Words share dimensions: texts with the same words are near."""
    values = [0.0] * DIM
    for word in text.lower().split():
        values[hash(word.strip(".,?")) % DIM] += 1.0
    return values if any(values) else [1.0] + [0.0] * (DIM - 1)


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DIR", tmp_path)
    folder = tmp_path / "projects" / "demo"
    (folder / "knowledge").mkdir(parents=True)
    for name, text in DOCS.items():
        (folder / "knowledge" / name).write_text(text, encoding="utf-8")
    (tmp_path / "projects.json").write_text(json.dumps({"projects": {"p1": {
        "id": "p1", "name": "Demo", "slug": "demo", "path": str(folder), "api_key_hash": "x",
    }}}), encoding="utf-8")
    monkeypatch.setattr(embeddings, "embed", lambda texts, model=None, stats=None: [vector(t) for t in texts])
    assert cli.main(["knowledge", "reindex"]) == cli.EXIT_OK
    return folder


def test_the_question_file(project, capsys):
    project_context = cli.resolve_project(None)
    with pytest.raises(knowledge_eval.EvalFileError, match="--init"):
        knowledge_eval.load_questions(project_context)
    assert cli.main(["knowledge", "eval"]) == cli.EXIT_FAILED

    assert cli.main(["knowledge", "eval", "--init"]) == cli.EXIT_OK
    assert [q.expect for q in knowledge_eval.load_questions(project_context)] == [
        "21,6 kg Gestein", ["Armstrong", "Aldrin", "Collins"]]
    assert cli.main(["knowledge", "eval", "--init"]) == cli.EXIT_FAILED  # an existing file stays
    assert "exists already" in capsys.readouterr().err

    path = project / settings.KNOWLEDGE_EVAL_FILE
    for text, message in [
        ("questions: [\n", "not valid YAML"),
        ("questions:\n  - question: Q\n    expected: x\n", "expect: Field required"),
        ("questions:\n  - question: '  '\n    expect: x\n", "must not be empty"),
        ("questions: []\n", "has no questions"),
    ]:
        path.write_text(text, encoding="utf-8")
        with pytest.raises(knowledge_eval.EvalFileError, match=message):
            knowledge_eval.load_questions(project_context)


def test_what_counts_as_the_right_chunk():
    question = EvalQuestion(question="q", expect="21,6 kg  Gestein", file="apollo.pdf")
    assert knowledge_eval.is_answer({"file_path": "missions/apollo.pdf", "content": "… 21,6 KG\nGes\u00adtein …"},
                                    question)  # a soft hyphen (PDF) counts as nothing
    assert knowledge_eval.is_answer({"file_path": "missions/apollo.pdf", "content": "und 21,6 KG\nGestein."},
                                    question)
    assert not knowledge_eval.is_answer({"file_path": "other.pdf", "content": "21,6 kg Gestein"}, question)
    assert knowledge_eval.same_file("a/b/c.pdf", "b/c.pdf") and knowledge_eval.same_file("a/c.pdf", "c.pdf")
    assert not knowledge_eval.same_file("a/xc.pdf", "c.pdf") and knowledge_eval.same_file("x.pdf", None)


def test_a_run_measures_each_side_saves_and_compares(project, capsys):
    (project / settings.KNOWLEDGE_EVAL_FILE).write_text(QUESTIONS, encoding="utf-8")
    assert cli.main(["knowledge", "eval"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "3 questions" in out and "chunk setting 260/320" in out
    assert '✘ "steht nirgends" is in no chunk' in out
    assert "1 question(s) not counted" in out and "Compared with" not in out

    assert cli.main(["knowledge", "eval", "--json", "--no-save"]) == cli.EXIT_OK
    run = json.loads(capsys.readouterr().out)
    apollo, herren, nowhere = run["results"]
    assert apollo["in_index"] and apollo["search"] is not None and apollo["keywords"] is not None
    assert apollo["found_in"].startswith("apollo.md")
    assert herren["search"] is not None and not nowhere["in_index"]
    assert run["summaries"]["search"]["questions"] == 2  # the one in no chunk does not count
    assert set(run["summaries"]) == {"search", "meaning", "keywords"}

    assert cli.main(["knowledge", "eval"]) == cli.EXIT_OK
    assert "Compared with the run of" in capsys.readouterr().out
    assert len(list(knowledge_eval.runs_dir(cli.resolve_project(None)).glob("*.json"))) == 2  # --no-save kept none


def test_rerank_is_measured_on_request(project, capsys, monkeypatch):
    (project / settings.KNOWLEDGE_EVAL_FILE).write_text(QUESTIONS, encoding="utf-8")

    def chat(**kwargs):
        # The model puts the passage with "21,6" first
        prompt = kwargs["messages"][1]["content"]
        passages = prompt.split("\n\n[")[1:]
        scores = [{"id": i, "score": 10 if "21,6" in p else 1} for i, p in enumerate(passages, start=1)]
        return {"message": {"content": json.dumps({"scores": scores})}}

    monkeypatch.setattr(reranker.ollama, "chat", chat)
    assert cli.main(["knowledge", "eval", "--rerank", "--json", "--no-save"]) == cli.EXIT_OK
    run = json.loads(capsys.readouterr().out)
    assert run["results"][0]["rerank"] == 1 and run["setup"]["rerank_model"] == settings.rerank_model
    assert run["summaries"]["rerank"]["top1"] >= 1


def test_both_rerankers_on_the_same_questions(project, capsys, monkeypatch):
    """--rerank and --rerank-decision: two columns, the same candidates."""
    import ollama

    (project / settings.KNOWLEDGE_EVAL_FILE).write_text(QUESTIONS, encoding="utf-8")

    def chat(**kwargs):
        passages = kwargs["messages"][1]["content"].split("\n\n[")[1:]
        scores = [{"id": i, "score": 5} for i in range(1, len(passages) + 1)]
        return {"message": {"content": json.dumps({"scores": scores})}}

    def systemone(model, state, questions, keep_alive=None):
        return ollama.SystemOneResponse(model=model, answers={
            key: {"type": "noul", "noul": 0.9 if "21,6" in q["instructions"] else 0.1}
            for key, q in questions.items()}, usage={"input_tokens": 1, "output_tokens": 0})

    monkeypatch.setattr(reranker.ollama, "chat", chat)
    monkeypatch.setattr(reranker.ollama, "systemone", systemone)
    capsys.readouterr()
    assert cli.main(["knowledge", "eval", "--rerank", "--rerank-decision", "--no-save"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "rerank_decision" in out and f"rerank_decision {settings.DECISION_MODEL}" in out
    assert cli.main(["knowledge", "eval", "--rerank-decision", "--json", "--no-save"]) == cli.EXIT_OK
    run = json.loads(capsys.readouterr().out)
    assert run["results"][0]["rerank_decision"] == 1 and "rerank" not in run["summaries"]
    assert run["setup"]["rerank_decision_model"] == settings.DECISION_MODEL


def test_a_failing_question_does_not_stop_the_others(project, capsys, monkeypatch):
    (project / settings.KNOWLEDGE_EVAL_FILE).write_text(QUESTIONS, encoding="utf-8")
    real = embeddings.embed

    def flaky(texts, model=None, stats=None):
        if any("Herren" in t for t in texts):
            raise RuntimeError("model not found")
        return real(texts, model, stats)

    monkeypatch.setattr(embeddings, "embed", flaky)
    assert cli.main(["knowledge", "eval", "--no-save"]) == cli.EXIT_FAILED
    out = capsys.readouterr().out
    assert "error: model not found" in out and "Wie viele Kilo" in out


def test_an_answer_of_several_pieces_counts_where_the_last_one_is():
    """Answers an LLM puts together (three names in different sentences):
    the place is how far one reads to have every piece."""
    question = EvalQuestion(question="Crew?", expect=["Armstrong", "Aldrin", "Collins"])
    rows = [
        {"file_path": "a.pdf", "content": "Neil Armstrong", "rank_vec": 3, "rank_fts": None},
        {"file_path": "a.pdf", "content": "Momo", "rank_vec": 1, "rank_fts": 1},
        {"file_path": "a.pdf", "content": "Buzz Aldrin und Michael Collins", "rank_vec": 7, "rank_fts": 2},
    ]
    found, first = knowledge_eval.place(rows, question)
    assert found == 3 and first["content"] == "Neil Armstrong"
    assert knowledge_eval.side_place(rows, question, "rank_vec") == 7
    assert knowledge_eval.side_place(rows, question, "rank_fts") is None  # Armstrong not on the keyword side
    assert knowledge_eval.place(rows[1:], question) == (None, None)
    assert not knowledge_eval.is_answer(rows[2], question) and knowledge_eval.is_answer(
        {"file_path": "a.pdf", "content": "Armstrong, Aldrin, Collins"}, question)

    assert EvalQuestion(question="q", expect=1969).expect == "1969"
    assert EvalQuestion(question="q", expect=[21.6, "kg"]).expect == ["21.6", "kg"]
    with pytest.raises(ValueError):
        EvalQuestion(question="q", expect=["Armstrong", " "])



def test_an_answer_is_found_through_markdown_links_and_lost_spaces():
    """Web pages saved as Markdown keep their links; the answer is written
    as the page reads."""
    row = {"file_path": "voyager.md", "content":
           'mussten 5 kg [Hydrazin](https://de.wikipedia.org/wiki/Hydrazin "Hydrazin") für Kurs-\n'
           'korrekturen, _Voyager 1_ is a 722-kilogram, a [catadioptric](https://x/C "C")[cassegrain](https://x/D) '
           'telescope, 21,6kg Proben'}
    for expect in ["5 kg Hydrazin", "Voyager 1 is a 722-kilogram", "catadioptric cassegrain telescope",
                   "21,6 kg"]:
        assert knowledge_eval.is_answer(row, EvalQuestion(question="q", expect=expect)), expect
    assert not knowledge_eval.is_answer(row, EvalQuestion(question="q", expect="328 m langes Magnetband"))

def test_a_missing_piece_shows_the_documents_own_wording(project, capsys):
    (project / "knowledge" / "eva.md").write_text("# EVA\n\nDer Ausstieg endete nach 2 Stunden und 31 Minuten.\n",
                                                   encoding="utf-8")
    assert cli.main(["knowledge", "reindex"]) == cli.EXIT_OK
    (project / settings.KNOWLEDGE_EVAL_FILE).write_text(
        "questions:\n  - question: Wie lange dauerte der Ausstieg?\n    expect: [2 Stunden 31 Minuten, Ausstieg]\n",
        encoding="utf-8")
    capsys.readouterr()
    assert cli.main(["knowledge", "eval", "--no-save"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert '✘ "2 Stunden 31 Minuten" is in no chunk; closest, in eva.md: "' in out
    assert "2 stunden und 31 minuten" in out and '"Ausstieg" is in no chunk' not in out




def test_the_closest_passage_matches_words_at_their_start_and_uses_the_question(project, capsys):
    """"eca" is not in "became", "water" not in "rainwater"; when the
    answer's words are not in the document, the question's lead to the
    right passage."""
    from visual_agent_forge.backend.forge.tools.library.knowledge_search import with_knowledge

    (project / "knowledge" / "jwst.md").write_text(
        "# James Webb\n\nDas Teleskop startete mit einer Ariane-5-Rakete in Kourou.\n", encoding="utf-8")
    (project / "knowledge" / "noise.md").write_text(
        "# Town\n\nThe houses became shabbier; a rainwater tank stood 5 m away.\n", encoding="utf-8")
    assert cli.main(["knowledge", "reindex"]) == cli.EXIT_OK
    capsys.readouterr()
    context = cli.resolve_project(None)
    near = with_knowledge(context, lambda db: knowledge_eval.closest(
        db, "Ariane 5 ECA", None, "Mit welcher Trägerrakete wurde das Teleskop ins Weltall befördert?"))
    assert near["file"] == "jwst.md" and "ariane-5-rakete" in near["text"]
    assert with_knowledge(context, lambda db: knowledge_eval.closest(db, "water vapor", None)) is None


def test_the_keyword_side_can_count_less_in_the_fusion(project, capsys, monkeypatch):
    """VAF_KNOWLEDGE_KEYWORD_WEIGHT weights the full-text side; the eval
    measures other weights on the same search (--keyword-weights)."""
    from visual_agent_forge.backend.forge.tools.library.knowledge_search import with_knowledge
    from visual_agent_forge.backend.services.knowledge import knowledge_service

    only_meaning = {"rank_vec": 1, "rank_fts": None, "content": "a"}
    both = {"rank_vec": 5, "rank_fts": 1, "content": "b"}
    assert [r["content"] for r in knowledge_eval.reweighted([only_meaning, both], 1.0, 60)] == ["b", "a"]
    assert [r["content"] for r in knowledge_eval.reweighted([only_meaning, both], 0.05, 60)] == ["a", "b"]

    context = cli.resolve_project(None)
    rows = with_knowledge(context, lambda db: knowledge_service.search_hybrid(db, "Bodenproben Gestein", limit=5,
                                                                              keyword_weight=0.0))
    assert rows and all(abs(r["rrf_score"] - (1 / (5 + r["rank_vec"]) if r["rank_vec"] else 0.0)) < 1e-9
                        for r in rows)

    (project / settings.KNOWLEDGE_EVAL_FILE).write_text(QUESTIONS, encoding="utf-8")
    monkeypatch.setattr(settings, "KNOWLEDGE_KEYWORD_WEIGHT", 0.75)
    assert cli.main(["knowledge", "eval", "--no-save", "--keyword-weights", "0.5,0"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "kw 0.5" in out and "kw 0  " in out and "search uses kw 0.75, k 5" in out
    assert cli.main(["knowledge", "eval", "--no-save", "--json", "--keyword-weights", "0.5"]) == cli.EXIT_OK
    data = json.loads(capsys.readouterr().out)
    assert data["setup"]["keyword_weight"] == 0.75 and "kw 0.5" in data["summaries"]
    assert all("kw 0.5" in r["weighted"] for r in data["results"] if not r["error"])
    with pytest.raises(SystemExit):
        cli.main(["knowledge", "eval", "--keyword-weights", "half"])


def test_the_rank_fusion_k_can_be_smaller(project, capsys, monkeypatch):
    """A smaller k lets a side's first place count more than a chunk both
    sides find lower (VAF_KNOWLEDGE_RRF_K; the eval measures --rrf-k)."""
    from visual_agent_forge.backend.forge.tools.library.knowledge_search import with_knowledge
    from visual_agent_forge.backend.services.knowledge import knowledge_service

    first_of_meaning = {"rank_vec": 1, "rank_fts": None, "content": "a"}
    both_lower = {"rank_vec": 3, "rank_fts": 2, "content": "b"}
    assert [r["content"] for r in knowledge_eval.reweighted([first_of_meaning, both_lower], 0.25, 60)] == ["b", "a"]
    assert [r["content"] for r in knowledge_eval.reweighted([first_of_meaning, both_lower], 0.25, 2)] == ["a", "b"]

    rows = with_knowledge(cli.resolve_project(None), lambda db: knowledge_service.search_hybrid(
        db, "Bodenproben Gestein", limit=5, keyword_weight=0.0, rrf_k=10))
    assert rows and all(abs(r["rrf_score"] - (1 / (10 + r["rank_vec"]) if r["rank_vec"] else 0.0)) < 1e-9
                        for r in rows)

    assert knowledge_eval.fusion_variants() == []
    assert [key for key, _, _ in knowledge_eval.fusion_variants(rrf_ks=(10, 20))] == ["k 10", "k 20"]
    assert [key for key, _, _ in knowledge_eval.fusion_variants((0.5,), (10, 20))] == ["k 10 kw 0.5", "k 20 kw 0.5"]

    (project / settings.KNOWLEDGE_EVAL_FILE).write_text(QUESTIONS, encoding="utf-8")
    monkeypatch.setattr(settings, "KNOWLEDGE_RRF_K", 30)
    assert cli.main(["knowledge", "eval", "--no-save", "--json", "--rrf-k", "10"]) == cli.EXIT_OK
    data = json.loads(capsys.readouterr().out)
    assert data["setup"]["rrf_k"] == 30 and "k 10" in data["summaries"]
    with pytest.raises(SystemExit):
        cli.main(["knowledge", "eval", "--rrf-k", "0"])


def test_the_eval_measures_a_dedicated_reranker_with_its_time(project, capsys, monkeypatch):
    """--reranker adds a column for VAF_RERANKER_MODEL, --rerank-candidates
    how many hits the rerankings read; each reranking reports its seconds."""
    handed = []

    def reversed_order(query, candidates, limit, model=None):
        handed.append(len(candidates))
        return list(reversed(candidates))[:limit]

    monkeypatch.setattr(reranker, "rerank_yes_no", reversed_order)
    monkeypatch.setattr(settings, "RERANKER_MODEL", "qwen3-reranker:4b")
    (project / settings.KNOWLEDGE_EVAL_FILE).write_text(QUESTIONS, encoding="utf-8")
    assert cli.main(["knowledge", "eval", "--no-save", "--reranker", "--rerank-candidates", "1"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "reranker qwen3-reranker:4b · 1 candidates" in out and "s/question" in out
    assert handed and set(handed) == {1}
    assert cli.main(["knowledge", "eval", "--no-save", "--json", "--reranker"]) == cli.EXIT_OK
    data = json.loads(capsys.readouterr().out)
    assert data["summaries"]["reranker"]["seconds"] is not None
    assert data["setup"]["rerank_candidates"] == settings.RERANK_CANDIDATES
    assert all("reranker" in r["seconds"] for r in data["results"] if not r["error"])

def test_a_changed_chunk_setting_is_seen_by_the_update_and_the_eval(project, capsys, monkeypatch):
    """Each file records how it was cut: after a change of the setting the
    files count as changed, a normal update indexes them again, and the
    eval names the setting the index was made with, not the current one."""
    from visual_agent_forge.backend.services.knowledge.knowledge_status import all_file_statuses

    (project / settings.KNOWLEDGE_EVAL_FILE).write_text(QUESTIONS, encoding="utf-8")
    context = cli.resolve_project(None)
    assert {f.status for f in all_file_statuses(context)} == {"indexed"}
    monkeypatch.setattr(settings, "DEFAULT_CHUNK_OVERLAP_TOKENS", 40)
    assert {f.status for f in all_file_statuses(context)} == {"changed"}

    assert cli.main(["knowledge", "eval", "--no-save"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "chunk setting 260/320, overlap 0, cleanup" in out and "⚠ The index was not made" in out

    assert cli.main(["knowledge", "reindex"]) == cli.EXIT_OK  # no --force needed
    assert "2 indexed, 0 unchanged" in capsys.readouterr().out
    assert {f.status for f in all_file_statuses(context)} == {"indexed"}
    assert cli.main(["knowledge", "eval", "--no-save"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "overlap 40" in out and "⚠" not in out

def test_the_hybrid_search_test_set_stays_valid(tmp_path, monkeypatch, capsys):
    """tests/data/hybride_suche: every expected passage is in the index and
    the full text finds the questions meant for it (exact strings, codes).
    The meaning side needs a real embeddings model; here it is a stand-in."""
    import shutil
    from pathlib import Path

    data = Path(__file__).parent / "data" / "hybride_suche"
    monkeypatch.setattr(settings, "DIR", tmp_path)
    folder = tmp_path / "projects" / "demo"
    shutil.copytree(data / "knowledge", folder / "knowledge")
    shutil.copy(data / "knowledge_eval.yaml", folder / settings.KNOWLEDGE_EVAL_FILE)
    (tmp_path / "projects.json").write_text(json.dumps({"projects": {"p1": {
        "id": "p1", "name": "Demo", "slug": "demo", "path": str(folder), "api_key_hash": "x",
    }}}), encoding="utf-8")
    monkeypatch.setattr(embeddings, "embed", lambda texts, model=None, stats=None: [vector(t) for t in texts])
    assert cli.main(["knowledge", "reindex"]) == cli.EXIT_OK
    capsys.readouterr()
    assert cli.main(["knowledge", "eval", "--json", "--no-save"]) == cli.EXIT_OK
    results = {r["question"]: r for r in json.loads(capsys.readouterr().out)["results"]}
    assert len(results) == 8 and all(r["in_index"] and not r["error"] for r in results.values()), results
    for question in ("Wie lautet das Passwort für das Gäste-WLAN?",
                     "Welcher Fail-Safe Code wird bei Überhitzung ausgelöst?"):
        assert results[question]["keywords"] == 1, results[question]



def test_the_space_test_set_stays_valid(tmp_path, monkeypatch, capsys):
    """tests/data/raumfahrt (Wikipedia articles loaded with the globe icon):
    every expected passage is in the index, and the chunks carry the
    articles' sections."""
    import shutil
    from pathlib import Path

    from visual_agent_forge.backend.forge.tools.library.knowledge_search import with_knowledge

    data = Path(__file__).parent / "data" / "raumfahrt"
    monkeypatch.setattr(settings, "DIR", tmp_path)
    folder = tmp_path / "projects" / "demo"
    shutil.copytree(data / "knowledge", folder / "knowledge")
    (tmp_path / "projects.json").write_text(json.dumps({"projects": {"p1": {
        "id": "p1", "name": "Demo", "slug": "demo", "path": str(folder), "api_key_hash": "x",
    }}}), encoding="utf-8")
    monkeypatch.setattr(embeddings, "embed", lambda texts, model=None, stats=None: [vector(t) for t in texts])
    assert cli.main(["knowledge", "reindex"]) == cli.EXIT_OK
    capsys.readouterr()
    assert cli.main(["knowledge", "eval", "--json", "--no-save", "--file",
                     str(data / "knowledge_eval.yaml")]) == cli.EXIT_OK
    run = json.loads(capsys.readouterr().out)
    missing = [r["question"] for r in run["results"] if not r["in_index"] or r["error"]]
    assert len(run["results"]) == 68 and not missing, missing

    from visual_agent_forge.backend.services.knowledge.knowledge_service import get_chunks_for_file

    context = cli.resolve_project(None)
    chunks = with_knowledge(context, lambda db: get_chunks_for_file(db, "raumfahrt/Apollo 11.md"))
    paths = {c["header_path"] if isinstance(c, dict) else c.header_path for c in chunks}
    assert "Apollo 11 > Flugverlauf > Auf dem Mond" in paths


def test_another_questions_file_is_compared_only_with_itself(project, capsys, tmp_path):
    """--file: a questions file from anywhere (a test set in VAF's source);
    its runs are compared with its own earlier runs, not the project's."""
    (project / settings.KNOWLEDGE_EVAL_FILE).write_text(QUESTIONS, encoding="utf-8")
    other = tmp_path / "set" / "knowledge_eval.yaml"
    other.parent.mkdir()
    other.write_text("questions:\n  - question: Was taten die grauen Herren?\n    expect: grauen Herren wurden\n",
                     encoding="utf-8")
    assert cli.main(["knowledge", "eval"]) == cli.EXIT_OK  # the project's file
    capsys.readouterr()
    assert cli.main(["knowledge", "eval", "--file", str(other)]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "knowledge_eval.yaml: 1 questions" in out and "Compared with" not in out  # not with the project's run
    assert cli.main(["knowledge", "eval", "--file", str(other)]) == cli.EXIT_OK
    assert "Compared with" in capsys.readouterr().out
    assert cli.main(["knowledge", "eval", "--file", str(tmp_path / "missing.yaml")]) == cli.EXIT_FAILED
    assert "There is no questions file" in capsys.readouterr().err
    context = cli.resolve_project(None)
    assert knowledge_eval.previous(context)["questions_file"] == settings.KNOWLEDGE_EVAL_FILE
    assert knowledge_eval.previous(context, str(other.resolve()))["questions_file"] == str(other.resolve())
