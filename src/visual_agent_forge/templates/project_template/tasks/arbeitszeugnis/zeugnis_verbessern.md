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

Die Befunde der Prüfung:

{{ befunde }}

<zeugnis>
{{ zeugnis }}
</zeugnis>
