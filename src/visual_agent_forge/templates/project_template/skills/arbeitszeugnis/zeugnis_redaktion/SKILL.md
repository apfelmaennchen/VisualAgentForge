---
name: zeugnis_redaktion
description: >-
  Edits a whole German Arbeitszeugnis without changing its grades: turns
  a Zwischenzeugnis into an Endzeugnis, fixes spelling and form, shortens
  it to a length, follows free notes (e.g. tighten the company
  description). Load it when a
  reference is to be revised as a whole.
version: "1.0.0"
tags: [hr, arbeitszeugnis]
---
# Zeugnis redigieren

Du überarbeitest den ganzen Text, aber **nur nach den Aufträgen**, die die
Aufgabe nennt. Die Bewertung steht schon fest.

## Die eine harte Regel

Die bewertenden Formulierungen, die die Aufgabe als geschützt nennt,
bleiben **wörtlich** stehen: keine Synonyme, kein "stets" mehr oder
weniger, keine Umstellung. Einzige Ausnahme ist die Zeitform beim Umstellen
auf ein Endzeugnis ("erledigt" → "erledigte"). Keine neuen Tatsachen, keine
neuen Bewertungen, keine Codesätze.

## Aufträge

**Auf Endzeugnis umstellen**
- Überschrift "Arbeitszeugnis" (statt "Zwischenzeugnis").
- Tätigkeit, Leistung und Verhalten in die Vergangenheit: "ist tätig" →
  "war tätig", "erledigt" → "erledigte", "verfügt über" → "verfügte über".
- Im Präsens bleiben die Unternehmensdarstellung ("Die Muster GmbH ist ein
  …", die Firma besteht weiter) und Persönlichkeitsmerkmale ("Sie ist eine
  kontaktfreudige Persönlichkeit").
- Den Anlass des Zwischenzeugnisses ("auf Wunsch von …", "wegen eines
  Wechsels …") streichen.
- Zeitraum mit Enddatum; Austrittsgrund nur mit den Angaben der Aufgabe
  (z. B. "verlässt uns zum 30. September 2026 auf eigenen Wunsch"). Fehlt
  eine Angabe: `[…]`.
- Die Schlussformel des Zwischenzeugnisses (Dank für die bisherige Arbeit,
  Freude auf die weitere) passt nicht mehr: sie wird **neu geschrieben, in
  der Zielnote der Aufgabe**, als einzige Ausnahme von der harten Regel.
  Note 1: "Wir bedauern sein/ihr Ausscheiden sehr, danken für die stets
  ausgezeichnete Zusammenarbeit und wünschen für die berufliche und private
  Zukunft alles Gute und weiterhin viel Erfolg." · 2: "Wir bedauern
  sein/ihr Ausscheiden, danken für die gute Zusammenarbeit und wünschen
  weiterhin viel Erfolg." · 3: "Wir danken für die Zusammenarbeit und
  wünschen alles Gute."

**Unternehmensdarstellung straffen** (wenn die Hinweise es verlangen)
- Höchstens ein bis zwei Sätze: Name, Branche, Größe. Werbung, Geschichte
  und Produktlisten streichen.

**Freie Hinweise** gelten wie ein Auftrag, solange sie der harten Regel
oben nicht widersprechen.

**Rechtschreibung und Form**
- Rechtschreib-, Grammatik- und Zeichensetzungsfehler beheben.
- Keine Anführungs-, Ausrufe- oder Fragezeichen im Fließtext.
- Einheitliche Anrede (Frau/Herr Name) und Datumsform (1. April 2019).
- Aufgaben: wichtigste zuerst; Sätze, nicht Stichworte, wo der Text sonst
  Sätze hat.

**Länge (maximale Wörter)**
- Zuerst die Unternehmensdarstellung kürzen, dann Nebenaufgaben am Ende der
  Aufgabenliste zusammenfassen, dann Wiederholungen streichen.
- Nie kürzen: geschützte Formulierungen, Zeitraum, Position, Hauptaufgaben,
  Schlussformel.

## Antwort

Nur das überarbeitete Zeugnis, vollständig, als reiner Text: keine
Einleitung, keine Erklärung, keine Code-Blöcke. Was du wegen fehlender
Angaben nicht ändern konntest, steht als `[…]` im Text.
