---
name: "Customer Review Extraction"
description: "Extract sentiment, entities, and action items from customer feedback."
input_variables:
  - "review_text"
  - "customer_id"
output_format: "json"
output_schema:
  type: "object"
  properties:
    summary:
      type: "string"
      description: "Brief summary of the review"
    sentiment:
      type: "string"
      enum: ["Positive", "Negative", "Neutral"]
    key_entities:
      type: "array"
      items:
        type: "object"
        properties:
          name:
            type: "string"
          category:
            type: "string"
        required: ["name", "category"]
  required: ["summary", "sentiment", "key_entities"]
---

Analyze the following customer review for customer ID {{ customer_id }}:

<review>
{{ review_text }}
</review>

Extract all core details adhering strictly to the required schema.