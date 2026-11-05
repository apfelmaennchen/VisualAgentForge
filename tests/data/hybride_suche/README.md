# Test set "Hybride Suche"

Four short German documents of rising complexity (a note, a travel policy,
a technical specification, a contract clause) with two questions each,
written to test the two sides of the hybrid search: exact strings and codes
for the full text, other words than the text for the meaning side.

Use it in a project (from the root of VAF's source; replace `my-project`
with your project):

```bash
# 1. The documents into the project's knowledge folder, then index them
#    (best next to larger documents, so the search has something to
#    confuse them with)
cp -r tests/data/hybride_suche/knowledge/hybride_suche ~/VisualAgentForge/projects/my-project/knowledge/
uv run vaf knowledge reindex -p my-project

# 2. The questions straight from here (no copy needed)
uv run vaf knowledge eval -p my-project --file tests/data/hybride_suche/knowledge_eval.yaml
```

The meaning column for 1.2, 2.1, 3.2 and 4.1 is the interesting one. Runs
with this file are compared only with earlier runs of this file, not with
the project's own `knowledge_eval.yaml`.

`tests/test_knowledge_eval.py` indexes the set (without a model) and checks
that every expected passage is in the index and that the full-text side
finds the questions meant for it.
