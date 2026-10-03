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


def paragraph(n):
    """About 40 tokens in three sentences, the last one naming the paragraph."""
    return f"Paragraph {n} starts here with some words. It goes on for a while longer. Its end is sentence {n}."


def test_a_full_chunk_hands_its_last_sentences_to_the_next():
    """Without headings (a web page saved without them) the chunks are cut
    by length: each starts with the end of the one before."""
    chunker = markdown_chunker.MarkdownChunker(target_tokens=100, hard_max_tokens=120, overlap_tokens=30)
    chunks = chunker.chunk_markdown("\n\n".join(paragraph(n) for n in range(1, 9)))
    assert len(chunks) > 2
    for before, chunk in zip(chunks, chunks[1:]):
        carried = chunk["content"].split("\n\n")[0]
        assert before["content"].endswith(carried) and carried != chunk["content"], (before, chunk)
        assert chunker._count_tokens(chunk["content"]) <= 120
    assert "Paragraph 8" in chunks[-1]["content"]
    # A long last paragraph hands on only its last sentences, as many as fit
    chunker.overlap_tokens = 20
    long_end = "\n\n".join([paragraph(1), paragraph(2), " ".join(paragraph(n) for n in (4, 5)), paragraph(6)])
    second = chunker.chunk_markdown(long_end)[1]["content"]
    assert second.startswith("It goes on for a while longer. Its end is sentence 5.\n\nParagraph 6"), second


def test_no_overlap_across_a_heading_or_when_switched_off():
    chunker = markdown_chunker.MarkdownChunker(target_tokens=100, hard_max_tokens=120, overlap_tokens=30)
    md = f"# One\n\n{paragraph(1)}\n\n{paragraph(2)}\n\n{paragraph(3)}\n\n# Two\n\n{paragraph(4)}"
    chunks = chunker.chunk_markdown(md)
    second = [c for c in chunks if c["header_path"] == "Two"]
    assert [c["content"] for c in second] == [f"# Two\n\n{paragraph(4)}"]  # a new section starts clean
    # An overlap alone before the heading is no chunk of its own
    assert all(c["content"].count("Paragraph") >= 1 and "Paragraph" in c["content"].split("\n\n")[-1]
               for c in chunks)
    plain = markdown_chunker.MarkdownChunker(target_tokens=100, hard_max_tokens=120, overlap_tokens=0)
    text = contents(plain.chunk_markdown("\n\n".join(paragraph(n) for n in range(1, 9))))
    assert text.count("sentence 3.") == 1


def test_a_block_too_large_is_cut_and_its_neighbours_join_the_pieces():
    """A long quote is cut into pieces that fill chunks like other blocks:
    the line before it and its "— Carl Sagan" do not end up alone."""
    quote = "\n>\n".join("> " + ("Sentence of the quote with some words. " * 18).strip() for _ in range(4))
    md = f"# Pale Blue Dot\n\n## Reflections\n\nIn his book, Carl Sagan writes:\n\n{quote}\n\n— Carl Sagan\n\n## Legacy\n\nText."
    chunker = markdown_chunker.MarkdownChunker(target_tokens=260, hard_max_tokens=320)
    chunks = [c for c in chunker.chunk_markdown(md) if c["header_path"] == "Pale Blue Dot > Reflections"]
    assert len(chunks) == 4
    assert chunks[0]["content"].startswith("## Reflections\n\nIn his book") and "> Sentence" in chunks[0]["content"]
    assert chunks[-1]["content"].endswith("words.\n\n— Carl Sagan")
    assert all(chunker._count_tokens(c["content"]) <= 320 for c in chunks)
    assert not any(line.strip() == ">" for c in chunks for line in c["content"].splitlines())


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
