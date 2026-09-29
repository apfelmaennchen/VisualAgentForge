---
name: Suggest how to sort mails
description: Suggestions where the mails of a search should go, as data; nothing is moved.
input_variables:
  - search_criteria
  - folders
output_format: "json"
output_schema:
  type: "object"
  properties:
    moves:
      type: "array"
      items:
        type: "object"
        properties:
          target_folder:
            type: "string"
          email_ids:
            type: "array"
            items:
              type: "string"
          reason:
            type: "string"
            description: "A few words, e.g. 'newsletters'"
        required: ["target_folder", "email_ids", "reason"]
    keep:
      type: "array"
      items:
        type: "string"
      description: "IDs that stay in INBOX"
  required: ["moves", "keep"]
---
Suggest how to sort my emails matching `{{ search_criteria }}` in INBOX into
these folders: {{ folders }}

Use the skills `email_search` and `email_triage` for finding and deciding
(from sender and subject; read a text only when that is not enough).
**Do not move, flag or delete anything**; only return the suggestion. One
entry per target folder, with all its IDs; mails that need the user stay in
`keep`.
