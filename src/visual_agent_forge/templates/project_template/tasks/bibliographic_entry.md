---
name: bibliographic_entry
description: "Takes the bibliographic data of one document from its first pages: authors, year, title, where it appeared, DOI, kind; null for what the text does not say."
input_variables:
  - file
  - heading
  - text
output_format: json
output_schema:
  type: object
  properties:
    authors:
      type: array
      items:
        type: string
      description: "The authors or editors as written, in their order; empty if the text names none"
    year:
      type: [string, "null"]
      description: "The year of publication as written (e.g. '2012'); null if the text gives none"
    title:
      type: [string, "null"]
      description: "The document's own title as written; null if the text has none"
    published_in:
      type: [string, "null"]
      description: "Journal, book, conference, publisher or website, as written; null if not named"
    doi:
      type: [string, "null"]
      description: "The DOI as written (10.…), without https://doi.org/; null if none"
    kind:
      type: string
      enum: [paper, book, chapter, report, article, web page, other]
  required: [authors, year, title, published_in, doi, kind]
---
Take the bibliographic data of the document **{{ file }}** from its first pages below. Its first heading, as the index found it: {{ heading }}.

The start of the document, exactly as indexed:

{{ text }}

Answer with these fields:
- authors: the people (or the organization) who wrote or edited it, as written, in their order. Not people who are only cited or thanked.
- year: the year it was published, as written. Not a year from a citation, and not one guessed from the file name or a URL.
- title: the document's own title as written, not a section heading such as "Introduction" or "Abstract".
- published_in: where it appeared (journal, book, conference, publisher, website) as written.
- doi: a DOI that the text names for this document.
- kind: paper, book, chapter, report, article (newspaper, magazine, blog), web page or other.

Take everything from the text itself, no outside knowledge. What the text does not say is null (authors: an empty list): a blank in the list is better than a wrong entry.
