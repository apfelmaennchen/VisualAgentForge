# Knowledge

**Put documents into the project's `knowledge/` folder, index them, and
agents find the passages they need with the `knowledge_search` tool:
contracts, price lists, manuals, your own notes.**

```text
knowledge/
├── contracts/2026/miller.pdf
├── pricing/price-list.xlsx
├── sales/pitch-2026.pptx
└── notes/meeting-2026-09.md
```

> *Agent:* `knowledge_search(query="payment terms Miller", sub_path="contracts")`
> → *"Payment terms: 30 days net"* (contracts/2026/miller.pdf, chunk 4)

## When to use it

- Documents agents should **look things up in** without you pasting them
  into the chat: a hundred contracts, a manual, last year's proposals.
- For a single file in one conversation, attach it in the chat instead
  (📎); the agent reads it directly. To keep it, click the book icon on
  the attached file: a copy goes into `knowledge/` and is indexed in the
  background (the file browser does the same for any work file). Search
  finds it once it is indexed; the chat that attached it does not wait.
- Or ask Trico: "take this page into Knowledge" (a URL, a PDF link, a
  file you attached). His tool `knowledge_add` does what the globe and
  book icons do, after you approve the call; a flow can use it too (with
  `approve: true` and a review step before it).
- **Where a file came from:** what came from a URL (a page through the
  globe icon or `knowledge_add`, a PDF link, `vaf knowledge add`) keeps
  its URL in the index. The file list and the chunk view show it as a
  link, every search hit names it (`Source:`, in a flow the field
  `source`), so a dossier can link its sources. A page saved as Markdown
  also names it in its first lines. The URL goes when the file is
  deleted; files added before 2026-12-30 have none
  (add them again from their URL to get it). `knowledge_list_files` lists
  the files of a folder with their URL and the day each was taken, for a
  list of sources.
- **A PDF behind a page URL** (`arxiv.org/pdf/2507.15917`, no `.pdf` at
  the end) is kept as the PDF it is (`2507.15917.pdf`), whether it comes
  through the globe icon, `knowledge_add` or *Collect sources*; another
  binary file there is refused with a hint to upload it.
- **Files of the same name from different sources** both stay: many
  publishers call their PDFs `article.pdf` or `fulltext.pdf`, and a page
  title like "Introduction" is common. A file from another URL (or one
  over a file that came from a URL) gets the URL's host in its name,
  `article (arxiv.org).pdf`, then `article (arxiv.org) 2.pdf`; the
  answer and the upload dialog name the file that stays. Replaced is only
  a file of the same source, or your own file without a URL by an upload
  of the same name (a new version).
- **Moving files** to another folder: the folder icon on a file's row in
  *Knowledge › Files*, then the folder; for several, tick them (or
  *Select all*) and *Move…* above the list. Each file's chunks, vectors
  and source URL go along, so it stays indexed and keeps its URL; nothing is embedded
  again. A file of the same name in the target folder is not replaced:
  that file stays and is named, the others move; nothing moves while an
  index update runs.
  Moved in the file manager instead, a file counts as deleted and new:
  it loses its URL and is indexed again. Trico sorts a folder for you
  with `knowledge_move` ("sort knowledge/ontology by subject"): he
  proposes sub-folders with their files from their first headings, you
  change the plan, then approve one move per sub-folder. *Synthesize
  documents* then writes one dossier per sub-folder, each from fewer
  overviews.
- **A file you downloaded yourself** (behind a login or a captcha): the
  upload dialog of *Knowledge › Files* has an optional field *Source URL*.
  Filled in, the URL goes with the next file you upload and is kept as its
  source, as for a download: search hits, dossiers and *Bibliography*
  name it, a placeholder for it ends. A URL that has another file already
  is refused (the same file name again replaces it, a newer version). The
  field is empty again after each file. In the chat: give Trico the file
  with its URL. Later, the pencil of the file row changes the URL (and
  the file's title, authors, year; see *Bibliography* below).
- **Sources that could not be loaded** (a publisher's PDF that only a
  browser gets, a 403, a page without text): *Collect sources* leaves a
  placeholder for each in its folder (`knowledge_add` with
  `placeholder_if_failed`). *Knowledge › Files* lists them above the
  files, orange "not loaded", with title, URL and error, and counts them
  in the folder selector ("2 not loaded"). Open the URL, download the file
  in your browser, and drop it into *Upload file*: it goes into that
  folder, is indexed and keeps the URL as its source, and the placeholder
  ends. The trash icon removes a placeholder you do not want. In the
  chat, give Trico the file with its URL (`knowledge_add` with `url`); a
  later load of the URL ends the placeholder too. `knowledge_list_files`
  lists them under `not_loaded`, *Bibliography* under "Not read", and a
  later *Collect sources* leaves their URLs out and names them in the
  review.
- A file added while an index update runs (a flow adding its sources one
  by one) is indexed right after that run: a run reads the folder's file
  list when it starts, so its folder gets one more run of its own. You do
  not need to press *Update index* for them.

The knowledge folder is part of the project, so it is versioned with git
like everything else (large binaries may belong into `.gitignore`).

## Walkthrough

1. Open **Knowledge** in the sidebar. The **Folder** selector in the top
   bar chooses the folder the list, the index buttons and the search work
   on; each folder shows its number of files and how many still need
   indexing. The icons in the selector: 🗑 deletes the selected folder with
   everything in it, ➕ creates a sub-folder, the upload icon adds files, the
   globe icon adds a web page, the
   index icon (magnifier) updates the index of the folder. ↻ right of the
   selector only reloads the view.
2. **Upload** (upload icon in the folder selector) adds files to the selected folder (a file with the same name
   is replaced, unless it came from a URL: then both stay) and updates the index afterwards. You can also copy files
   into the project's `knowledge/` folder directly. Indexed are **PDF
   (.pdf), texts (.docx, .odt), presentations (.pptx, .odp), spreadsheets
   (.xlsx, .xls, .ods, .csv), web pages (.html, .htm), e-books (.epub),
   Markdown and text (.md, .txt)**, Microsoft Office and OpenDocument alike; PDF pages without a text layer (scans) are read with
   OCR, page by page. Old Word and PowerPoint files (.doc, .ppt) are not: save them as
   .docx or .pptx. Sub-folders help to search narrowly.
   **A web page** (globe icon in the folder selector, or
   `vaf knowledge add <url>`): VAF loads it and keeps it as a Markdown file
   with its headings, so every chunk knows its section ("Apollo 11 ›
   Erster Ausstieg"), then indexes it. From the top level it goes into
   `knowledge/web/`, otherwise into the selected folder. A URL that is in
   the knowledge base already (also with a trailing slash, a `#…` part or
   after a redirect) is refused with the name of its file: a second copy
   made every search hit it twice. To take a newer version, delete the
   file first. **Wikipedia** articles come from Wikipedia's
   API with their tables and the infobox (where an article's key data
   stand), without footnotes, the references list, navigation boxes,
   images and link URLs; the file names the source and the license (CC
   BY-SA 4.0). **Other pages**: their main text without menus and footers,
   with headings and tables, as `scrape_website` reads pages. Only public
   addresses are loaded (as for the web tools), and a page built only by
   JavaScript has no text to keep. Better than pages saved with a reader
   service, which may lose the headings: such a page is cut by length
   alone.
3. The *Files* list shows every file of the selected folder with its
   status; 🗑 on a row deletes the file and takes it out of the index at
   once:

   | Status | Meaning |
   |---|---|
   | indexed | In the index, unchanged since |
   | queued | A rebuild is running and has not reached the file yet |
   | changed | The file changed after it was indexed, or VAF now cuts files differently (another chunk setting, a new cleanup rule) |
   | not indexed | New, not in the index yet |
   | failed | Indexing failed (the error is shown); retried on the next update |
   | not supported | Another file type; ignored |
   | link outside | A link to a file outside `knowledge/`: not indexed, like no tool reads past the project's folders; copy the file in instead (a link to another file inside `knowledge/` is fine; a linked folder is not entered) |
   | file deleted | Still in the index, but the file is gone |

4. **Update index** (magnifier icon in the folder selector) indexes new and changed files of the folder and removes
   deleted ones from the index; unchanged files are skipped. A bar shows
   the progress; you can leave the page meanwhile. **Rebuild** (construction icon left of the folder selector) indexes
   every file of `knowledge/` again, whichever folder is selected. After changing the embeddings model an
   update of all folders does that by itself (the index records its model); an update of one folder cannot
   start a new index: a changed file in it fails with the hint to rebuild, and so does the search.
   A changed chunk setting or cleanup needs no rebuild: every file records how it was cut, so files cut otherwise
   show as *changed* and the next update indexes them again.
5. Click a file: the inspector column shows its **chunks**, the pieces the
   search returns, with their heading path and approximate size.
6. **Search** runs the same search the agents' tool runs, in the selected
   folder. Each hit shows its score and why it was found: its rank by
   *meaning* (embeddings) and by *keywords* (full text). A hit found only by
   keywords, or only by meaning, tells you what to change — a better
   question, a narrower folder, or a document with clearer headings.
   **Rerank** (experimental) reorders the best 10 candidates (`VAF_RERANK_CANDIDATES`); each hit
   then shows its score and its place before ("was #7"), and the line
   above the hits how long it took. Two ways to choose from:
   - *Rerank: model*: the chat model (`VAF_RERANK_MODEL`, else the default
     model) scores each candidate 0–10 (of a long chunk it reads the part
     with most of the question's words).
   - *Rerank: decision*: System One, the model of
     [decision steps](flows.md#decisions-decision) (`VAF_DECISION_MODEL`),
     answers "does this passage answer the question?" per candidate in one
     call; the score is the probability of yes (9.4 = 94 %).
   - *Rerank: reranker*: a reranking model (`VAF_RERANKER_MODEL`: a
     Qwen3-Reranker GGUF pulled into Ollama, or a small chat model such as
     `gemma4:e2b`) answers yes or no per candidate; the score is the
     probability of its "yes" (Ollama's token log-probabilities). It writes
     one token per candidate instead of a JSON with all scores, and the
     calls run side by side, so it is far faster than *Rerank: model*;
     `vaf knowledge eval --reranker` shows quality and seconds side by
     side. Measured on the Raumfahrt set (2026-11-16, 10 candidates, search
     alone 38/68 on place 1 and 58/68 in the top 5): Qwen3-Reranker 4B
     49/68 and 65/68 in 2.4 s a question, `gemma4:e2b` 46-47/68 and 64/68
     in 0.5 s, Qwen3-Reranker 0.6B 45/68 and 65/68 in 0.6 s (more in the
     [model benchmarks](../reference/model_benchmarks.md#reranking-the-knowledge-search-2026-11-16)).
     `gemma4:e2b` is as good as the small reranker and many have it
     already; gemma4:26b with *Rerank: model* reached 53/68 at up to 8 s.
     A cloud model does not work here: Ollama's cloud returns no
     log-probabilities, so no passage gets a score; the reranking then
     fails with that reason (the view and `vaf knowledge eval` show it, an
     agent's search keeps its order and the log says why).
     `VAF_RERANK_CANDIDATES` (10)
     sets how many hits any reranking reads.

   Compare the same question both ways and without; `vaf knowledge eval
   --rerank --rerank-decision` measures both on your questions.
   The agents' `knowledge_search` reranks too when `VAF_KNOWLEDGE_RERANK`
   says so (`model`, `decision` or `reranker`; default `off`), which also presets the
   view's choice. It costs a model call per search (seconds; an agent may
   search several times per answer) and put the most answers on place 1 in
   the test sets (Raumfahrt 53/68 instead of 36/68, 66/68 in the top 5). If the reranking
   model fails, the agent still gets the search's order.

   *Rerank: decision* measured on the Raumfahrt set (2026-11-16, search
   alone 38/68 on place 1): `d3:4b` 54/68 in 2.2 s a question, `nimble`
   53/68 in 4.7 s, `d3:2b` 51/68 in 0.9 s: more on place 1 than any
   dedicated reranker. If a System One model is pulled for decision steps
   anyway, it is the reranking to take
   ([model benchmarks](../reference/model_benchmarks.md#reranking-the-knowledge-search-2026-11-16)).

A flow can start for every document once it is indexed (summarize it,
sort it into a register): a [knowledge trigger](triggers.md#a-knowledge-folder).

From a terminal: `vaf knowledge reindex [--folder F] [--force]`, see
[the CLI](../reference/cli.md).

**Sources in the chat.** Under an answer that drew on the knowledge base,
*Sources* shows one chip per file (the tooltip names the sections). A
click opens the file's chunks in the inspector, the one the agent read
marked. Counted is what the agent read (the text around a hit, a range of
chunks); if it only searched, the files its search found. A sub-agent's
reading counts too: `run_sub_agent` ends its answer with the knowledge
the sub-agent used, so when Trico hands a question to
`vaf_knowledge_analyzer`, the sources appear under Trico's answer (and he can
name them).

**Which files a folder holds.** `vaf_knowledge_analyzer` lists a folder's
files with `list_files` (`knowledge/sources`: names, sizes, dates); the
search only finds the files that match a question. To tidy a folder, ask
for the list and which files look off-topic; delete them yourself with 🗑
in *Knowledge* (no agent deletes files).

## How it works

- **Converting:** PDFs become Markdown with
  [pymupdf4llm](https://github.com/pymupdf/pymupdf4llm): headings are
  recognized by their font size (so a book's chunks carry their chapter,
  e.g. "Chapter 3 › Dictionaries") and ruled tables become Markdown tables.
  A scanned page with a text layer (a library's digitized article: the
  scan as an image, its OCR text over it) gives that layer as plain text,
  since pymupdf4llm leaves out text on an image; a page without one is
  read with local OCR, also within a PDF of text pages. Word, PowerPoint,
  Excel, CSV, web pages and e-books become Markdown with
  [markitdown](https://github.com/microsoft/markitdown): Word headings stay
  headings; a slide becomes its title as heading, its text and its speaker
  notes, its number in the heading ("Roadmap (slide 3)"); every sheet of a workbook a heading with its
  table (so its chunks carry the sheet name); a web page its text without
  scripts; an e-book its chapters. OpenDocument files (LibreOffice) are
  read the same way with odfpy: text with its headings, lists and tables,
  every spreadsheet sheet a heading with its table (empty rows and columns
  left out), every slide its title with the slide number, its text and
  notes. Markdown and text files are read as they are.
  Large data tables (thousands of rows) are better read with the
  spreadsheet tools, which count and filter exactly.
- **Cleaning:** what the search should not see goes before chunking. Links
  become their text, with or without a title, and images their
  description (a Wikipedia article printed to PDF was 29 % link URLs, the
  same article saved as Markdown about half), footnote marks like [25] and underline or strike markup go. In
  PDFs, running headers and footers (a line at the top or bottom of at
  least half the pages: date, URL, "page 3/10") go, and a line that is only
  bold text becomes a heading, so articles whose headings are bold keep
  their sections. Markdown files are cleaned like the converted
  formats (links, images, footnote marks); text files stay as they are.
  The files themselves never change: the index holds the cleaned text, so
  a URL in your notes is not found by the knowledge search; an agent reads
  the file for it.
  After an update of VAF that changes the cleanup, the next index update
  takes the documents indexed before again.
- **Chunking:** a Markdown-aware chunker splits it at headings, tables and
  paragraphs into pieces of about `VAF_DEFAULT_CHUNK_TOKENS` tokens (260,
  never more than `VAF_DEFAULT_CHUNK_MAX_TOKENS`, 320; smaller chunks keep
  one topic per vector, so a fact is also found by meaning) and keeps the
  heading path of each piece ("Contract › Payment"). A table too large
  for one chunk is split into pieces that each repeat its header row;
  another block too large for one chunk (a long quote, a long list) is cut
  into pieces that fill chunks with the text before and after it.
  Chunks do not overlap: `VAF_DEFAULT_CHUNK_OVERLAP_TOKENS` (default 0)
  lets a chunk that ends only because it is full hand its last sentences
  to the next, but on the Wikipedia test set (no headings) 80 tokens made
  23 % more chunks and the search worse (26 → 23 of 28 in the top 5): the
  repeated sentences crowd out the answer. Headings help more: add web
  pages with the globe icon, which keeps them.
  Sizes are estimated from the text length (about 4 characters per
  token), not counted with a tokenizer: that would be a download from
  Hugging Face, and indexing needs no network, only Ollama. The chunks
  stay far below what the embeddings model accepts; dense text (numbers,
  code) just gives somewhat larger chunks. After each indexing run the
  log shows the real average from the model ("Ø … tokens per chunk,
  … characters per token").
- **Embedding:** every chunk gets a vector from
  `VAF_DEFAULT_EMBEDDINGS_MODEL` (Ollama, `qwen3-embedding:4b`), a file's
  chunks in batches. If that fails, the file keeps its old chunks. This is
  where indexing spends most of its time: the log line of each file shows
  "converting … s, embedding … s". For large collections a smaller model
  is much faster, e.g. `qwen3-embedding:0.6b`.
- **Storing:** vectors are stored as int8 (a quarter of the space), each
  scaled to its own largest value, and compared by cosine distance. The
  index records which model built it, with its vector size: vectors of
  two models cannot be compared. After changing the model the next update
  of all folders (or `vaf knowledge reindex`) indexes every file again,
  since 2026-12-10 without being asked (before, every file counted as
  unchanged and only the search said "built with …"); a file updated in
  one folder alone, or a search, says to rebuild instead of mixing vectors.
- **Languages:** indexing notes each file's language with
  [py3langid](https://github.com/adbar/py3langid) (97 languages, a small
  model shipped with VAF, milliseconds per file); a file with too little
  text to tell (a table of numbers) gets none. The meaning side of the
  search works across languages (the embeddings model is multilingual),
  the keyword side only finds words that are in the text. So a hit names
  its document's language, and with documents in several languages
  `knowledge_search` and `knowledge_list_structure` say which; agents
  then put the question in each of them into `alternatives` (e.g. query
  "EVA duration", alternatives "Dauer Außeneinsatz"). All phrasings are
  searched and their hits combined by rank (up to four per call). Files
  indexed before get their language with the next **Rebuild**.
- **Searching** combines two rankings with Reciprocal Rank Fusion: the
  nearest vectors to the question (meaning) and a full-text search for its
  significant words (keywords, BM25). A folder (`sub_path`) narrows both
  before ranking; `sub_path` may also name one indexed file, then only its
  chunks are searched (the dossier check looks a quote up in the file it
  is cited for). Fusion counts ranks, not scores, so full-text hits below
  a fifth of the best hit's BM25 score are left out: chunks of a novel that
  merely share "wurden" and "Erde" with the question would otherwise push
  out the one chunk that contains the rare word asked for ("Bodenproben").
  A place counts 1/(5 + place) and the keyword side half
  (`VAF_KNOWLEDGE_RRF_K`, `VAF_KNOWLEDGE_KEYWORD_WEIGHT`), measured on the
  test sets; see *Weighting the two sides* below.
- **The keyword side** searches substrings (trigrams) of the question's
  words of three or more letters, so a word also finds the **compounds**
  ending in it: "Proben" finds "Bodenproben", "Gestein" "Mondgestein",
  "probe" "Proben". Shorter words ("kg", "11") are left to the meaning
  side. A word index (whole words and word beginnings) came before: it
  missed compounds, and "apollo*" matched every chunk of the Apollo
  document and crowded out the answer.
- **The meaning side** embeds the question with the instruction the
  embeddings model was trained with for search queries (Qwen3-Embedding:
  "Instruct: … Query: …"; also mxbai-embed-large and
  snowflake-arctic-embed); documents are embedded as they are.
- Agents use six tools, each for one purpose: `knowledge_list_structure`
  (folders), `knowledge_list_files` (the files with their URL, retrieval
  date, language, first heading and status: a list of sources),
  `knowledge_search` (where is something), `knowledge_fetch_context_window`
  (the text around a hit; 0/0 for the chunk alone), `knowledge_file_outline`
  (a file's sections with their chunk ranges, and reading portions,
  `windows`, of at most `max_chunks` chunks, default 50) and `knowledge_fetch_chunks` (a section or window in
  one call),
  see the [tool reference](../reference/tools.md). The example flow
  *Summarize a document* reads a file part by part with them, without a
  model deciding what to read; *Synthesize documents* runs it for every
  document of a folder and writes a dossier on one question; both have
  *Chunks per part* (`portion`, default 18, about 4,700 tokens): how much
  one model call reads. Smaller parts give closer summaries and more
  calls; part, prompt and answer must fit the summarizer's context. A
  book's part summaries can outgrow it too: more than four parts' worth
  are combined in groups first, then into the overview.
  *Collect sources* fills such a folder from the web: search (with
  *Also scholarly papers* in OpenAlex too), read, rate, your choice,
  `knowledge_add`; URLs the knowledge base holds already are left out. *Bibliography* lists the documents of a
  folder as sources: an agent without tools takes authors, year, title,
  where it appeared and DOI from each document's first chunks (*Chunks read
  per document*, default 3), the URL and the day come from the index; a
  field the text does not give stays empty, files not indexed are named.
  Before the list it checks the folder, without a model: **duplicates**
  (the same DOI, arXiv number, also v1 beside v2 or `a_2406.08223v2.pdf`
  beside `2406.08223v2.pdf`, URL or title), documents **not identified**
  (no title in the text, or neither authors, year nor URL), a **title that
  does not fit the file name** (`The_Basic_Formal_Ontology_BFO.pdf` whose
  first page is another paper's) and documents **not read**. If it finds
  any, a review lists them with their reasons; the duplicates to drop are
  ticked (of each group the file with a URL, then more chunks, stays), the
  rest is yours to decide. The ticked files are deleted with their index
  entries and URLs (tool `knowledge_delete`, which no agent has); the list
  marks the kept ones with ⚠ and names the deleted under *Removed*. The
  kept ones are also marked **needs attention** in *Knowledge › Files*
  (tool `knowledge_metadata`): there the file's chunks are on the right,
  the pencil opens its metadata. What the model read from every file is
  kept too: the row shows "auto: title · authors · year", the dialog
  starts from it, the next run reads the file again and updates it. A PDF and the web page of one paper under
  different titles are not found.
  **Metadata a person checked** is taken as it is: the pencil (✎) of a
  file row in *Knowledge › Files* opens title, authors, year, kind,
  where it appeared, DOI and URL beside the file's chunks (the title is
  usually in the first ones). Saved, the row shows "✎ title · authors ·
  year", the mark ends, and the next *Bibliography* takes these fields
  without a model reading the file and checks it only for duplicates.
  *Fine as it is* ends a mark without saving anything; "N need attention"
  above the list shows only the marked files. `knowledge_list_files`
  gives the saved data to agents as `checked`, the mark as `attention`.
  With *Also as BibTeX* it also saves the entries as
  `bibliography-<folder>.bib` in the run's work folder (written by code:
  `@article`, `@book`, `@online` with URL and day, ...; keys like
  `euzenat2012ontology`; a kept file's reasons in `note`). Typst reads it
  directly (`#bibliography("bibliography-ontology.bib")`, cite with
  `@euzenat2012ontology`), as do LaTeX, Pandoc and Zotero.

Settings: [configuration](../reference/configuration.md#app-settings).

## Measuring the search

What the defaults reach on the two test sets that come with VAF's source
(`tests/data/`), measured with `qwen3-embedding:4b`, chunks of about 260
tokens and `gemma4:26b` for reranking:

| Test set | Hybrid search, top 5 | Top 1 | Meaning side alone, top 1 | With reranking, top 1 |
|---|---|---|---|---|
| *Hybride Suche*: 4 short German documents, 8 questions, half made for the keyword side (codes, passwords) | 8 / 8 | 6 / 8 | 7 / 8 | 8 / 8 |
| *Raumfahrt*: 7 Wikipedia articles (German, English) loaded with their headings, 68 questions, many in other words or the other language | 58 / 68 | 36 / 68 | 38 / 68 | 53 / 68, 66 in the top 5 |

What was learned on the way, and kept: smaller chunks (one topic per
vector) and indexes without URLs helped; overlapping chunks made it worse
and are off. Headings help the meaning side and the reranking most. The
fusion counts a side's first place much more than a chunk both sides find
lower down (k 5, keywords at half weight). The meaning side alone has a
little more on the Raumfahrt set, but misses the codes and numbers the
keyword side finds (the Hybride Suche set).

Trying one question by hand tells little: a change that helps it can hurt
ten others. `vaf knowledge eval` asks a list of questions whose answer you
know and counts where the right chunk lands, so chunk size, embeddings
model or reranking are compared on numbers.

1. `vaf knowledge eval --init` creates `knowledge_eval.yaml` in the
   project folder. Put your questions in it:

   ```yaml
   questions:
     - question: Wie viele Kilo Proben brachte Apollo 11 mit?
       expect: 21,6 kg Gestein      # a few words of the answer, as in the text
       file: Apollo 11 - Wikipedia.pdf   # optional
       alternatives: [Apollo 11 Gestein Menge]   # optional, as an agent adds them
     - question: Wie hießen die drei Besatzungsmitglieder?
       expect: [Armstrong, Aldrin, Collins]   # several pieces, maybe in several chunks
   ```

   The right chunk is the one containing `expect` (case, spaces, line
   breaks and Markdown markup do not matter: in a web page saved as
   Markdown, `5 kg Hydrazin` finds `5 kg [Hydrazin](https://…)`). Write it as the document does, not as an answer would:
   "2 Stunden und 31 Minuten", not "2 Stunden 31 Minuten". An answer made
   of several passages is a list; each piece is looked for on its own, and
   the question's place is how far down one reads to have them all. Keep it to a few words, so that a rebuild with another
   chunk size does not cut it in two. 20–30 real questions over several
   documents tell more than many easy ones; the interesting ones use other
   words than the text ("Kilo Proben" for "kg Gestein").
2. `vaf knowledge eval` (with `--rerank` / `--rerank-decision` also the
   reranking by the chat model / by System One, a model call per question) prints per question:

   ```
        search  meaning keywords  question
             2       14        6  Wie viele Kilo Proben brachte Apollo 11 mit?
   ```

   - **search:** the place in the hybrid search as the Knowledge view and
     the agents run it (– = not among the first 20);
   - **meaning / keywords:** the place on each side alone, so you see
     which side finds it;
   - **rerank:** the place after reranking.

   Then top 1, top 5 and MRR (the mean of 1/place, 1.0 = always first) per
   column. A question whose `expect` is in no chunk is flagged and not
   counted, with the closest passage of the documents and its file (found
   by the answer's words and the question's), so you can copy their
   wording (or the document was converted badly).

   This measures **finding** the passages, what an agent can only build
   on. Whether a model then answers right from them, especially from
   several chunks, is a second question (an answer evaluation, not built
   yet).
   A questions file elsewhere works too: `--file path/to/questions.yaml`,
   e.g. the test sets in VAF's source (`tests/data/hybride_suche/`: four
   short documents; `tests/data/raumfahrt/`: seven Wikipedia articles, 68 questions,
   German, English and cross-lingual questions; each with a README):
   copy its documents into the project's `knowledge/` and index them, then
   `vaf knowledge eval --file tests/data/hybride_suche/knowledge_eval.yaml`.
3. Each run is kept in `.forge/evals/knowledge/` with what it ran with
   (embeddings model, number and size of chunks, chunk setting). The next
   run is compared with it: the change of top 5, top 1 and MRR, what in
   the setup changed, and every question that moved.

So: run it, change one thing (e.g. `VAF_DEFAULT_CHUNK_TOKENS`, then
**Update index** or `vaf knowledge reindex`), run it again. The setup line
names the setting the index was made with; if it is not the current one,
the eval says so (the index was not updated yet).

**Weighting the two sides.** A place counts 1/(k + place), k = 5
(`VAF_KNOWLEDGE_RRF_K`), and the keyword side counts half
(`VAF_KNOWLEDGE_KEYWORD_WEIGHT` = 0.5): a side's clear first wins over a
chunk both sides find lower down, and keywords still decide where the
meaning side is unsure (codes, names, numbers). Measured on both test
sets: Raumfahrt 36/68 on place 1 instead of 33/68 with the classic k 60
and even weights (MRR 0.68 instead of 0.63), Hybride Suche 6/8 instead of
5/8 (MRR 0.85 instead of 0.72); the questions made for the keyword side
stayed first. With k 60 places count nearly alike (place 1 gives 1/61,
place 3 1/63), so even a weight of 0.25 changed little.

Your documents may differ: `--rrf-k 5,10,60 --keyword-weights 1,0.5`
fuses the same search again for every combination (one column each, `k 10
kw 0.5`), without reindexing, and the setup line names what is in use.
Keep some weight on the keyword side: it is what finds codes, names and
numbers the meaning side misses.

## Under the hood

- Code: `backend/services/knowledge/` — `ingestor.py` (convert, chunk,
  embed; skips unchanged files, removes deleted ones), `markdown_chunker.py`,
  `embeddings.py`, `knowledge_service.py` (hybrid search), `knowledge_status.py` (file status,
  indexing runs with progress, upload, delete, folders). API, JSON only:
  `/api/v1/knowledge/status`, `/index`, `/chunks`, `/search`, `/web` (a web
  page into knowledge/, `web_import.py`)
  (`schemas/knowledge.py`). Files and folders are in the file API with the
  rest of the file system (`schemas/files.py`): `POST /api/v1/files/knowledge`
  (upload, `sub_path` = folder), `GET`/`DELETE /api/v1/files/knowledge/<path>`,
  `POST`/`DELETE /api/v1/files/folders/knowledge`; they go through the
  knowledge service, so a deleted file or folder leaves the index, and
  nothing changes while an indexing run is on (409). View:
  `frontend/components/knowledge_ui.py`.
- Storage, in the project database (`.forge/db/forge.db`): `chunks`, the
  full-text table `chunks_tri` (substrings, trigrams; created and filled
  from `chunks` when an older database is opened, which also drops the
  old word table `chunks_fts`), the vector table `vec_chunks` (sqlite-vec,
  int8) and `knowledge_files` (per file: size and modification time at
  indexing, number of chunks, error) to find changed files.
- An indexing run belongs to the process that started it; the view shows
  runs of the UI process (a `vaf knowledge reindex` in a terminal prints its
  own progress).
- Evaluation: `knowledge_eval.py` (questions file in
  `backend/schemas/knowledge_eval.py`, command in `cli.py`).
- Tests: `tests/test_knowledge_index.py`, `tests/test_tool_knowledge_memory_skills.py`,
  `tests/test_knowledge_eval.py`.
