---
name: Zeugnis – Absätze gliedern
description: Ordnet jeden nummerierten Teil eines Arbeitszeugnisses seinem Abschnitt zu (Einleitung, Aufgaben, Leistung …), ohne Text zu schreiben; Grundlage für das abschnittsweise Redigieren.
input_variables:
  - teile
output_format: json
output_schema:
  type: object
  properties:
    abschnitte:
      type: array
      items:
        type: object
        properties:
          nr: {type: integer}
          abschnitt:
            type: string
            enum: [Überschrift, Einleitung, Unternehmen, Aufgaben, Leistung, Verhalten, Schluss, Ort und Datum, Sonstiges]
        required: [nr, abschnitt]
  required: [abschnitte]
---
Lade keinen Skill: alles Nötige steht hier. Ordne jeden nummerierten Teil
dieses Arbeitszeugnisses einem Abschnitt zu, in der üblichen Reihenfolge:

- Überschrift ("Arbeitszeugnis", "Zwischenzeugnis")
- Einleitung: Name, Zeitraum, Position
- Unternehmen: was die Firma tut
- Aufgaben: was die Person tat oder tut
- Leistung: Engagement, Fachwissen, Arbeitsweise, Erfolg, Führung, Gesamtformel
- Verhalten: gegenüber Vorgesetzten, Kollegen, Kunden
- Schluss: Anlass oder Ausscheiden, Dank, Bedauern, Wünsche
- Ort und Datum: auch Unterschrift, Name, Funktion

Ein Satz, der mitten im Satz umbricht, gehört zum Abschnitt davor. Jede
Nummer genau einmal; nichts umschreiben.

{% for t in teile %}
[{{ t.nr }}] {{ t.text }}
{%- endfor %}
