"""The grade of an Arbeitszeugnis's overall formula (Zufriedenheitsformel),
by rule instead of by a model (used by flows/arbeitszeugnis/).

The formula is a fixed phrase with six steps, so code reads it exactly and
the same every time: "stets" and "vollste" each lift it one grade above "zu
unserer Zufriedenheit" (4), a restriction ("meist", "im Großen und Ganzen")
makes it 5, "bemüht" 6. A sentence without the formula gives None, and the
flow keeps the model's grade.
"""

import re

_RESTRICTED = r"im großen und ganzen|insgesamt|meist|zum großen teil|größtenteils|in der regel|weitgehend"


def zeugnis_gesamtformel(satz):
    text = " ".join(str(satz or "").lower().split())
    if "bemüht" in text and "zufriedenheit" in text:
        return {"note": 6, "formel": "bemüht"}
    if "zufriedenheit" not in text:
        # "bewältigte seinen Aufgabenbereich ordnungsgemäß": 5 without the word
        return {"note": 5, "formel": "ordnungsgemäß"} if "ordnungsgemäß" in text and "aufgabe" in text else None
    if re.search(_RESTRICTED, text):
        return {"note": 5, "formel": "eingeschränkt"}
    stets = bool(re.search(r"\b(stets|immer|jederzeit)\b", text))
    if re.search(r"\b(vollste|vollsten|höchste|höchsten)\b", text):
        return {"note": 1 if stets else 2, "formel": "vollste"}
    if re.search(r"\b(volle|vollen)\b", text):
        return {"note": 2 if stets else 3, "formel": "volle"}
    return {"note": 3 if stets else 4, "formel": "Zufriedenheit"}
