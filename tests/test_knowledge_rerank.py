"""Optional reranking of knowledge search hits by the chat model: one call,
a score per candidate, sorted by it; the search order stands where the
model says nothing usable."""

import json

import pytest

from visual_agent_forge.backend.services.knowledge import reranker
from visual_agent_forge.config import settings


def hits(n):
    return [{"chunk_id": 100 + i, "file_path": "apollo.pdf", "header_path": f"Part {i}",
             "content": f"Passage {i} " + "x" * 2000, "rrf_score": 0.03 - i / 1000} for i in range(1, n + 1)]


@pytest.fixture
def chat(monkeypatch):
    calls = []

    def fake_chat(**kwargs):
        calls.append(kwargs)
        return {"message": {"content": calls[-1].pop("_answer", fake_chat.answer)}}

    fake_chat.answer = "{}"
    monkeypatch.setattr(reranker.ollama, "chat", fake_chat)
    return fake_chat, calls


def test_the_model_score_decides_ties_keep_the_search_order(chat):
    fake, calls = chat
    fake.answer = json.dumps({"scores": [{"id": 1, "score": 2}, {"id": 2, "score": 9}, {"id": 3, "score": 9},
                                         {"id": 4, "score": 0}]})
    ranked = reranker.rerank("How long was the EVA?", hits(5), limit=4)
    assert [(h["chunk_id"], h["rerank_score"], h["rank_before"]) for h in ranked] == [
        (102, 9, 2), (103, 9, 3), (101, 2, 1), (104, 0, 4)]  # #5 got no score: after the scored ones
    call = calls[0]
    assert call["model"] == settings.rerank_model and call["format"] == reranker.SCHEMA and call["think"] is False
    prompt = call["messages"][1]["content"]
    assert prompt.startswith("Question: How long was the EVA?") and "[5] (apollo.pdf › Part 5)" in prompt
    assert "x" * reranker.PASSAGE_CHARS not in prompt  # passages are shortened


def test_unreadable_answers_keep_the_search_order(chat):
    fake, _ = chat
    fake.answer = "Passage 3 looks best."
    assert [h["chunk_id"] for h in reranker.rerank("q", hits(3), limit=3)] == [101, 102, 103]
    assert reranker.parse_scores(json.dumps({"scores": [{"id": 9, "score": 5}, {"id": 1, "score": 42},
                                                        {"id": "x"}, {"id": 1, "score": 1}]}), 3) == {1: 10.0}
    assert reranker.rerank("q", [], limit=3) == []


def test_the_model_is_a_setting(monkeypatch):
    monkeypatch.setattr(settings, "RERANK_MODEL_SETTING", "")
    assert settings.rerank_model == settings.DEFAULT_MODEL
    monkeypatch.setattr(settings, "RERANK_MODEL_SETTING", "qwen3:4b")
    assert settings.rerank_model == "qwen3:4b"


def test_the_search_endpoint_reranks_on_request(monkeypatch):
    from visual_agent_forge.backend.api.v1.endpoints import knowledge as endpoint
    from visual_agent_forge.schemas.knowledge import SearchRequest

    asked = []
    monkeypatch.setattr(endpoint.sources, "of", lambda db, paths: {})
    monkeypatch.setattr(endpoint.knowledge_service, "search_hybrid",
                        lambda db, query, sub_path=None, limit=5: asked.append(limit) or hits(limit))
    monkeypatch.setattr(endpoint.reranker, "rerank",
                        lambda query, candidates, limit: [{**h, "rerank_score": 7.0, "rank_before": i}
                                                          for i, h in enumerate(reversed(candidates), 1)][:limit])
    plain = endpoint.search_knowledge(SearchRequest(query="q", limit=3), db=None)
    assert [h.chunk_id for h in plain] == [101, 102, 103] and plain[0].rank_before is None
    reranked = endpoint.search_knowledge(SearchRequest(query="q", limit=3, rerank=True), db=None)
    assert asked == [3, settings.RERANK_CANDIDATES]  # reranking reads the candidates (10), shows 3
    assert reranked[0].chunk_id == 100 + reranker.CANDIDATES and reranked[0].rerank_score == 7.0
    monkeypatch.setattr(endpoint.reranker, "rerank_decision",
                        lambda query, candidates, limit: [{**h, "rerank_score": 9.4, "rank_before": 2}
                                                          for h in candidates[1:2]])
    decided = endpoint.search_knowledge(SearchRequest(query="q", limit=3, rerank=True, rerank_with="decision"), db=None)
    assert [(h.chunk_id, h.rerank_score) for h in decided] == [(102, 9.4)]


def test_a_long_passage_shows_the_part_with_the_question_words(chat):
    """The answer is often not at the start of a chunk: the model sees the
    window with most of the question's words."""
    filler = "Ein Laserreflektor wurde auf der Oberfläche aufgestellt. " * 20
    content = filler + "Außerdem wurden Bodenproben entnommen und 21,6 kg Gestein gesammelt. " + filler
    terms = ["viel", "kg", "mondgestein", "bodenproben", "erde"]
    shown = reranker.excerpt(content, terms)
    assert "Bodenproben entnommen und 21,6 kg" in shown and shown.startswith("… ") and shown.endswith(" …")
    assert len(shown) <= reranker.PASSAGE_CHARS + 4
    assert reranker.excerpt("Short passage.", terms) == "Short passage."
    assert reranker.excerpt(filler, terms) == filler[:reranker.PASSAGE_CHARS] + " …"  # no match: the start

    fake, calls = chat
    reranker.rerank("Wie viel kg Mondgestein und Bodenproben?", [{"chunk_id": 1, "content": content}], limit=1)
    assert "Bodenproben entnommen" in calls[0]["messages"][1]["content"]


def test_rerank_decision_asks_system_one_once_per_search(monkeypatch):
    """One System One call: the search question as state, a yes/no question
    per passage (with the part that has the question's words), sorted by
    the probability of yes on the 0-10 scale; a passage without an answer
    keeps its place after the others."""
    import ollama

    calls = []

    def systemone(model, state, questions, keep_alive=None):
        calls.append({"model": model, "state": state, "questions": questions})
        noul = {"p1": 0.12, "p2": 0.94, "p3": 0.55}
        return ollama.SystemOneResponse(model=model, answers={
            key: {"type": "noul", "noul": value} for key, value in noul.items()}, usage={"input_tokens": 1, "output_tokens": 0})

    monkeypatch.setattr(reranker.ollama, "systemone", systemone)
    candidates = hits(4)
    candidates[1]["content"] = "x" * 1500 + " Außerdem wurden Bodenproben entnommen und 21,6 kg Gestein gesammelt."
    ranked = reranker.rerank_decision("Wie viele Kilo Proben?", candidates, limit=4)
    assert [(h["chunk_id"], h["rerank_score"], h["rank_before"]) for h in ranked] == [
        (102, 9.4, 2), (103, 5.5, 3), (101, 1.2, 1), (104, None, 4)]
    [call] = calls
    assert call["model"] == settings.DECISION_MODEL and call["state"] == "Question: Wie viele Kilo Proben?"
    assert set(call["questions"]) == {"p1", "p2", "p3", "p4"}
    question = call["questions"]["p2"]
    assert question["type"] == "noul" and "Bodenproben entnommen" in question["instructions"]
    assert question["instructions"].startswith("Does this passage answer the question? Passage from apollo.pdf › Part 2")
    assert reranker.rerank_decision("q", [], limit=3) == []


def logprobs(yes: float, no: float) -> dict:
    """An Ollama generate answer whose one token is yes or no."""
    import math

    first = "yes" if yes >= no else "no"
    return {"response": first, "logprobs": [{"token": first, "logprob": math.log(max(yes, no)), "top_logprobs": [
        {"token": "Yes", "logprob": math.log(yes)}, {"token": " no", "logprob": math.log(no)},
        {"token": "Maybe", "logprob": math.log(0.001)}]}]}


def test_a_dedicated_reranker_scores_by_the_probability_of_yes(monkeypatch):
    """rerank_yes_no: one short call per candidate (side by side), the
    probability of "yes" among yes/no as the score; Qwen3-Reranker gets its
    own raw prompt format, other models go through their template."""
    calls = []

    def generate(model, prompt, raw=None, think=None, logprobs=None, top_logprobs=None, options=None):
        calls.append({"model": model, "raw": raw, "prompt": prompt, "num_predict": options["num_predict"]})
        return logprobs_for(prompt)

    def logprobs_for(prompt):
        return logprobs(0.9, 0.1) if "21,6 kg" in prompt else logprobs(0.2, 0.8)

    monkeypatch.setattr(reranker.ollama, "generate", generate)
    hits = [{"content": "Der Start war am 16. Juli.", "file_path": "a.md"},
            {"content": "Außerdem wurden 21,6 kg Gestein gesammelt.", "file_path": "a.md", "header_path": "Mond"}]
    ranked = reranker.rerank_yes_no("Wie viele Kilo Proben?", hits, 2, model="dengcao/Qwen3-Reranker-4B")
    assert [h["rerank_score"] for h in ranked] == [9.0, 2.0] and ranked[0]["rank_before"] == 2
    assert len(calls) == 2 and all(c["raw"] and c["num_predict"] == 1 for c in calls)
    assert "<Query>: Wie viele Kilo Proben?" in calls[0]["prompt"] and "a.md › Mond" in calls[1]["prompt"]

    calls.clear()
    reranker.rerank_yes_no("Wie viele Kilo Proben?", hits, 2, model="gemma4:26b")
    assert not any(c["raw"] for c in calls) and "Answer only yes or no" in calls[0]["prompt"]

    monkeypatch.setattr(settings, "RERANKER_MODEL", "")
    with pytest.raises(ValueError, match="VAF_RERANKER_MODEL"):
        reranker.rerank_yes_no("q", hits, 2)
    assert reranker.yes_probability({"logprobs": [{"token": "Paris", "logprob": 0.0, "top_logprobs": []}]}) is None
    assert reranker.by_mode("reranker") is reranker.rerank_yes_no and reranker.by_mode("model") is reranker.rerank


def test_a_reranker_without_any_score_says_why(monkeypatch):
    """A cloud model returns no log-probabilities: the order would stand
    unnoticed, so the reranking fails with the reason (the agents' search
    then keeps its order and logs it)."""
    hits = [{"content": "a", "file_path": "a.md"}, {"content": "b", "file_path": "b.md"}]
    monkeypatch.setattr(reranker.ollama, "generate", lambda **kw: {"response": "Yes", "logprobs": None})
    with pytest.raises(ValueError, match="no token log-probabilities"):
        reranker.rerank_yes_no("q", hits, 2, model="gemma4:31b-cloud")

    monkeypatch.setattr(reranker.ollama, "generate", lambda **kw: {"response": "Paris", "logprobs": [
        {"token": "Paris", "logprob": 0.0, "top_logprobs": [{"token": "Paris", "logprob": 0.0}]}]})
    with pytest.raises(ValueError, match="none of the 2 passages"):
        reranker.rerank_yes_no("q", hits, 2, model="tiny")
