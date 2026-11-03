---
name: Zeugnis – einen Abschnitt redigieren
description: Überarbeitet einen Abschnitt eines Arbeitszeugnisses nach den gewählten Aufträgen (Endzeugnis, Länge, Hinweise), ohne die Bewertung zu ändern. Die Rechtschreibung prüft ein eigener Schritt danach.
input_variables:
  - abschnitt
  - text
  - endzeugnis
  - zielnote
  - austritt
  - ziel_woerter
  - hinweise
  - geschuetzt
output_format: text
---
{%- set schluss = {
  "1": "Wir bedauern sein/ihr Ausscheiden sehr, danken für die stets ausgezeichnete Zusammenarbeit und wünschen für die berufliche und private Zukunft alles Gute und weiterhin viel Erfolg.",
  "2": "Wir bedauern sein/ihr Ausscheiden, danken für die gute Zusammenarbeit und wünschen weiterhin viel Erfolg.",
  "3": "Wir danken für die Zusammenarbeit und wünschen alles Gute.",
} %}
Lade keinen Skill: alles Nötige steht hier. Überarbeite diesen Abschnitt
eines Arbeitszeugnisses ({{ abschnitt }}) nach diesen Aufträgen, und nur nach
ihnen:
{%- if endzeugnis %}
{%- if abschnitt == "Unternehmen" %}
- Endzeugnis: die Unternehmensdarstellung bleibt im Präsens (die Firma besteht weiter); die Zeitform hier nicht ändern.
{%- else %}
- Endzeugnis: Tätigkeit, Leistung und Verhalten in die Vergangenheit ("ist tätig" → "war tätig", "erledigt" → "erledigte"). Im Präsens bleiben Persönlichkeitsmerkmale ("ist eine kontaktfreudige Persönlichkeit") und Sätze über das Unternehmen.
{%- endif %}
{%- if abschnitt == "Überschrift" %} Überschrift "Arbeitszeugnis".{% endif %}
{%- if abschnitt == "Einleitung" %} Zeitraum mit Enddatum; den Anlass des Zwischenzeugnisses streichen.{% endif %}
{%- if abschnitt == "Schluss" %}
- Schreibe den Schluss neu, in Note {{ zielnote }}, etwa: "{{ schluss.get(zielnote | string, schluss['3']) }}"
  Austritt: {{ austritt or "[…] (Datum und Grund fehlen)" }}.
{%- endif %}
{%- endif %}
{%- if ziel_woerter %}
- Kürze auf höchstens {{ ziel_woerter }} Wörter (jetzt {{ text.split() | length }}): zuerst Werbung, Geschichte und Aufzählungen; Hauptaufgaben bleiben.
{%- endif %}
{%- if hinweise %}
- Hinweise, soweit sie diesen Abschnitt betreffen: {{ hinweise }}
{%- endif %}
{%- set im_text = text.split() | join(' ') %}
{%- set schutz = (geschuetzt or []) | select | select('in', im_text) | list %}
{%- if schutz %}

Diese bewertenden Formulierungen bleiben wörtlich stehen (beim Endzeugnis nur die Zeitform anpassen):
{%- for satz in schutz %}
- „{{ satz }}“
{%- endfor %}
{%- endif %}

Keine neuen Tatsachen, keine neuen Bewertungen. Betrifft den Abschnitt kein
Auftrag, gib ihn unverändert zurück. Antworte nur mit dem Abschnitt.

<abschnitt>
{{ text }}
</abschnitt>
