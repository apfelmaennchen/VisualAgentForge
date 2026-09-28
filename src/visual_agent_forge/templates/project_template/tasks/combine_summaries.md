---
name: Combine summaries
description: One overview of a document from the summaries of its parts.
input_variables:
  - document
  - focus
  - summaries
---

Below are summaries of the parts of **{{ document }}**, in document order.
Write an overview of the whole document with a focus on {{ focus }}:

1. **In short:** 3 to 5 sentences.
2. **Key points:** the 5 to 10 most important statements across all parts,
   each with the part it comes from in brackets.
3. **Open questions or gaps:** what the parts leave unclear, if anything.

Use only what the summaries say.

{{ summaries }}
