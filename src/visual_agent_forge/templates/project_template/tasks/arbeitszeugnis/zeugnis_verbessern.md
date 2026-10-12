---
name: Zeugnis – Verbesserungen formulieren
description: Formuliert die Sätze eines Arbeitszeugnisses, die die Note senken, auf eine Zielnote um (alter → neuer Wortlaut).
input_variables:
  - zeugnis
  - befunde
  - zielnote
output_format: markdown
---
Lade den Skill `zeugnis_schreiben` und formuliere die Sätze dieses
Arbeitszeugnisses, die unter der **Zielnote {{ zielnote }}** liegen, auf diese
Note um. Für die Formulierungen lade danach `zeugnis_leistung` bzw.
`zeugnis_verhalten`.

Je Satz: **alter Wortlaut → neuer Wortlaut**, darunter ein Halbsatz, warum.
Fehlt etwas ganz (z. B. die Schlussformel), schlage einen Satz vor. Erfinde
keine Tatsachen: wo eine bessere Note konkrete Leistungen braucht, markiere
`[…]`.

Die Befunde der Prüfung (Note je Satz, 1 = sehr gut):
{% for satz in befunde.leistung %}
- {{ satz.bereich }}: „{{ satz.zitat }}“ – Note {{ satz.note }} ({{ satz.grund }})
{%- endfor %}
- Verhalten: „{{ befunde.verhalten.zitat }}“ – Note {{ befunde.verhalten.note }}
- Schlussformel: „{{ befunde.schlussformel.zitat or 'fehlt' }}“ – Note {{ befunde.schlussformel.note }}
{%- if befunde.fehlende_bereiche %}
- Es fehlt: {{ befunde.fehlende_bereiche | join(', ') }}
{%- endif %}
{%- for b in befunde.warnsignale or [] %}
- Warnsignal ({{ b.technik }}): „{{ b.zitat }}“ – {{ b.deutung }}
{%- endfor %}

<zeugnis>
{{ zeugnis }}
</zeugnis>
