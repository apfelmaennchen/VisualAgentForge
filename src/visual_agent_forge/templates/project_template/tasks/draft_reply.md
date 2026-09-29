---
name: Draft a reply
description: A reply to one email as data (to, subject, body), not sent; a review step or the user sends it.
input_variables:
  - email_id
  - intent
output_format: "json"
output_schema:
  type: "object"
  properties:
    to:
      type: "array"
      items:
        type: "string"
      description: "Recipient addresses, the sender of the original mail"
    subject:
      type: "string"
      description: "'Re: ' and the original subject"
    body:
      type: "string"
      description: "The reply text, in the language of the original mail"
    summary:
      type: "string"
      description: "One sentence: what the original mail wants"
  required: ["to", "subject", "body", "summary"]
---
Draft a reply to the email with ID {{ email_id }} in INBOX. What the reply
should say: {{ intent }}

Use the skill `email_replies`: read the mail in full, write the reply in its
language and form of address. **Do not send it**, only return the draft.
