"""
Visual Agent Forge - Document Language
======================================
The language of a knowledge file, found by counting its most frequent
small words (der/die/und, the/and/of, ...). No model is needed: over a
whole document these words decide reliably, and it takes microseconds.
The embeddings cannot tell (their vectors carry no language label), and
asking a model per file would cost more than the indexing itself.

Agents see the language of their hits and of the knowledge base: the
keyword side of the search only finds words that are in the text, so a
question is best searched in each language of the documents.
"""

from __future__ import annotations

import re
from collections import Counter

# Frequent function words; a word shared by several languages counts for each
STOPWORDS: dict[str, frozenset[str]] = {
    "de": frozenset("der die das und ist nicht mit sich des auf für ein eine einer dem den von zu im auch "
                    "als wird werden aus bei nach wurde sind oder über wie noch nur zum zur".split()),
    "en": frozenset("the and of to in is that for with as was on by are be this it from at an which were "
                    "not have has or but their they".split()),
    "fr": frozenset("le la les et des est un une du en que qui dans pour pas sur au avec ce sont par plus "
                    "aux ou été cette".split()),
    "es": frozenset("el la los las y de que en un una es por con para del se no al lo como más pero sus "
                    "fue este".split()),
    "it": frozenset("il di che e la per un una non sono del della con si da gli le al è nel alla anche "
                    "questo".split()),
    "nl": frozenset("de het een en van is dat op te in niet zijn voor met die er ook als bij werd naar "
                    "worden".split()),
}
NAMES = {"de": "German", "en": "English", "fr": "French", "es": "Spanish", "it": "Italian", "nl": "Dutch"}

SAMPLE_CHARS = 60_000  # enough to decide; long books are not read to the end
MIN_HITS = 20  # fewer function words: too little text to tell
_WORD = re.compile(r"[a-zäöüßàâçéèêëîïôûùÿñæœáíóúì]+")


def detect(text: str) -> str | None:
    """ISO code of the text's language (de, en, fr, es, it, nl) or None."""
    words = _WORD.findall(text[:SAMPLE_CHARS].lower())
    scores: Counter[str] = Counter()
    for word in words:
        for language, stopwords in STOPWORDS.items():
            if word in stopwords:
                scores[language] += 1
    if not scores:
        return None
    (best, count), *rest = scores.most_common(2) + [("", 0)]
    runner_up = rest[0][1]
    return best if count >= MIN_HITS and count >= 1.3 * runner_up else None


def summary(counts: dict[str, int]) -> str:
    """'German (12 files), English (3 files)', most files first."""
    return ", ".join(
        f"{NAMES.get(code, code)} ({count} file{'s' if count != 1 else ''})"
        for code, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    )
