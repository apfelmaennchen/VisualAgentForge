---
name: Zeugnis – einen Satz bewerten
description: Gibt einem einzelnen Satz aus einem Arbeitszeugnis eine ganze Note; die Prüfung bewertet so Satz für Satz, der Testsatz-Flow misst damit gegen bekannte Noten.
input_variables:
  - satz
  - bereich
output_format: json
output_schema:
  type: object
  properties:
    note:
      type: integer
      enum: [1, 2, 3, 4, 5, 6]
      description: 1 (sehr gut) bis 6, eine ganze Note
    grund:
      type: string
      description: Ein Halbsatz, woran die Note hängt
  required: [note, grund]
---
{%- set verhalten = bereich in ['Verhalten', 'Verhalten extern', 'Schluss', 'Schlussformel', 'Wünsche', 'Ausscheiden'] %}
Lade den Skill `{{ 'zeugnis_verhalten' if verhalten else 'zeugnis_leistung' }}` und gib diesem
einen Satz aus einem Arbeitszeugnis (Bereich: {{ bereich }}) eine ganze Note
von 1 bis 6, nach den Tabellen und Regeln des Skills: die Note, deren
Signalwörter (stets, sehr, vollste …) der Satz alle hat. Nur dieser Satz zählt.
{%- if bereich == 'Ausscheiden' %}
Der Ausscheidensgrund hat keine Notenstufen: 2, wenn er günstig gelesen wird
(eigener Wunsch), 3 neutral (Befristung, betriebsbedingt), 4 eher ungünstig;
im Grund die übliche Lesart.
{%- endif %}

<satz>
{{ satz }}
</satz>
