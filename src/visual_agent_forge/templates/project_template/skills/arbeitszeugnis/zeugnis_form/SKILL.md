---
name: zeugnis_form
description: >-
  Checks the structure and form of a German Arbeitszeugnis as a short
  checklist: kind of reference, required parts, tense, date and
  signature, content that must not be in it. Load it to check form and
  completeness, or to lay out a new reference; the legal background
  (claims, deadlines, electronic form) is in references/recht.md.
version: "1.1.0"
tags: [hr, arbeitszeugnis]
---
# Aufbau und Form prüfen

Eine Checkliste, kein Rechtsgutachten: jeden Punkt einmal ansehen, Befund
notieren, weiter. Rechtsfragen (Anspruch, Fristen, elektronische Form,
Zeugnisarten im Detail) stehen in `references/recht.md`
(`load_skill_resource`); für die Prüfung sind sie nicht nötig.

## 1. Zeugnisart

- Überschrift "Zwischenzeugnis" oder Präsens mit Anlass ("auf Wunsch
  von …") → **Zwischenzeugnis**.
- Leistung und Verhalten bewertet → **qualifiziertes Zeugnis**; nur Art
  und Dauer der Tätigkeit → **einfaches Zeugnis**.
- Ausbildung mit Ziel und Kammer → **Ausbildungszeugnis**.
- Sonst **unklar**.

## 2. Teile (fehlt einer: Mangel)

1. Überschrift
2. Einleitung: Name, Zeitraum, Position (Geburtsdatum nur auf Wunsch)
3. Aufgaben: wichtigste zuerst, konkret, mit Verantwortung
4. Leistung mit **Gesamtformel**
5. Verhalten: Vorgesetzte, Kollegen, Kunden
6. Schluss: beim Endzeugnis Ausscheidensgrund, Dank, Wünsche; beim
   Zwischenzeugnis der Anlass und Dank
7. Ort, Datum, Name und Funktion der unterschreibenden Person

## 3. Form im Text

- Zeitform: Endzeugnis Vergangenheit, Zwischenzeugnis Gegenwart; ein
  Wechsel mitten im Text ist ein Mangel. Kein Mangel: die
  Unternehmensdarstellung und Persönlichkeitsmerkmale im Präsens, auch im
  Endzeugnis.
- Fließtext, keine Stichwortliste oder Notentabelle.
- Rechtschreib- und Grammatikfehler im Zeugnis selbst; bei OCR-Text
  Lesefehler **nicht** als Zeugnisfehler werten.
- Anrede einheitlich (Herr/Frau Name).

## 4. Gehört nicht hinein (ohne Wunsch der Person)

Gesundheit und längere Fehlzeiten, Partei, Weltanschauung, Straftaten
(außer nachgewiesen, mit Bezug zur Arbeit und von erheblichem Gewicht),
Schwangerschaft, Elternzeit (außer bei erheblicher Dauer), Behinderung,
Betriebsrats- und Gewerkschaftsarbeit, einmalige Vorfälle, Abmahnungen,
Kündigungsgrund des Arbeitgebers, Verdachtsmomente, Privatleben. Nur
nennen, was **wörtlich** im Text steht.

## 5. Am Original prüfen

Was der Text nicht zeigen kann, nicht erörtern, nur auflisten:
Firmenbriefkopf, eigenhändige Unterschrift (elektronisch nur mit
Einwilligung und qualifizierter elektronischer Signatur), keine Flecken
oder Korrekturen.
