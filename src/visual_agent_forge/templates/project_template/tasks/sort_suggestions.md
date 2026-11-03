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
          reason:
            type: "string"
            description: "A few words, e.g. 'newsletters'"
          emails:
            type: "array"
            items:
              type: "object"
              properties:
                email_id:
                  type: "string"
                sender:
                  type: "string"
                subject:
                  type: "string"
              required: ["email_id", "sender", "subject"]
        required: ["target_folder", "reason", "emails"]
    keep:
      type: "array"
      description: "Mails that stay in INBOX (they need the user)"
      items:
        type: "object"
        properties:
          email_id:
            type: "string"
          sender:
            type: "string"
          subject:
            type: "string"
        required: ["email_id", "sender", "subject"]
  required: ["moves", "keep"]
---
Suggest how to sort my emails matching `{{ search_criteria }}` in INBOX
(up to 50, `limit: 50`) into these folders: {{ folders }}

Use the skills `email_search` and `email_triage` for finding and deciding
(from sender and subject; read a text only when that is not enough).
**Do not move, flag or delete anything**; only return the suggestion. One
entry per target folder with all its mails, each with ID, sender and
subject as the header list shows them; mails that need the user stay in
`keep`. Use only the folders named above.
