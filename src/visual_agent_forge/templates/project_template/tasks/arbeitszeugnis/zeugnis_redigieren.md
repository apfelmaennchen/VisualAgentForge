---
name: Zeugnis – redigieren
description: Überarbeitet ein ganzes Arbeitszeugnis nach gewählten Aufträgen (Endzeugnis, Rechtschreibung und Form, Länge) und freien Hinweisen, ohne die Bewertung zu ändern.
input_variables:
  - zeugnis
  - geschuetzt
  - endzeugnis
  - zielnote
  - austritt
  - korrektur
  - max_woerter
  - hinweise
output_format: text
---
Lade den Skill `zeugnis_redaktion` und überarbeite dieses Arbeitszeugnis
nach diesen Aufträgen, und nur nach ihnen:
{% if endzeugnis %}
- Auf Endzeugnis umstellen, die Schlussformel neu in Note {{ zielnote }}.{% if austritt %} Angaben zum Austritt: {{ austritt }}{% else %} Zum Austritt gibt es keine Angaben: `[…]` setzen.{% endif %}
{%- endif %}
{%- if korrektur %}
- Rechtschreibung und Form korrigieren.
{%- endif %}
{%- if max_woerter %}
- Länge: höchstens {{ max_woerter | int }} Wörter (jetzt {{ zeugnis.split() | length }}).
{%- endif %}
{%- if hinweise %}
- Hinweise der Person, die das Zeugnis bearbeitet: {{ hinweise }}
{%- endif %}

Diese bewertenden Formulierungen bleiben wörtlich stehen (beim Endzeugnis
nur die Zeitform anpassen; die Schlussformel wird neu geschrieben):
{%- set im_text = zeugnis.split() | join(' ') %}
{% for satz in geschuetzt if satz and (satz.split() | join(' ')) in im_text %}
- „{{ satz }}“
{%- endfor %}

Antworte nur mit dem vollständigen überarbeiteten Zeugnis.

<zeugnis>
{{ zeugnis }}
</zeugnis>
