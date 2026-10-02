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
    monkeypatch.setattr(endpoint.knowledge_service, "search_hybrid",
                        lambda db, query, sub_path=None, limit=5: asked.append(limit) or hits(limit))
    monkeypatch.setattr(endpoint.reranker, "rerank",
                        lambda query, candidates, limit: [{**h, "rerank_score": 7.0, "rank_before": i}
                                                          for i, h in enumerate(reversed(candidates), 1)][:limit])
    plain = endpoint.search_knowledge(SearchRequest(query="q", limit=3), db=None)
    assert [h.chunk_id for h in plain] == [101, 102, 103] and plain[0].rank_before is None
    reranked = endpoint.search_knowledge(SearchRequest(query="q", limit=3, rerank=True), db=None)
    assert asked == [3, reranker.CANDIDATES]  # reranking reads 20 candidates, shows 3
    assert reranked[0].chunk_id == 100 + reranker.CANDIDATES and reranked[0].rerank_score == 7.0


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
