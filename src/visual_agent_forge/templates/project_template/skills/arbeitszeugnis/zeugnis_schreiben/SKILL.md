---
name: zeugnis_schreiben
description: >-
  Writes a German Arbeitszeugnis or Zwischenzeugnis at a target grade from
  the facts the user gives, without inventing any, or brings existing
  sentences to a target grade in either direction. Load it to draft a
  reference or to rewrite sentences.
version: "1.0.0"
tags: [hr, arbeitszeugnis]
---
# Zeugnis schreiben oder anpassen

## Vorgehen

1. Fakten sammeln, höchstens ein paar Rückfragen: Name und Anrede,
   Zeitraum, Position und Abteilung, Hauptaufgaben (mit Zahlen: Team,
   Budget, Projekte), besondere Erfolge, Weiterbildungen, Führung,
   Ausscheidensgrund, Zielnote, End- oder Zwischenzeugnis.
2. Für die Formulierungen den Skill `zeugnis_leistung` (Leistung) und
   `zeugnis_verhalten` (Verhalten, Schluss) laden, für den Aufbau
   `zeugnis_form`. Das vollständige Beispiel: `load_skill_resource`
   (skill_name `zeugnis_schreiben`, resource_path `references/beispiel.md`).
3. Alle Abschnitte auf **dieselbe** Zielnote schreiben; Endzeugnis in der
   Vergangenheit, Zwischenzeugnis im Präsens.
4. **Nichts erfinden:** fehlt eine Tatsache (Aufgabe, Erfolg, Datum, Zahl),
   eine markierte Lücke `[…]` lassen. Eine Note besser als 3 braucht
   konkrete Leistungen, die sie tragen.
5. Zum Schluss den eigenen Entwurf wie ein Zeugnis prüfen und sagen, welche
   Note er je Abschnitt ergibt.

## Auf eine Zielnote anpassen

Für Arbeitnehmer wie Arbeitgeber: Sätze unter der Zielnote werden
angehoben, Sätze darüber **abgesenkt**, Sätze in der Zielnote bleiben.
Je geändertem Satz: **alter Wortlaut → neuer Wortlaut (Zielnote)**, mit
einem Halbsatz Begründung.

- Anheben: nur mit Tatsachen, die die bessere Note tragen; fehlen sie, `[…]`.
- Absenken: mit der üblichen Formulierung der Zielnote aus
  `zeugnis_leistung` / `zeugnis_verhalten` (z. B. "stets zu unserer vollen
  Zufriedenheit" → "zu unserer vollen Zufriedenheit"), klar und sachlich;
  keine Codesätze, keine Auslassungen als Signal, nichts Unwahres.

## Grenzen

- Keine versteckten negativen Codes schreiben, auch nicht auf Wunsch: sie
  sind verboten (§ 109 Abs. 2 GewO) und angreifbar. Kritik sachlich und
  wahr formulieren.
- Keine unzulässigen Inhalte (Krankheit, Betriebsrat, Abmahnungen).
- Als PDF auf Briefpapier: mit dem Skill `typst_documents` (Vorlage
  `letter`), falls der Agent ihn hat.
