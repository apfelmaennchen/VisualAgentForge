---
name: Zeugnis – Sätze zuordnen
description: Ordnet jeden nummerierten Satz eines Arbeitszeugnisses einem Bereich zu (Gesamtformel, Fachwissen, Verhalten …) oder "ohne Bewertung", ohne Noten und ohne Text zu schreiben; die Prüfung bewertet danach jeden Satz einzeln.
input_variables:
  - teile
output_format: json
output_schema:
  type: object
  properties:
    saetze:
      type: array
      items:
        type: object
        properties:
          nr: {type: integer}
          bereich:
            type: string
            enum: [ohne Bewertung, Gesamtformel, Engagement, Befähigung, Fachwissen, Weiterbildung, Arbeitsweise, Arbeitserfolg, Führung, Sonstiges, Verhalten, Ausscheiden, Schlussformel]
        required: [nr, bereich]
  required: [saetze]
---
Lade keinen Skill: alles Nötige steht hier. Ordne jeden nummerierten Satz
dieses Arbeitszeugnisses einem Bereich zu. Bewerte nichts, schreibe nichts um.

- ohne Bewertung: Überschrift, Name und Zeitraum, das Unternehmen, die Aufgaben (was die Person tat), Ort, Datum, Unterschrift
- Gesamtformel: die zusammenfassende Zufriedenheit ("zu unserer vollsten Zufriedenheit", "ordnungsgemäß bewältigt")
- Engagement: Motivation, Einsatz, Eigeninitiative
- Befähigung: Belastbarkeit, Auffassungsgabe, Denkvermögen, Flexibilität
- Fachwissen: Kenntnisse und wie sie eingesetzt wurden
- Weiterbildung: Schulungen, Lernbereitschaft
- Arbeitsweise: selbstständig, sorgfältig, zuverlässig, Tempo
- Arbeitserfolg: Qualität, Ergebnisse, Ziele
- Führung: Mitarbeitende geführt
- Sonstiges: ein anderes Urteil über Leistung oder Person (Ehrlichkeit, Verhandeln)
- Verhalten: gegenüber Vorgesetzten, Kollegen, Kunden, Geschäftspartnern
- Ausscheiden: warum und wann das Arbeitsverhältnis endet, Anlass eines Zwischenzeugnisses
- Schlussformel: Bedauern, Dank, Wünsche

Ein Satz mit zwei Bereichen bekommt den, den er vor allem beurteilt. Jede
Nummer genau einmal.

{% for t in teile %}
[{{ t.nr }}] {{ t.text }}
{%- endfor %}
