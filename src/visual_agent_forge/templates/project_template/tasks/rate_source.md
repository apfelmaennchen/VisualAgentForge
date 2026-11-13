---
name: rate_source
description: "Rates one scraped web text against a topic: useful, kind, title, one-sentence reason."
input_variables:
  - topic
  - url
  - text
output_format: json
output_schema:
  type: object
  properties:
    useful:
      type: boolean
      description: "True if the text is a content-rich article or paper on the topic"
    kind:
      type: string
      enum: [article, paper, landing, other]
    title:
      type: string
      description: "The text's own title as written, or a short title derived from it"
    reason:
      type: string
      description: "One sentence: why the text is or is not a useful source"
  required: [useful, kind, title, reason]
---
Rate one web text as a source for the topic **{{ topic }}** (URL: {{ url }}).

The text, exactly as scraped:

{{ text }}

Answer with these fields:
- useful: true only if this is a content-rich article or paper that genuinely deals with the topic — not an abstract-only page, a landing page, or an off-topic text. A topic of several parts (A, B and C): a source that treats one part thoroughly is useful; the reason names which part.
  - What the topic excludes ("no religious pages") is not useful, however thorough.
  - A text that uses the topic's word in another sense than the topic means (a "calling" from God when the topic is about work, an appeal in court, a professorship) is `other` and not useful.
  - A dictionary entry or a list of word meanings is `other` and not useful.
- kind: one of article, paper, landing, other.
- title: the page's own title as written in the text; if there is none, a short title derived from the text.
- reason: one sentence, why it is or is not a useful source.

Judge only from the text itself; use no outside knowledge; names and titles exactly as written.
