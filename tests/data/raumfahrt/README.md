# Test set "Raumfahrt"

Three Wikipedia articles saved as Markdown (two German, one English) with
28 questions: plain ones with the text's words, hard ones in other words,
and cross-lingual ones (a German question whose answer is only in the
English text, and the other way round). Larger and harder than
`hybride_suche`, and the articles overlap (Voyager 1 is in two of them),
so the search has something to confuse.

Use it in a project (from the root of VAF's source; replace `rufus-viii`
with your project):

```bash
cp -r tests/data/raumfahrt/knowledge/raumfahrt ~/VisualAgentForge/projects/rufus-viii/knowledge/
uv run vaf knowledge reindex -p rufus-viii
uv run vaf knowledge eval -p rufus-viii --file tests/data/raumfahrt/knowledge_eval.yaml --rerank
```

The pages are web clippings (title, source URL, then the page as
Markdown, every link with its URL). The index keeps their text without
the URLs, which were about half of the characters.

`tests/test_knowledge_eval.py` indexes the set (without a model) and checks
that every expected passage is in the index, so the questions stay valid
when the cleanup or the chunking changes.

## Sources and license

The documents are the Wikipedia articles, as of 2026-10-03, under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); their
authors are listed in each article's history:

- [Apollo 11](https://de.wikipedia.org/wiki/Apollo_11) (German Wikipedia)
- [Voyager 1](https://de.wikipedia.org/wiki/Voyager_1) (German Wikipedia)
- [Pale Blue Dot](https://en.wikipedia.org/wiki/Pale_Blue_Dot) (English Wikipedia)

They are unchanged copies, kept here so the questions match the text they
were written for (the articles change; three questions of the first draft
asked about passages that are no longer there).
