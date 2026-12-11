"""
Visual Agent Forge - Options measured for a model, as comments
==============================================================
The agents VAF ships carry the options measured for particular models
(qwen4's thinking level and draft, Qwen's sampling without thinking, ...)
as comments under `options`, so nothing takes effect that the file does
not show. Comments only help if someone sees them: this module finds the
block for a model in an agent file, so `vaf setup` and the agent view can
say that it is there and still commented out.

A block starts at a comment line whose first word names a model (a
letter first, a digit in it: `# qwen4 (2026-12-04): ...`, `# gemma4 (the
default model) ...`) and runs to the next such line or the end of the
options; its option lines are comments like `# think: low`.
"""

from __future__ import annotations

import re

from visual_agent_forge.config import settings

# Options whose commented lines count as "measured, still commented out"
OPTION_KEYS = ("think", "draft_num_predict", "temperature", "top_p", "top_k", "min_p",
               "presence_penalty", "repeat_penalty")
_OPTION_LINE = re.compile(rf"^\s*#\s*({'|'.join(OPTION_KEYS)})\s*:\s*\S")
_COMMENT = re.compile(r"^\s*#\s*(\S+)")
# Families VAF's own defaults are set for (VAF_DEFAULT_MODEL is gemma4:12b)
DEFAULT_FAMILY = "gemma4"


def family(model: str) -> str:
    """`qwen4:latest` -> `qwen4`, `gemma4:26b` -> `gemma4`; a namespace
    (`user/model`) and a `-cloud` tag do not change it."""
    name = (model or "").strip().lower().split(":")[0]
    return name.rsplit("/", 1)[-1]


def _options_lines(content: str) -> list[str]:
    """The lines under `options:` in the front matter (indented or comments)."""
    lines = content.splitlines()
    if not lines or lines[0].strip() != "---":
        return []
    found: list[str] = []
    inside = False
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if inside:
            if line.strip() and not line[0].isspace() and not line.lstrip().startswith("#"):
                break  # the next top-level key
            found.append(line)
        elif line.startswith("options:"):
            inside = True
    return found


def _header(line: str) -> str | None:
    """The model a comment line starts a block for, or None."""
    if _OPTION_LINE.match(line):
        return None
    match = _COMMENT.match(line)
    if not match:
        return None
    word = match.group(1).rstrip(":,").lower()
    if word[:1].isalpha() and any(c.isdigit() for c in word):
        return family(word)
    return None


def commented_options(content: str, model: str) -> list[str]:
    """The option lines measured for `model`'s family that are still
    comments in this agent file (`think: low`, ...); empty when there is no
    block for it, or when a line of the block is in use: then someone has
    chosen from it (the block may offer alternatives, such as the sampling
    for `think: false`)."""
    wanted = family(model)
    if not wanted:
        return []
    lines: list[str] = []
    current: str | None = None
    for line in _options_lines(content):
        header = _header(line)
        if header is not None:
            current = header
            continue
        if current != wanted:
            continue
        if _OPTION_LINE.match(line):
            lines.append(line.split("#", 1)[1].strip())
        elif line.strip() and not line.lstrip().startswith("#"):
            return []  # an option of the block uncommented
    return lines


def agent_note(content: str, model: str) -> str | None:
    """For the agent view: a note when the file has options measured for
    its model still commented out."""
    lines = commented_options(content, model)
    if not lines:
        return None
    return (f"Options measured for {family(model)} stand as comments under options "
            f"({', '.join(lines)}): the comments there say when; uncomment them in the file view "
            "(docs/concepts/agents.md).")


def setup_note(chat_model: str) -> str | None:
    """For `vaf setup`: what a chat model other than gemma4 asks of the
    project's agents, read from the template's agent files (which of them
    carry options for it: all for qwen4, vaf_default and vaf_max for a
    model measured only as the chat agent)."""
    name = family(chat_model)
    if not name or name == DEFAULT_FAMILY:
        return None
    agents = sorted(settings.TEMPLATES_DIR.glob("agents/**/*.md"))
    carrying = []
    for path in agents:
        try:
            if commented_options(path.read_text(encoding="utf-8"), name):
                carrying.append(path.stem)
        except OSError:
            continue
    if carrying:
        which = ("The agents of a new project carry" if len(carrying) == len(agents)
                 else f"Agents of a new project ({', '.join(carrying)}) carry")
        return (f"{which} options measured for {name} as comments under options: uncomment "
                "them there; see docs/concepts/agents.md. Existing projects: copy the lines from "
                "docs/reference/model_benchmarks.md.")
    return (f"No options measured for {name} yet: its agents run with the values of its model "
            "file. docs/reference/model_benchmarks.md lists what was measured, and "
            "`vaf bench --option ...` measures it.")
