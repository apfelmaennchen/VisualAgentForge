---
name: Zeugnis – einen Satz auf die Zielnote bringen
description: Schreibt einen Satz eines Arbeitszeugnisses auf eine Zielnote um (anheben oder wahrheitsgemäß absenken), oder schreibt eine fehlende Schlussformel; ein Flow baut den neuen Satz ein.
input_variables:
  - satz
  - bereich
  - note
  - zielnote
  - aufgabe
  - hinweise
output_format: json
output_schema:
  type: object
  properties:
    neu:
      type: string
      description: Der ganze neue Satz
    grund:
      type: string
      description: Ein Halbsatz, was sich geändert hat
  required: [neu, grund]
---
Lade den Skill `zeugnis_schreiben`.
{%- if aufgabe == "ergänzen" %}
Diesem Arbeitszeugnis fehlt die Schlussformel ({{ bereich }}). Schreibe sie
in Note {{ zielnote }}, mit `[…]` für Angaben, die du nicht kennst (z. B.
den Grund des Ausscheidens).
{%- else %}
Bringe diesen einen Satz ({{ bereich }}, jetzt Note {{ note }}) auf Note
{{ zielnote }}: **{{ aufgabe }}**. Nimm die Formulierungen der Zielnote aus
dem Skill. Alles andere am Satz bleibt: Tatsachen, Namen, Zeitform,
Satzbau so weit wie möglich.
{%- if aufgabe == "anheben" %} Eine bessere Note braucht Tatsachen, die
sie tragen; fehlen sie, setze `[…]`.{% endif %}
{%- if aufgabe == "absenken" %} Sachlich und wahr, keine Codesätze, keine
Auslassungen als Signal.{% endif %}

<satz>
{{ satz }}
</satz>
{%- endif %}
{%- if hinweise %}

Hinweise, soweit sie diesen Satz betreffen: {{ hinweise }}
{%- endif %}

Keine neuen Eigenschaften oder Tatsachen. Antworte mit dem ganzen neuen Satz
(`neu`) und einem Halbsatz, was sich geändert hat (`grund`).
