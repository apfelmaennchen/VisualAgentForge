"""ThinkTagFilter: <think> blocks in streamed text, however the chunks split them."""

import pytest

from visual_agent_forge.backend.forge.ollama_agent.think_tag_filter import ThinkTagFilter

TEXT = "Hello <think>weigh a < b</think>world <b>bold</b>"


def stream(chunks):
    think_filter = ThinkTagFilter()
    text, thinking = "", ""
    for chunk in chunks:
        parsed = think_filter.process_chunk(chunk)
        text, thinking = text + parsed.text_delta, thinking + parsed.thinking_delta
    rest = think_filter.flush()
    return text + rest.text_delta, thinking + rest.thinking_delta


@pytest.mark.parametrize("size", [1, 2, 3, 5, 7, len(TEXT)])
def test_tags_split_across_chunks(size):
    chunks = [TEXT[i:i + size] for i in range(0, len(TEXT), size)]
    assert stream(chunks) == ("Hello world <b>bold</b>", "weigh a < b")


def test_an_unfinished_tag_at_the_end_is_kept_as_text():
    assert stream(["price < 5 and <thi"]) == ("price < 5 and <thi", "")
    assert stream(["<think>still thinking</thi"]) == ("", "still thinking</thi")
