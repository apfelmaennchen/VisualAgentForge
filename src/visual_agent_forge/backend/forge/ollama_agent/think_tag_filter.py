from dataclasses import dataclass

@dataclass
class ParsedChunk:
    text_delta: str = ""
    thinking_delta: str = ""

class ThinkTagFilter:
    """
    Filters inline <think>...</think> tags from a streaming text generator.
    Buffers incomplete tag boundaries across chunk transitions to prevent leaking
    control tokens into the user interface.
    """
    OPEN_TAG = "<think>"
    CLOSE_TAG = "</think>"

    def __init__(self):
        self.in_think_tag: bool = False
        self.buffer: str = ""

    def process_chunk(self, chunk_text: str) -> ParsedChunk:
        if not chunk_text:
            return ParsedChunk()

        data = self.buffer + chunk_text
        self.buffer = ""

        res_text = []
        res_thinking = []
        idx = 0
        length = len(data)

        while idx < length:
            if not self.in_think_tag:
                target_tag = self.OPEN_TAG
                pos = data.find(target_tag, idx)

                if pos != -1:
                    # Append text prior to <think>
                    res_text.append(data[idx:pos])
                    self.in_think_tag = True
                    idx = pos + len(target_tag)
                else:
                    # Check for partial match at the tail of data
                    remaining = data[idx:]
                    partial_match = False
                    for i in range(len(target_tag) - 1, 0, -1):
                        if remaining.endswith(target_tag[:i]):
                            res_text.append(remaining[:-i])
                            self.buffer = target_tag[:i]
                            partial_match = True
                            break
                    if not partial_match:
                        res_text.append(remaining)
                    break
            else:
                target_tag = self.CLOSE_TAG
                pos = data.find(target_tag, idx)

                if pos != -1:
                    # Append thinking content prior to </think>
                    res_thinking.append(data[idx:pos])
                    self.in_think_tag = False
                    idx = pos + len(target_tag)
                else:
                    # Check for partial match at the tail of data
                    remaining = data[idx:]
                    partial_match = False
                    for i in range(len(target_tag) - 1, 0, -1):
                        if remaining.endswith(target_tag[:i]):
                            res_thinking.append(remaining[:-i])
                            self.buffer = target_tag[:i]
                            partial_match = True
                            break
                    if not partial_match:
                        res_thinking.append(remaining)
                    break

        return ParsedChunk(
            text_delta="".join(res_text),
            thinking_delta="".join(res_thinking)
        )

    def flush(self) -> ParsedChunk:
        """Flushes remaining buffered text at stream end."""
        remaining = self.buffer
        self.buffer = ""
        if not remaining:
            return ParsedChunk()

        if self.in_think_tag:
            return ParsedChunk(thinking_delta=remaining)
        return ParsedChunk(text_delta=remaining)