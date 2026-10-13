---
name: Zeugnis – auf Zielnote anpassen
description: Bringt die Sätze eines Arbeitszeugnisses auf eine Zielnote, in beide Richtungen (anheben oder wahrheitsgemäß absenken), als alter → neuer Wortlaut.
input_variables:
  - zeugnis
  - befunde
  - zielnote
  - hinweise
output_format: markdown
---
Lade den Skill `zeugnis_schreiben` und bringe die Sätze dieses
Arbeitszeugnisses auf die **Zielnote {{ zielnote }}**. Das gilt in beide
Richtungen: ein Satz mit schlechterer Note wird angehoben, ein Satz mit
besserer Note wird sachlich und wahrheitsgemäß abgesenkt. Was die Liste
unten bei jedem Satz sagt, gilt; Sätze mit "unverändert" bleiben, wie sie
sind. Für die Formulierungen der Zielnote lade danach `zeugnis_leistung`
bzw. `zeugnis_verhalten`.

Je geänderter Satz: **alter Wortlaut → neuer Wortlaut**, darunter ein
Halbsatz, warum. Fehlt etwas ganz (z. B. die Schlussformel), schlage einen
Satz in der Zielnote vor. Erfinde keine Tatsachen: wo eine bessere Note
konkrete Leistungen braucht, markiere `[…]`.
{%- if hinweise %}

Hinweise der Person, die das Zeugnis bearbeitet (sie gehen vor, solange sie
den Grenzen des Skills nicht widersprechen):
{{ hinweise }}
{%- endif %}
{% set ziel = zielnote | float %}
{%- macro aufgabe(note) -%}
{%- if note is none or note == "" -%}prüfen
{%- elif note | float > ziel + 0.25 -%}anheben auf Note {{ zielnote }}
{%- elif note | float < ziel - 0.25 -%}absenken auf Note {{ zielnote }}
{%- else -%}unverändert
{%- endif -%}
{%- endmacro %}

Die Sätze mit ihrer Note aus der Prüfung (1 = sehr gut) und was zu tun ist:
{% for satz in befunde.leistung %}
- {{ satz.bereich }}: „{{ satz.zitat }}“ – Note {{ satz.note }} → {{ aufgabe(satz.note) }}
{%- endfor %}
- Verhalten: „{{ befunde.verhalten.zitat }}“ – Note {{ befunde.verhalten.note }} → {{ aufgabe(befunde.verhalten.note) }}
{%- if befunde.schlussformel.zitat %}
- Schlussformel: „{{ befunde.schlussformel.zitat }}“ – Note {{ befunde.schlussformel.note }} → {{ aufgabe(befunde.schlussformel.note) }}
{%- else %}
- Schlussformel: fehlt → einen Satz in Note {{ zielnote }} vorschlagen
{%- endif %}
{%- if befunde.fehlende_bereiche %}
- Es fehlt: {{ befunde.fehlende_bereiche | join(', ') }}
{%- endif %}
{%- for b in befunde.warnsignale or [] %}
- Warnsignal ({{ b.technik }}): „{{ b.zitat }}“ – {{ b.deutung }}
{%- endfor %}

<zeugnis>
{{ zeugnis }}
</zeugnis>
