---
name: Zeugnis – einen Satz bewerten
description: Gibt einem einzelnen Satz aus einem Arbeitszeugnis eine Note, für den Testsatz-Flow (Messung gegen bekannte Noten).
input_variables:
  - satz
  - bereich
output_format: json
output_schema:
  type: object
  properties:
    note:
      type: number
      description: 1 (sehr gut) bis 6
    grund:
      type: string
      description: Ein Halbsatz, woran die Note hängt
  required: [note, grund]
---
{%- set verhalten = bereich in ['Verhalten', 'Verhalten extern', 'Schluss', 'Wünsche'] %}
Lade den Skill `{{ 'zeugnis_verhalten' if verhalten else 'zeugnis_leistung' }}` und gib diesem
einen Satz aus einem Arbeitszeugnis (Bereich: {{ bereich }}) eine Note von 1
bis 6, nach den Tabellen und Regeln des Skills. Nur dieser Satz zählt.

<satz>
{{ satz }}
</satz>
