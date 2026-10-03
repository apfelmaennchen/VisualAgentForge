"""
Visual Agent Forge - Markdown Chunker
=====================================
Splits the Markdown of a knowledge file into chunks of about
`target_tokens` (never more than `hard_max_tokens`) along its structure:
headings start a new chunk and give the following chunks their path
("Contract > Payment"), tables, code blocks and lists stay whole when they
fit. With `overlap_tokens` (off by default: it made the search worse,
see config.py), a chunk that ends only because it is full hands its last
sentences to the next; at a heading there is no overlap, a new section is
a new topic.

Sizes are estimated from the length (CHARS_PER_TOKEN), not counted with
the embeddings model's tokenizer: that would be a download from Hugging
Face (VAF must index offline) and only fits one model. The chunks are far
below the embeddings model's context, so an estimate is enough; the real
counts come back with the embeddings and are logged per indexing run
(embeddings.EmbedStats).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from markdown_it import MarkdownIt

from visual_agent_forge.config import settings

# About right for English and German prose with modern subword tokenizers;
# dense text (numbers, code) has more tokens per character
CHARS_PER_TOKEN = 4

_SENTENCE_END = re.compile(r"(?<=[.!?…:])\s+")

# A "heading" that is really a line of code, e.g. '# import os' in a
# script pasted without a code fence, or '# x = 1'
_CODE_LINE = re.compile(
    r"^(import |from \S+ import |def |class |return\b|if .*:$|elif |else:|for .*:$|while .*:$|print\()"
    r"|\w\(.*\)\s*$"          # a call: name(...) at the end
    r"|^[\w.\[\]]+\s*=[^=]"   # an assignment: x = ..., cfg.a = ...
)


@dataclass
class Block:
    kind: str  # heading, table, code, list, paragraph; overlap (the end of the chunk before)
    level: int  # heading level (1-6), else 0
    text: str


def looks_like_code(heading: str) -> bool:
    return bool(_CODE_LINE.search(heading.strip()))


@dataclass
class MarkdownChunker:
    target_tokens: int = settings.DEFAULT_CHUNK_TOKENS
    hard_max_tokens: int = settings.DEFAULT_CHUNK_MAX_TOKENS
    overlap_tokens: int = settings.DEFAULT_CHUNK_OVERLAP_TOKENS
    md_parser: Any = field(init=False, repr=False)

    def __post_init__(self) -> None:
        # CommonMark with tables: the same structure a Markdown viewer shows
        self.md_parser = MarkdownIt("commonmark").enable("table")

    def _count_tokens(self, text: str) -> int:
        return max(1, len(text) // CHARS_PER_TOKEN)

    # --- Markdown -> blocks ------------------------------------------------

    def _parse_to_blocks(self, md_text: str) -> list[Block]:
        tokens = self.md_parser.parse(md_text)
        lines = md_text.splitlines()
        blocks: list[Block] = []

        def source(token: Any) -> str:
            start, end = token.map
            return "\n".join(lines[start:end]).strip()

        def skip_to_close(i: int) -> int:
            """Index after the token that closes tokens[i] (the one at the
            same nesting level: a nested list has its own close token)."""
            open_token = tokens[i]
            close_type = open_token.type.replace("_open", "_close")
            i += 1
            while i < len(tokens) and not (tokens[i].type == close_type and tokens[i].level == open_token.level):
                i += 1
            return i + 1

        i = 0
        while i < len(tokens):
            token = tokens[i]
            if token.type == "heading_open":
                level = int(token.tag[1])
                content = tokens[i + 1].content if i + 1 < len(tokens) else ""
                if level <= 4 and not looks_like_code(content):
                    blocks.append(Block("heading", level, f"{'#' * level} {content}"))
                else:
                    blocks.append(Block("paragraph", 0, content))
                i = skip_to_close(i)
            elif token.type in ("fence", "code_block"):
                blocks.append(Block("code", 0, token.content))
                i += 1
            elif token.type == "html_block":
                blocks.append(Block("paragraph", 0, token.content.strip()))
                i += 1
            elif token.type == "table_open":
                if token.map:
                    blocks.extend(self._table_blocks(source(token)))
                i = skip_to_close(i)
            elif token.type in ("paragraph_open", "bullet_list_open", "ordered_list_open", "blockquote_open"):
                if token.map and (text := source(token)):
                    kind = "list" if "list" in token.type else "paragraph"
                    blocks.append(Block(kind, 0, text))
                i = skip_to_close(i)
            else:
                i += 1
        return [b for b in blocks if b.text]

    def _table_blocks(self, table: str) -> list[Block]:
        """A table as one block, or, if too large, as pieces that each
        repeat the header row: a row without its column names means little
        to the embeddings model and to the reader of a search hit."""
        if self._count_tokens(table) <= self.hard_max_tokens:
            return [Block("table", 0, table)]
        rows = [line for line in table.splitlines() if line.strip()]
        header, body = rows[:2], rows[2:]
        pieces: list[Block] = []
        current: list[str] = []
        for row in body:
            # Counted as joined text: the sum of the rows' counts is off by the line breaks
            if current and self._count_tokens("\n".join(header + current + [row])) > self.hard_max_tokens:
                pieces.append(Block("table", 0, "\n".join(header + current)))
                current = []
            current.append(row)
        if current:
            pieces.append(Block("table", 0, "\n".join(header + current)))
        return pieces

    def _fitting_blocks(self, md_text: str) -> list[Block]:
        """The blocks, a block too large for a chunk as its pieces: they then
        fill chunks like any other block, so the text before and after it
        joins them (a long quote and its "— Carl Sagan" stayed apart when
        the pieces were chunks of their own)."""
        blocks: list[Block] = []
        for block in self._parse_to_blocks(md_text):
            if block.kind != "heading" and self._count_tokens(block.text) > self.hard_max_tokens:
                blocks.extend(Block(block.kind, 0, piece) for piece in self._split_oversized_block(block))
            else:
                blocks.append(block)
        return blocks

    def _split_oversized_block(self, block: Block) -> list[str]:
        """Line by line; a single line longer than the limit stays one piece."""
        pieces: list[str] = []
        current: list[str] = []
        current_tokens = 0
        # Blank lines and the empty '>' lines between a quote's paragraphs separate, they carry nothing
        for line in (line for line in block.text.splitlines() if line.strip() not in ("", ">")):
            line_tokens = self._count_tokens(line)
            if current and current_tokens + line_tokens > self.hard_max_tokens:
                pieces.append("\n".join(current))
                current, current_tokens = [], 0
            current.append(line)
            current_tokens += line_tokens
        if current:
            pieces.append("\n".join(current))
        return pieces

    # --- blocks -> chunks --------------------------------------------------

    def _overlap(self, buffer: list[Block]) -> Block | None:
        """The end of a full chunk for the start of the next: the last
        sentences of its last paragraph, as many as fit. Tables, lists and
        code repeat nothing (a table piece repeats its header anyway)."""
        last = buffer[-1] if buffer else None
        if self.overlap_tokens <= 0 or last is None or last.kind != "paragraph":
            return None
        # At most a third of a chunk: the rest is new text
        limit = min(self.overlap_tokens, self.target_tokens // 3)
        kept: list[str] = []
        for sentence in reversed(_SENTENCE_END.split(last.text.strip())):
            if self._count_tokens(" ".join([sentence, *kept])) > limit:
                break
            kept.insert(0, sentence)
        return Block("overlap", 0, " ".join(kept)) if kept else None

    def chunk_markdown(self, md_text: str) -> list[dict[str, str]]:
        """[{"content", "header_path"}]; a heading starts a new chunk."""
        chunks: list[dict[str, str]] = []
        buffer: list[Block] = []
        buffer_tokens = 0
        headings: dict[int, str] = {}  # level -> text of the current headings
        path = "Root"

        def flush(carry: bool = False) -> None:
            nonlocal buffer, buffer_tokens
            # Headings alone (one followed at once by the next) are no chunk:
            # they are in the header_path of what follows; nor is an overlap
            # alone, which only repeats the chunk before
            if any(b.kind not in ("heading", "overlap") for b in buffer):
                chunks.append({"content": "\n\n".join(b.text for b in buffer), "header_path": path})
            overlap = self._overlap(buffer) if carry else None
            buffer = [overlap] if overlap else []
            buffer_tokens = self._count_tokens(overlap.text) if overlap else 0

        for block in self._fitting_blocks(md_text):
            if block.kind == "heading":
                flush()
                headings = {lvl: txt for lvl, txt in headings.items() if lvl < block.level}
                headings[block.level] = re.sub(r"^#+\s*", "", block.text).strip()
                path = " > ".join(headings[lvl] for lvl in sorted(headings)) or "Root"

            block_tokens = self._count_tokens(block.text)
            if buffer and buffer_tokens + block_tokens > self.target_tokens:
                if len(buffer) == 1 and buffer[0].kind in ("heading", "overlap"):
                    # Not a chunk of its own: a heading is in the header_path
                    # of what follows, an overlap belongs to it; both go if
                    # the block would not fit with them
                    if buffer_tokens + block_tokens > self.hard_max_tokens:
                        buffer, buffer_tokens = [], 0
                else:
                    # Full: the next chunk starts with the end of this one
                    flush(carry=True)
                    if buffer_tokens + block_tokens > self.hard_max_tokens:
                        buffer, buffer_tokens = [], 0
            buffer.append(block)
            buffer_tokens += block_tokens

        flush()
        return chunks
