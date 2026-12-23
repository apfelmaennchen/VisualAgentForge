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
- If the part holds nothing on the focus, say so in one line.
- Write in the language of the text below, also when this instruction
  and the focus are in another language. Keep names and quotes as they
  are.

The text:

{{ text }}
