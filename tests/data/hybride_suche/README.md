# Test set "Hybride Suche"

Four short German documents of rising complexity (a note, a travel policy,
a technical specification, a contract clause) with two questions each,
written to test the two sides of the hybrid search: exact strings and codes
for the full text, other words than the text for the meaning side.

Use it in a project:

1. Copy `knowledge/hybride_suche/` into the project's `knowledge/` folder
   and index it (best next to larger documents, so the search has
   something to confuse them with).
2. Add the questions of `knowledge_eval.yaml` to the project's
   `knowledge_eval.yaml` (or use the file as it is).
3. `vaf knowledge eval`: the meaning column for 1.2, 2.1, 3.2 and 4.1 is
   the interesting one.

`tests/test_knowledge_eval.py` indexes the set (without a model) and checks
that every expected passage is in the index and that the full-text side
finds the questions meant for it.
