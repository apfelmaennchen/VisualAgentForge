"""Knowledge review: the chunker follows the document's structure (no
duplicated list items, no dropped HTML, real headings with brackets),
estimates sizes without a tokenizer (no download), and embeddings are
batched and report the model's real token counts."""

from types import SimpleNamespace

import pytest

from visual_agent_forge.backend.services.knowledge import embeddings, markdown_chunker


@pytest.fixture
def chunker():
    return markdown_chunker.MarkdownChunker(target_tokens=60, hard_max_tokens=80)


def contents(chunks):
    return "\n\n".join(c["content"] for c in chunks)


def test_nested_lists_are_not_duplicated(chunker):
    md = "# Plan\n\n- one\n  - a\n  - b\n- two\n- three\n"
    text = contents(chunker.chunk_markdown(md))
    assert text.count("- two") == 1 and text.count("- three") == 1 and "  - a" in text


def test_html_and_quotes_are_kept(chunker):
    text = contents(chunker.chunk_markdown("# A\n\n<div>HTML note</div>\n\n> A quote.\n"))
    assert "<div>HTML note</div>" in text and "> A quote." in text


def test_headings_with_brackets_are_headings(chunker):
    chunks = chunker.chunk_markdown("# Report\n\n## Results (2024)\n\nText.\n\n## x = 1\n\nMore.\n")
    assert chunks[-1]["header_path"] == "Report > Results (2024)"  # 'x = 1' is code, not a heading
    assert markdown_chunker.looks_like_code("import os") and markdown_chunker.looks_like_code("run(job)")
    assert not markdown_chunker.looks_like_code("Section 3 (draft) [v2]")


def test_large_tables_repeat_their_header(chunker):
    rows = "\n".join(f"| {i} | customer number {i} with a long description |" for i in range(40))
    chunks = chunker.chunk_markdown("# Customers\n\n| id | text |\n|---|---|\n" + rows)
    assert len(chunks) > 1
    assert all(c["content"].startswith("| id | text |\n|---|---|") for c in chunks)
    assert all(c["header_path"] == "Customers" for c in chunks)
    assert contents(chunks).count("customer number 39 ") == 1


def test_sizes_are_estimated_without_a_tokenizer():
    chunker = markdown_chunker.MarkdownChunker()
    assert chunker._count_tokens("x" * 40) == 10
    assert chunker.chunk_markdown("# A\n\nText.")[0]["header_path"] == "A"


def test_embeddings_are_batched(monkeypatch):
    calls = []

    class Response(dict):
        prompt_eval_count = None

    def fake_embed(model, input):
        calls.append(len(input))
        response = Response(embeddings=[[float(len(t))] for t in input])
        response.prompt_eval_count = 3 * len(input)  # 3 tokens per text
        return response

    monkeypatch.setattr(embeddings, "ollama", SimpleNamespace(embed=fake_embed))
    stats = embeddings.EmbedStats()
    vectors = embeddings.embed(["x" * 12] * 70, stats=stats)
    assert calls == [32, 32, 6] and len(vectors) == 70
    assert embeddings.embed_one("abc") == [3.0]
    # One line per indexing run, not per chunk
    assert stats.summary() == "embedded 70 chunks, Ø 12 characters, Ø 3 tokens per chunk (4.0 characters per token)"
