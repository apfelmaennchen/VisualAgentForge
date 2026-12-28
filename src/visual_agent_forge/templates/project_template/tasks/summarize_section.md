---
name: Summarize a section
description: A compact summary of one part of a document (a flow reads the part and passes it in).
input_variables:
  - document
  - section
  - focus
  - text
---

Summarize this part of **{{ document }}** ({{ section }}), with a focus on
{{ focus }}.

- 3 to 8 bullet points with the essential statements, facts and numbers.
- The focus may ask for more than one part or one document holds (a
  comparison, several models or products, several questions): summarize
  what this part says on any piece of it, e.g. the rules for one model
  when the focus compares three. Only when the part touches no piece of
  the focus, answer with the single line: Nothing on the focus.
- Write in the language of the text below, also when this instruction
  and the focus are in another language. Keep names and quotes as they
  are.

The text:

{{ text }}
