---
name: typst_documents
description: >-
  Creates finished documents as PDF (or SVG/PNG) with render_typst: invoices,
  CVs, letters, charts from templates, anything else from Typst markup. Load
  it when the user wants a document, a PDF, a CV, an invoice, a letter or a
  chart as a file.
version: "1.0.0"
tags: [documents, pdf, typst]
tools: [render_typst, load_skill_resource, edit_text_file, markdown_to_pdf]
---
# Documents with Typst

## Rule 1: a template if one fits

With a template you only fill in data; layout, fonts and sums are done.

| Template | For | Main data fields |
|---|---|---|
| `invoice` | invoices | `number`, `date`, `due_date`, `sender`, `recipient`, `items` [`description`, `quantity`, `unit`, `price`], `tax_rate` |
| `cv` | CVs, résumés | `name`, `headline`, `contact`, `summary`, `experience` [`role`, `company`, `from`, `to`, `points`], `education`, `skills` [`group`, `items`], `languages` |
| `letter` | letters | `sender`, `recipient`, `place`, `date`, `subject`, `salutation`, `body`, `closing` |
| `chart` | bar, line or pie charts | `title`, `kind` ("bar"/"line"/"pie"), `labels`, `series` [`name`, `values`], `unit` |

For a chart, one series holds one value per label: three bars A, B, C
are one series with three values. Several series only compare groups
over the same labels (2025 and 2026 per quarter); a series per bar
leaves each bar off-centre in a slot for all of them. `unit` is shown
once above the values ("k€", "hours").

`kind: "pie"` draws a real pie chart: one series with a value per label,
none negative; the template computes the shares and shows each with its
percentage. Pass the plain values (`[9600, 1450, 480]`), not percentages
you computed, and do not draw a pie some other way.

1. Read the template's example first:
   `load_skill_resource(skill_name="typst_documents", resource_path="templates/invoice.example.json")`.
2. Build `data` with **the same structure**, filled with the user's facts.
   Leave out what you do not know; never invent amounts, dates, addresses
   or employers.
3. Call `render_typst` with `template`, `data` and `output_name`, e.g.
   `{"template": "invoice", "data": {...}, "output_name": "invoice-2026-017.pdf"}`.

Notes for all templates:
- `"lang": "en"` (the default) or `"de"` sets labels, number and money format.
- Text fields (`body`, `summary`, `points`, `description`, `notes`) may use
  `*bold*` and `_italic_`; a blank line (`\n\n`) starts a new paragraph.
- `address` is a list of lines: `["1 Sample Street", "20095 Hamburg"]`.
  `sender` and `recipient` may also be plain text lines, name first:
  `"Anna Example\n1 Sample Street\n20095 Hamburg"`.
- Dates: leave out `date` for today; `due_days: 14` instead of `due_date`.
- Invoice: give `price` per unit and `quantity` as numbers; the template
  computes line totals, tax and total itself. `tax_rate: 0` plus a
  `tax_note` for invoices without VAT.
- Images (`logo`, `photo`): the file name, and the file in `files`, e.g.
  `"data": {"photo": "anna.jpg", ...}, "files": ["anna.jpg"]`.
- `accent` (e.g. `"#7a1f1f"`) changes the colour.

## Rule 2: otherwise Typst markup in `source`

Typst is **not LaTeX and not Markdown**: no `\begin`, no `\section`, no `**`,
no `#` headings.

```typst
#set page(paper: "a4", margin: 2cm)
#set text(lang: "en", size: 11pt)

= Heading
== Subheading

Text with *bold*, _italic_ and a line break \
next line. A blank line starts a new paragraph.

- a bullet
+ a numbered item

#table(
  columns: (auto, 1fr, auto),
  [*Pos.*], [*Item*], [*Price*],
  [1], [Consulting], [€95.00],
)

#image("logo.png", width: 4cm)
#align(center)[Centred text]
#v(1cm)   // vertical space
#pagebreak()
```

- In text, these characters need a backslash: `\#`, `\$`, `\@`, `\<`, `\*`, `\_`.
- `#` starts code inside text: `#table(...)`, `#image(...)`; content is in
  `[...]`, strings are in `"..."`.
- Files (images, CSV) must be listed in `files` and are used by their plain
  name.

## Changing a document made from markup

`render_typst` keeps the markup next to the document (`onepager.typ` for
`onepager.pdf`). To change the document, do not write the markup again:

1. change the `.typ` file with `edit_text_file` (only the passages that
   change);
2. `render_typst(template="onepager.typ", output_name="onepager.pdf")`.

## A Markdown file as PDF

Text that is already a Markdown file (a draft, a blueprint, a dossier):
`markdown_to_pdf(file_path="blueprint.md")`, not Typst markup. It keeps
every word; a long text written again as markup loses parts.

## When render_typst reports an error

The message names the line and the problem. Fix exactly that and call
again, at most twice. With a template the cause is almost always the data:
a field with the wrong type (a number as text, a string instead of a list).
Compare with the example.

## Answer

Say which file was created (the tool's message names it) and what is in it
in one line. Do not paste the Typst code or the data into the answer.
