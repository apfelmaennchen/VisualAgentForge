---
name: Zeugnis – Leistung prüfen
description: Bewertet die Leistungssätze eines Arbeitszeugnisses (Gesamtformel und Teilbereiche) mit Zitat und Note.
input_variables:
  - zeugnis
output_format: json
output_schema:
  type: object
  properties:
    saetze:
      type: array
      description: Jeder Leistungssatz des Zeugnisses
      items:
        type: object
        properties:
          bereich:
            type: string
            enum: [Gesamtformel, Engagement, Fachwissen, Weiterbildung, Arbeitsweise, Belastbarkeit, Arbeitserfolg, Führung, Sonstiges]
          zitat:
            type: string
            description: Der entscheidende Wortlaut, wörtlich
          note:
            type: number
            description: 1 (sehr gut) bis 6; bei einer Spanne der Mittelwert, z. B. 2.5
          grund:
            type: string
            description: Ein Halbsatz, woran die Note hängt
        required: [bereich, zitat, note, grund]
    fehlend:
      type: array
      items: {type: string}
      description: Bereiche, die für diese Stelle zu erwarten wären und fehlen
    widersprueche:
      type: array
      items: {type: string}
  required: [saetze, fehlend, widersprueche]
---
Lade den Skill `zeugnis_leistung` und bewerte damit die **Leistung** in diesem
Arbeitszeugnis. Nur Leistungssätze; Verhalten und Schlussformel gehören nicht
dazu.

<zeugnis>
{{ zeugnis }}
</zeugnis>
