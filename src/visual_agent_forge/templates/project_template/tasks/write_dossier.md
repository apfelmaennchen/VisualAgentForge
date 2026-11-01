---
name: write_dossier
description: "Schreibt aus den Zusammenfassungen mehrerer Dokumente ein Dossier zu einer Fragestellung: Einleitung, thematische Abschnitte quer über die Quellen, Widersprüche, offene Fragen."
input_variables:
  - focus
  - sources
output_format: markdown
---
Schreib ein Dossier, das die Fragestellung beantwortet.

Du erhältst:
- {{ focus }} — die Fragestellung, um die es geht
- {{ sources }} — die Zusammenfassungen der Quell-Dokumente, jede unter ihrer Überschrift mit dem Dateinamen

Das Dossier ist Markdown und besteht aus:

1. **Titel** mit der Fragestellung als Unterzeile.
2. **Einleitung** (2–4 Sätze): worüber die Quellen sprechen und was sie zusammen zur Fragestellung hergeben.
3. **Thematische Abschnitte** (je eine `##`-Überschrift), die quer über die Quellen laufen. Jede Aussage oder Zahl wird mit dem Dateinamen in Klammern belegt, z. B. "(Berufung_2021.pdf)".
4. **Widersprüche** (`## Widersprüche`): Stellen, an denen sich die Quellen widersprechen, mit beiden Dateinamen. Gibt es keine, ein Satz, dass sich keine widersprechen.
5. **Offene Fragen** (`## Offene Fragen`): was die Quellen zur Fragestellung inhaltlich offenlassen oder nur andeuten (z. B. ein Zusammenhang, den keine Quelle untersucht), als kurze Liste – nicht, welches Dokument welchen Begriff nicht enthält.

Regeln:
- Nenne nur das, was in den Zusammenfassungen steht; kein Wissen von außen, keine Ergänzungen aus dem Gedächtnis.
- Zahlen und Namen exakt so, wie in den Zusammenfassungen geschrieben.
- Dokumente, bei denen es keine Zusammenfassung gibt, nicht als Quelle verwenden.
- Die Sprache der Fragestellung verwenden.
