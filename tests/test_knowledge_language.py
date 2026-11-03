"""The language of a knowledge file, from its most frequent small words."""

from visual_agent_forge.backend.services.knowledge.language import detect, summary

GERMAN = ("Der erste Aufenthalt auf der Mondoberfläche endete nach 2 Stunden und 31 Minuten. Außerdem wurden "
          "Bodenproben entnommen und 21,6 kg Gestein gesammelt. Die Landung war zeitkritisch, weil der Treibstoff "
          "nur noch für wenige Sekunden reichte. Armstrong steuerte die Fähre mit der Hand über ein Kraterfeld, "
          "das mit Felsen übersät war, und setzte sie in der Nähe des geplanten Landeplatzes auf. ") * 2
ENGLISH = ("The first stay on the lunar surface ended after two hours and 31 minutes. In addition, soil samples "
           "were taken and 21.6 kg of rock was collected. The landing was critical because the fuel was running "
           "out, and Armstrong flew the module by hand over a field of boulders that was not in the plan. ") * 2
FRENCH = ("Le premier séjour sur la surface de la Lune a duré deux heures et demie. Les astronautes ont collecté "
          "des échantillons de sol et des roches pour les scientifiques, et ils ont installé des instruments qui "
          "sont restés sur place pendant des années. ") * 2


POLISH = ("Pierwszy pobyt na powierzchni Księżyca zakończył się po dwóch godzinach i trzydziestu jednej "
          "minucie. Astronauci zebrali próbki gruntu i ponad dwadzieścia kilogramów skał, a lądowanie było "
          "trudne, ponieważ paliwa zostało niewiele. ") * 2


def test_languages_are_told_apart():
    assert detect(GERMAN) == "de" and detect(ENGLISH) == "en" and detect(FRENCH) == "fr"
    assert detect(POLISH) == "pl"  # beyond the few languages a word list would cover


def test_too_little_text_says_nothing():
    assert detect("Apollo 11, 1969") is None and detect("") is None
    assert detect("| 12 | 13 |\n| 14 | 15 |") is None
    assert detect("| Item | Price |\n| Pump | 120.5 |\n| Hose | 9.9 |\n" * 10) is None  # names and numbers


def test_a_german_text_with_english_quotes_stays_german():
    quoted = GERMAN + ' Armstrong sagte: "That\'s one small step for a man, one giant leap for mankind." ' + GERMAN
    assert detect(quoted) == "de"


def test_summary_names_the_languages_most_files_first():
    assert summary({"en": 1, "de": 12, "xx": 2, "pl": 2}) == \
        "German (12 files), Polish (2 files), xx (2 files), English (1 file)"
