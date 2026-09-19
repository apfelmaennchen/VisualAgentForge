---
name: Summarize Findings
description: Summarizes research results in a compact and comprehensive manner.
output_format: "json"
output_schema:
  type: "object"
  properties:
    summary:
      type: "string"
      description: "Brief summary of the overall research finding"
    hello:
      type: "string"
      description: "hello world statement"
    date:
      type: "string"
      description: "the current date"
    sentiment:
      type: "string"
      enum: ["Positive", "Negative", "Neutral"]
    key_findings:
      type: "array"
      items:
        type: "object"
        properties:
          heading:
            type: "string"
          category:
            type: "string"
          summary:
            type: "string"
        required: ["heading", "category", "summary"]
  required: ["summary", "hello", "date", "sentiment", "key_findings"]
input_variables:
  - research_data
  - date
  - hello
---

Use the following research results and write an executive summary:
{{ research_data }}

Include the current date {{ date }} and the hello world statement: {{ hello }}

Structure your answer and adhering strictly to the required schema.