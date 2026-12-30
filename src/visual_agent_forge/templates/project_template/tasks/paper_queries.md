---
name: paper_queries
description: "Turns a research topic and its web search queries into 2 to 4 short English queries for OpenAlex (titles and abstracts of papers)."
input_variables:
  - topic
  - queries
output_format: json
output_schema:
  type: object
  properties:
    queries:
      type: array
      items:
        type: string
      description: "2 to 4 short English queries, each a few terms or a \"phrase\" in quotes"
  required: [queries]
---
Write 2 to 4 queries for OpenAlex, a catalogue of scholarly papers that searches their titles and abstracts, for this research topic:

**{{ topic }}**

The web search queries for the same topic (written for a web search engine, not for OpenAlex):

{% for q in queries %}- {{ q }}
{% endfor %}
Rules for each query:
- In English, whatever the language of the topic: most papers are.
- A few terms as they would stand in a paper's title or abstract, or a fixed term in quotes ("career calling"); no question, no full sentence.
- Without words that only help a web search find articles: study, research, paper, article, open access, full text, pdf, journal.
- What the topic says does not belong stays out; do not add it as a term.
- Different queries for different sides of the topic, not the same words in another order.
