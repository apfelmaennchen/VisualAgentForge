import re
from dataclasses import dataclass
from typing import Dict, List

from markdown_it import MarkdownIt
from tokenizers import Tokenizer

from visual_agent_forge.config import settings


@dataclass
class Block:
    kind: str  # heading, table, code, list, paragraph, table_row
    level: int  # Heading-Level (1-6), sonst 0
    text: str


@dataclass
class MarkdownChunker:
    model_name: str = settings.DEFAULT_EMBEDDINGS_TOKENIZER
    target_tokens: int = 400
    hard_max_tokens: int = 500

    def __post_init__(self):
        # Exakter AST-Parser (CommonMark mit Tabellen-Plugin)
        self.md_parser = MarkdownIt("commonmark").enable("table")
        try:
            self.tokenizer = Tokenizer.from_pretrained(self.model_name)
        except Exception:
            self.tokenizer = Tokenizer.from_pretrained("gpt2")

    def _count_tokens(self, text: str) -> int:
        return len(self.tokenizer.encode(text).ids)

    def _is_valid_heading(self, text: str, level: int) -> bool:
        clean_text = re.sub(r"^#+\s*", "", text).strip()

        if level > 4:
            return False

        code_indicators = [
            "=", "[", "]", "(", ")", "st.", "import ", "def ", "return",
            "if ", "elif ", "else:", "for ", "while ", "print(", "requests."
        ]
        if any(indicator in clean_text for indicator in code_indicators):
            return False

        return True

    def _parse_to_blocks(self, md_text: str) -> List[Block]:
        tokens = self.md_parser.parse(md_text)
        blocks: List[Block] = []

        lines = md_text.splitlines()
        i = 0
        n_tokens = len(tokens)

        while i < n_tokens:
            token = tokens[i]

            # 1. Headings
            if token.type == "heading_open":
                level = int(token.tag[1])
                inline_content = tokens[i + 1].content if i + 1 < n_tokens else ""
                heading_text = f"{'#' * level} {inline_content}"

                if self._is_valid_heading(heading_text, level):
                    blocks.append(Block(kind="heading", level=level, text=heading_text))
                else:
                    blocks.append(Block(kind="paragraph", level=0, text=inline_content))

                i += 3
                continue

            # 2. Code-Blöcke
            elif token.type in ("fence", "code_block"):
                blocks.append(Block(kind="code", level=0, text=token.content))
                i += 1
                continue

            # 3. Tabellen
            elif token.type == "table_open":
                if token.map:
                    start_line, end_line = token.map
                    table_text = "\n".join(lines[start_line:end_line])

                    if self._count_tokens(table_text) <= self.hard_max_tokens:
                        blocks.append(Block(kind="table", level=0, text=table_text))
                    else:
                        table_lines = [
                            line for line in lines[start_line:end_line] if line.strip()
                        ]
                        for row in table_lines:
                            blocks.append(Block(kind="table_row", level=0, text=row))

                while i < n_tokens and tokens[i].type != "table_close":
                    i += 1
                i += 1
                continue

            # 4. Absätze und Listen
            elif token.type in ("paragraph_open", "bullet_list_open", "ordered_list_open"):
                if token.map:
                    start_line, end_line = token.map
                    text = "\n".join(lines[start_line:end_line]).strip()
                    if text:
                        kind = "list" if "list" in token.type else "paragraph"
                        blocks.append(Block(kind=kind, level=0, text=text))

                close_type = token.type.replace("_open", "_close")
                while i < n_tokens and tokens[i].type != close_type:
                    i += 1
                i += 1
                continue

            i += 1

        return blocks

    def _split_oversized_block(self, block: Block) -> List[str]:
        lines = [line for line in block.text.splitlines() if line.strip()]
        chunks = []
        current_lines: List[str] = []
        current_tokens = 0

        for line in lines:
            line_tokens = self._count_tokens(line)
            if current_tokens + line_tokens > self.hard_max_tokens and current_lines:
                chunks.append("\n".join(current_lines))
                current_lines = []
                current_tokens = 0

            current_lines.append(line)
            current_tokens += line_tokens

        if current_lines:
            chunks.append("\n".join(current_lines))

        return chunks

    def chunk_markdown(self, md_text: str) -> List[Dict[str, str]]:
        blocks = self._parse_to_blocks(md_text)

        chunks: List[Dict[str, str]] = []
        current_buffer: List[Block] = []
        current_tokens = 0
        current_breadcrumbs: Dict[int, str] = {}

        def get_header_path(breadcrumbs: List[str]) -> str:
            return " > ".join(breadcrumbs) if breadcrumbs else "Root"

        def flush_buffer(breadcrumbs: List[str]):
            nonlocal current_buffer, current_tokens
            if not current_buffer:
                return

            body_text = "\n\n".join(b.text for b in current_buffer)
            header_path = get_header_path(breadcrumbs)

            chunks.append({
                "content": body_text,
                "header_path": header_path
            })
            current_buffer = []
            current_tokens = 0

        active_path: List[str] = []

        for block in blocks:
            # Wenn eine neue Überschrift auftaucht, leeren wir vorherigen Buffer,
            # damit die Überschrift sauber den Anker für den NEUEN Chunk bildet.
            if block.kind == "heading":
                flush_buffer(active_path)

                current_breadcrumbs = {
                    lvl: txt
                    for lvl, txt in current_breadcrumbs.items()
                    if lvl < block.level
                }
                clean_heading = re.sub(r"^#+\s*", "", block.text).strip()
                current_breadcrumbs[block.level] = clean_heading
                active_path = [current_breadcrumbs[k] for k in sorted(current_breadcrumbs.keys())]

            block_tokens = self._count_tokens(block.text)

            if block_tokens > self.hard_max_tokens:
                flush_buffer(active_path)
                for piece in self._split_oversized_block(block):
                    chunks.append({
                        "content": piece,
                        "header_path": get_header_path(active_path)
                    })
                continue

            if current_tokens + block_tokens > self.target_tokens and current_buffer:
                flush_buffer(active_path)

            current_buffer.append(block)
            current_tokens += block_tokens

        flush_buffer(active_path)
        return chunks