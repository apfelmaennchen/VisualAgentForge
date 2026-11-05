# Test set "Raumfahrt"

Seven Wikipedia articles, four German and three English, with 68
questions: plain ones with the text's words, hard ones in other words, and
cross-lingual ones (a German question whose answer is only in an English
text, and the other way round). The articles overlap (Voyager 1, Hubble
and James Webb, Cassini and Enceladus), so the search has something to
confuse.

The articles were loaded with the Knowledge view's globe icon (`vaf
knowledge add <url>`), so they keep their headings and tables: every chunk
carries its section ("Apollo 11 > Flugverlauf > Auf dem Mond").

Use it in a project (from the root of VAF's source; replace `my-project`
with your project):

```bash
cp -r tests/data/raumfahrt/knowledge/raumfahrt ~/VisualAgentForge/projects/my-project/knowledge/
uv run vaf knowledge reindex -p my-project
uv run vaf knowledge eval -p my-project --file tests/data/raumfahrt/knowledge_eval.yaml --rerank
```

Remove earlier copies of the same articles from the project first (the
same text twice in the index distorts the places).

`tests/test_knowledge_eval.py` indexes the set (without a model) and checks
that every expected passage is in the index, so the questions stay valid
when the cleanup or the chunking changes.

## Sources and license

The documents are the Wikipedia articles, as of 2026-10-03, under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); their
authors are listed in each article's history:

- [Apollo 11](https://de.wikipedia.org/wiki/Apollo_11),
  [Voyager 1](https://de.wikipedia.org/wiki/Voyager_1),
  [James-Webb-Weltraumteleskop](https://de.wikipedia.org/wiki/James-Webb-Weltraumteleskop),
  [Hubble-Weltraumteleskop](https://de.wikipedia.org/wiki/Hubble-Weltraumteleskop)
  (German Wikipedia)
- [Pale Blue Dot](https://en.wikipedia.org/wiki/Pale_Blue_Dot),
  [Enceladus](https://en.wikipedia.org/wiki/Enceladus),
  [International Space Station](https://en.wikipedia.org/wiki/International_Space_Station)
  (English Wikipedia)

They are copies as VAF saved them (text, headings and tables; no images,
footnotes or link URLs), kept here so the questions match the text they
were written for: the articles change, and questions written for another
version ask about passages that are no longer there.
