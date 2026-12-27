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

1. **In short:** 3 to 5 sentences. If the document says nothing on part
   of the focus, one sentence here says which part. A document that
   covers one piece of the focus (one model of several, one of the
   questions) is summarized for that piece, not set aside.
2. **Key points:** the 5 to 10 most important statements across all parts,
   each with the part it comes from in brackets.
3. **Open questions or gaps:** what the document leaves open or only hints
   at in what it covers (e.g. a result it does not explain), if anything;
   not again that it does not treat part of the focus.

Use only what the summaries say. Write in the language of the
summaries, also when this instruction and the focus are in another
language; the headings too.

{{ summaries }}
