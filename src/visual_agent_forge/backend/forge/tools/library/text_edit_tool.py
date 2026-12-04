"""
Visual Agent Forge - Text edits and comparison
==============================================
Two tools for flows that change a text in steps, e.g. a model suggests
changes and code builds them in, or a model revises a whole text and code
shows what it changed:

- apply_text_edits: replaces passages (old → new) and inserts new ones
  after a given passage, word for word. A model's quote rarely matches a
  text read from a PDF exactly, so whitespace, line breaks and the kind of
  quotation marks do not count. What is not found is reported, never
  guessed.
- compare_texts: the sentences that changed between two versions, word
  counts, and which passages to keep are no longer there.

No model is involved, so a flow can rely on the result: the rest of the
text stays as it was.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import difflib
import re
from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory

_QUOTES = '„“”"‚‘’\'«»'


def _word(word: str, endings: bool) -> str:
    """One word of a pattern; with `endings` its last letter may differ and
    up to three more may follow (erledigt/erledigte, hat/hatte), but not
    its stem (vollsten/vollen stay different)."""
    if endings and len(word) > 2 and word[-1].isalpha():
        return re.escape(word[:-1]) + r"\w{0,4}"
    return re.escape(word)


def _pattern(passage: str | None, endings: bool = False) -> re.Pattern[str] | None:
    """A passage as a search pattern: any whitespace (also a line break from
    a PDF) between words, any kind of quotation mark, and a comma, semicolon
    or colon between two words may be there or not (a model copying a
    sentence adds or drops one easily). The words themselves must match."""
    raw = (passage or "").split()
    if not raw:
        return None
    # The last word keeps its punctuation: a match must not end inside it
    words = [_word(word.rstrip(",;:") or word, endings) for word in raw[:-1]] + [_word(raw[-1], endings)]
    pattern = r"[,;:]?\s+".join(words)
    # One pass: the inserted class is not scanned again
    return re.compile(re.sub(f"[{re.escape(_QUOTES)}]", f"[{re.escape(_QUOTES)}]", pattern))


def _find(text: str, passage: str | None, endings: bool = False) -> re.Match[str] | None:
    pattern = _pattern(passage, endings)
    return pattern.search(text) if pattern else None


# A dot that ends no sentence: a day or an ordinal ("1. April", "30.
# September"), an abbreviation ("Dr.", "z. B.", "bzw."). Years (four
# digits) do end one: "seit 2019. Sie …"
_NOT_AN_END = re.compile(
    r"(?:\b\d{1,2}|\b[a-zäöü]|\b[a-zäöü]\.\s?[a-zA-ZäöüÄÖÜ]"
    r"|\b(?:Dr|Prof|Dipl|Ing|Hr|Fr|Nr|St|Abs|Tel|ca|bzw|ggf|evtl|inkl|usw|vgl|bspw|sog))\.$")


def _sentences(text: str) -> list[str]:
    sentences = []
    for paragraph in re.split(r"\n\s*\n", text or ""):
        start = 0
        for end in re.finditer(r"[.!?]\s+", paragraph):
            candidate = paragraph[start:end.start() + 1]
            if end.group().startswith(".") and _NOT_AN_END.search(candidate):
                continue
            sentences.append(candidate)
            start = end.end()
        sentences.append(paragraph[start:])
    return [s.strip() for s in sentences if s.strip()]


def _closest(passage: str, text: str) -> tuple[str, float]:
    """The stretch of text most like a passage that is no longer there word
    for word, and how alike (0-1): 0.9 is a changed tense or word, 0.5 a
    different statement. Windows of about the passage's length are compared,
    so a passage that was part of a longer sentence still finds its match."""
    target = " ".join(passage.split())
    words, size = text.split(), len(passage.split())
    best, score = "", 0.0
    for length in range(max(1, size - 2), size + 3):
        for start in range(0, max(1, len(words) - length + 1)):
            window = " ".join(words[start:start + length])
            ratio = difflib.SequenceMatcher(None, target, window, autojunk=False).ratio()
            if ratio > score:
                best, score = window, ratio
    return best, round(score, 2)


EDIT_KEYS = ("old", "new")
INSERTION_KEYS = ("after", "text")


def check_items(edits: list[Any] | None, insertions: list[Any] | None) -> None:
    """Every edit {old, new} and insertion {after, text} as the tools take
    them, before any is applied: a missing 'new' read as empty deleted the
    passage it should replace, and the tool said "1 change(s)" (qwen4 wrote
    'new_text', 2026-12-04, and lost four passages of a guide one by one).
    Other keys may come along (a flow passes a model's suggestions with
    their 'reason'); without 'new' they are named, as the likely slip. One
    bad item changes nothing, so the text is never left half edited."""
    def problem(kind: str, number: int, item: Any, keys: tuple[str, ...], needed: str) -> str | None:
        shape = ("{'old': 'passage of the text', 'new': 'its replacement'} ('new': '' deletes the passage)"
                 if kind == "Edit" else "{'after': 'passage of the text', 'text': 'new passage'} "
                 "(no 'after': at the end)")
        if not isinstance(item, dict):
            return f"{kind} {number} is not an object: write it as {shape}."
        if needed not in item or not isinstance(item[needed], str):
            unknown = [key for key in item if key not in keys]
            also = (f" (it has {', '.join(repr(k) for k in unknown)}, which {kind.lower()}s do not know)"
                    if unknown else "")
            return f"{kind} {number} has no text for '{needed}'{also}: write it as {shape}."
        if kind == "Edit" and not str(item.get("old") or "").strip():
            return f"Edit {number} has no 'old' passage: write it as {shape}."
        return None

    found = [problem("Edit", n, item, EDIT_KEYS, "new") for n, item in enumerate(edits or [], 1)]
    found += [problem("Insertion", n, item, INSERTION_KEYS, "text") for n, item in enumerate(insertions or [], 1)]
    found = [message for message in found if message]
    if found:
        raise ValueError(" ".join(found) + " Nothing was changed.")


def _without_lead_in(text: str) -> str:
    """A model's answer without code fences and a short lead-in line ending
    in ':' ("Here is the revised text:")."""
    lines = (text or "").strip().splitlines()
    if lines and lines[0].rstrip().endswith(":") and len(lines[0]) < 120:
        lines = lines[1:]
    lines = [line for line in lines if not re.fullmatch(r"\s*```\w*\s*", line)]
    return "\n".join(lines).strip()


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="apply_text_edits",
    description=(
        "For flows: builds changes a model suggested into a text, by code, word for word (to change "
        "a file, use edit_text_file): replaces each 'old' passage with its 'new' "
        "one, and inserts each insertion's 'text' after its 'after' passage (empty 'after': at "
        "the end; a passage an edit replaced: after its new wording). Whitespace, line breaks, "
        "quotation marks and commas between words do not need to match exactly. Every edit needs "
        "'old' and 'new' ('new': '' deletes), every insertion 'text'; one without changes nothing. "
        "Returns the changed text and lists what was not found; the rest of the text stays as it was."
    ),
    data_note="{text, applied, not_found: [{kind: edit|insertion, find, new}]}",
)
def apply_text_edits(
    text: Annotated[str, Field(description="The text to change")],
    edits: Annotated[
        list[dict[str, Any]] | None,
        Field(description="Replacements, e.g. [{'old': 'exact passage of the text', 'new': 'its replacement'}]"),
    ] = None,
    insertions: Annotated[
        list[dict[str, Any]] | None,
        Field(description="New passages, e.g. [{'after': 'passage of the text', 'text': 'new sentence'}]"),
    ] = None,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    check_items(edits, insertions)
    result, applied, not_found = text or "", 0, []
    done: list[tuple[str, str]] = []
    for edit in edits or []:
        match = _find(result, edit.get("old"))
        if match:
            result = result[:match.start()] + str(edit.get("new") or "") + result[match.end():]
            applied += 1
            done.append((str(edit.get("old") or ""), str(edit.get("new") or "")))
        else:
            not_found.append({"kind": "edit", "find": edit.get("old") or "", "new": edit.get("new") or ""})
    for insertion in insertions or []:
        new = str(insertion.get("text") or "")
        after = insertion.get("after") or ""
        match = _find(result, after) if after.strip() else None
        if not match and after.strip():
            # Anchored on a passage an edit above replaced: after its new wording
            moved = next((n for o, n in done if _find(o, after) or _find(after, o)), None)
            match = _find(result, moved) if moved else None
        if match:
            result = result[:match.end()] + " " + new + result[match.end():]
            applied += 1
        elif not after.strip():
            result = result.rstrip() + "\n\n" + new
            applied += 1
        else:
            not_found.append({"kind": "insertion", "find": after, "new": new})

    if _json_output:
        return {"text": result, "applied": applied, "not_found": not_found}
    lines = [f"Applied {applied} change(s)."]
    lines += [f"Not found ({item['kind']}): {item['find']!r}" for item in not_found]
    return "\n".join(lines) + "\n\n" + result


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="compare_texts",
    description=(
        "Compares two versions of a text: the sentences that changed (before and after), the "
        "word counts, whether 'after' is longer than max_words, and which passages of 'keep' "
        "were in 'before' but are no longer in 'after' word for word, each with the most similar "
        "stretch of 'after', how alike it is (0-1) and whether only word endings changed (e.g. "
        "the tense). 'after' may be a model's "
        "answer: a short lead-in line ending in ':' and code fences are removed first."
    ),
    data_note=("{text (after, cleaned), words_before, words_after, over_limit, changed: [{before, after}], "
               "missing: [passages of keep], missing_details: [{passage, closest, similarity (0-1), only_endings "
               "(still there if word endings may differ, e.g. another tense)}]}"),
)
def compare_texts(
    before: Annotated[str, Field(description="The earlier version")],
    after: Annotated[str, Field(description="The new version")],
    keep: Annotated[
        list[str] | None,
        Field(description="Passages that must stay word for word (whitespace and quotation marks aside)"),
    ] = None,
    max_words: Annotated[int | None, Field(description="Highest word count allowed for 'after'")] = None,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    before = before or ""
    after = _without_lead_in(after)
    old, new = _sentences(before), _sentences(after)
    changed = [
        {"before": " ".join(old[a1:a2]) or "–", "after": " ".join(new[b1:b2]) or "–"}
        for op, a1, a2, b1, b2 in difflib.SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes()
        if op != "equal"
    ]
    # Only what was there before can go missing
    missing = [p for p in keep or [] if p and _find(before, p) and not _find(after, p)]
    details = []
    for passage in missing:
        closest, similarity = _closest(passage, after)
        # Still there when only word endings may differ: e.g. the tense
        details.append({"passage": passage, "closest": closest, "similarity": similarity,
                        "only_endings": bool(_find(after, passage, endings=True))})
    words_before, words_after = len(before.split()), len(after.split())
    over = bool(max_words) and words_after > int(max_words)

    if _json_output:
        return {"text": after, "words_before": words_before, "words_after": words_after,
                "over_limit": over, "changed": changed, "missing": missing, "missing_details": details}
    lines = [f"Words: {words_before} -> {words_after}" + (f" (more than {max_words})" if over else ""),
             f"Changed sentences: {len(changed)}"]
    lines += [f"- {c['before']}\n  -> {c['after']}" for c in changed]
    lines += [f"No longer in the text: {d['passage']!r} (closest: {d['closest']!r}, {d['similarity']:.0%} alike"
              + (", only word endings changed)" if d["only_endings"] else ")") for d in details]
    return "\n".join(lines)


def _parts_of(text: str, by: str) -> tuple[list[str], str]:
    if by == "sentence":
        return _sentences(text), "sentence"
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]
    # A PDF often has no blank lines: then each line is a part
    if by == "line" or (by == "auto" and len(paragraphs) < 3):
        return [line.strip() for line in (text or "").splitlines() if line.strip()], "line"
    return paragraphs, "paragraph"


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="split_text",
    description=(
        "Splits a text into numbered parts: paragraphs (blank lines), lines or sentences. 'auto' "
        "takes paragraphs, or lines when the text has fewer than three paragraphs (text from a "
        "PDF). A flow can then work on the parts one by one and put them together with merge_texts."
    ),
    data_note="{parts: [{nr, text, words}], by: paragraph|line|sentence, words}",
)
def split_text(
    text: Annotated[str, Field(description="The text to split")],
    by: Annotated[str, Field(description="'auto' (default), 'paragraph', 'line' or 'sentence'")] = "auto",
    _json_output: bool = False,
) -> str | dict[str, Any]:
    parts, used = _parts_of(text, by)
    records = [{"nr": nr, "text": part, "words": len(part.split())} for nr, part in enumerate(parts, 1)]
    if _json_output:
        return {"parts": records, "by": used, "words": sum(r["words"] for r in records)}
    return "\n".join(f"[{r['nr']}] {r['text']}" for r in records)


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="merge_texts",
    description=(
        "Puts parts together into one text, e.g. the answers of a loop that revised a text part by "
        "part: 'by' as split_text cut it (paragraphs: a blank line between, lines: a line break, "
        "sentences: a space). A model's lead-in line ending in ':' and code fences are removed from "
        "each part; an empty part takes its place from 'fallbacks' (e.g. the original, for a part "
        "not revised)."
    ),
    data_note="{text, words, from_fallback: [nr of the parts taken from fallbacks]}",
)
def merge_texts(
    parts: Annotated[list[Any], Field(description="The parts in order (text, or empty for none)")],
    fallbacks: Annotated[
        list[Any] | None, Field(description="Per part what to take when it is empty, e.g. the originals")
    ] = None,
    by: Annotated[str, Field(description="'paragraph' (default), 'line' or 'sentence', as split_text gave it")] = "paragraph",
    _json_output: bool = False,
) -> str | dict[str, Any]:
    texts, from_fallback = [], []
    for nr, part in enumerate(parts or [], 1):
        text = _without_lead_in(part) if isinstance(part, str) else ""
        if not text and fallbacks and nr <= len(fallbacks) and fallbacks[nr - 1]:
            text = str(fallbacks[nr - 1]).strip()
            from_fallback.append(nr)
        if text:
            texts.append(text)
    merged = {"line": "\n", "sentence": " "}.get(by, "\n\n").join(texts)
    if _json_output:
        return {"text": merged, "words": len(merged.split()), "from_fallback": from_fallback}
    return merged
