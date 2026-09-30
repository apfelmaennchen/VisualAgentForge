"""
Visual Agent Forge - Document Language
======================================
The language of a knowledge file, found with py3langid: 97 languages, a
small model shipped with the package (a few MB, no network, numpy only),
milliseconds per document. The embeddings cannot tell (their vectors carry
no language label), and asking a model per file would cost more than the
indexing itself; lingua-py is more exact on short texts, but we classify
whole documents and its wheels are 170 MB.

Agents see the language of their hits and of the knowledge base: the
keyword side of the search only finds words that are in the text, so a
question is best searched in each language of the documents.
"""

from __future__ import annotations

import threading
from typing import Any

SAMPLE_CHARS = 60_000  # enough to decide; long books are not read to the end
# Below these the classifier still names a language, but a guessed one
# (a table of numbers, a title): no language is better than a wrong one
MIN_LETTERS = 200
MIN_CONFIDENCE = 0.9

NAMES = {
    "de": "German", "en": "English", "fr": "French", "es": "Spanish", "it": "Italian", "nl": "Dutch",
    "pt": "Portuguese", "pl": "Polish", "cs": "Czech", "sk": "Slovak", "sv": "Swedish", "da": "Danish",
    "no": "Norwegian", "nb": "Norwegian", "fi": "Finnish", "hu": "Hungarian", "ro": "Romanian",
    "el": "Greek", "tr": "Turkish", "ru": "Russian", "uk": "Ukrainian", "bg": "Bulgarian", "hr": "Croatian",
    "sl": "Slovenian", "sr": "Serbian", "lt": "Lithuanian", "lv": "Latvian", "et": "Estonian",
    "ca": "Catalan", "ja": "Japanese", "zh": "Chinese", "ko": "Korean", "ar": "Arabic", "he": "Hebrew",
}

_identifier: Any = None
_lock = threading.Lock()


def _classifier() -> Any:
    """The model, loaded once (about a second) when first needed."""
    global _identifier
    with _lock:
        if _identifier is None:
            from py3langid.langid import MODEL_FILE, LanguageIdentifier

            _identifier = LanguageIdentifier.from_model_file(MODEL_FILE, norm_probs=True)
    return _identifier


def detect(text: str) -> str | None:
    """ISO 639-1 code of the text's language, or None if it is unclear
    (too little text, or no language clearly ahead)."""
    sample = text[:SAMPLE_CHARS]
    if sum(ch.isalpha() for ch in sample) < MIN_LETTERS:
        return None
    code, confidence = _classifier().classify(sample)
    return code if confidence >= MIN_CONFIDENCE else None


def summary(counts: dict[str, int]) -> str:
    """'German (12 files), English (3 files)', most files first."""
    return ", ".join(
        f"{NAMES.get(code, code)} ({count} file{'s' if count != 1 else ''})"
        for code, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    )
