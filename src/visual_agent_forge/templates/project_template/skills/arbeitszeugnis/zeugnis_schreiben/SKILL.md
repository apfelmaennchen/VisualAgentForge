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
2. Die Formulierungen je Note stehen unten. Für einen ganzen Entwurf
   zusätzlich das vollständige Beispiel: `load_skill_resource`
   (skill_name `zeugnis_schreiben`, resource_path `references/beispiel.md`).
3. Alle Abschnitte auf **dieselbe** Zielnote schreiben; Endzeugnis in der
   Vergangenheit, Zwischenzeugnis im Präsens. Auch im Endzeugnis im
   Präsens: die Unternehmensdarstellung und Persönlichkeitsmerkmale.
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
- Absenken: mit der üblichen Formulierung der Zielnote aus der Tabelle
  (z. B. "stets zu unserer vollen Zufriedenheit" → "zu unserer vollen
  Zufriedenheit"), klar und sachlich; keine Codesätze, keine Auslassungen
  als Signal, nichts Unwahres.
- **Fehlende Bereiche** (z. B. Belastbarkeit, Führung, Verschwiegenheit)
  nie selbst ausformulieren: eine Eigenschaft, die im Zeugnis nicht steht,
  ist eine neue Tatsache. Nur als Lücke vorschlagen, z. B. "[… Satz zur
  Verschwiegenheit, falls zutreffend …]"; ausfüllen kann ihn nur, wer die
  Person kennt. Ausgenommen ist eine fehlende Schlussformel: sie bewertet
  nichts und darf in der Zielnote geschrieben werden.

## Formulierungen je Note

Signalwörter tragen die Note: je Stufe besser kommt "stets/jederzeit",
"vollste", "sehr", "äußerst" hinzu, je Stufe schlechter fällt eines weg.
Zwischenzeugnis: kein Bedauern; der Schluss für Note 2 lautet etwa "Wir
danken für die bisherige gute Zusammenarbeit und freuen uns auf die
weitere Zusammenarbeit".
In Teilbereichen (Engagement, Fachwissen, Belastbarkeit, Arbeitserfolg …)
heißt das: **Note 2 = die 1er-Fassung mit genau einer Steigerung weniger**
("stets sehr gute Ergebnisse" → "stets gute Ergebnisse"; "stets sehr
selbstständig" → "sehr selbstständig"), Note 3 = noch eine weniger. Die
Stufen je Bereich stehen in `zeugnis_leistung`; so liest die Prüfung den
Text auch wieder.

| Note | Gesamtformel | Teilbereiche (Beispiel Arbeitsweise) | Verhalten | Schluss |
|---|---|---|---|---|
| 1 | stets zu unserer vollsten Zufriedenheit | arbeitete stets äußerst sorgfältig und zuverlässig | stets sehr vorbildlich | bedauern sehr, danken für die stets ausgezeichnete Zusammenarbeit, wünschen weiterhin viel Erfolg und alles Gute |
| 2 | stets zu unserer vollen Zufriedenheit | arbeitete stets sorgfältig und zuverlässig | stets einwandfrei | bedauern, danken für die gute Zusammenarbeit, wünschen weiterhin viel Erfolg |
| 3 | zu unserer vollen Zufriedenheit | arbeitete sorgfältig und zuverlässig | einwandfrei | danken für die Zusammenarbeit, wünschen alles Gute |
| 4 | zu unserer Zufriedenheit | arbeitete ausreichend sorgfältig | gab zu keinen Beanstandungen Anlass | wünschen für die Zukunft alles Gute |
| 5 | im Großen und Ganzen zu unserer Zufriedenheit | arbeitete weitgehend sorgfältig | insgesamt angemessen | wünschen viel Glück |

## Grenzen

- Keine versteckten negativen Codes schreiben, auch nicht auf Wunsch: sie
  sind verboten (§ 109 Abs. 2 GewO) und angreifbar. Kritik sachlich und
  wahr formulieren.
- Keine unzulässigen Inhalte (Krankheit, Betriebsrat, Abmahnungen).
- Als PDF auf Briefpapier: mit dem Skill `typst_documents` (Vorlage
  `letter`), falls der Agent ihn hat.
