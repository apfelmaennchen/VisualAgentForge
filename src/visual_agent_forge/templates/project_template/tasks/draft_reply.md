---
name: Draft a reply
description: A reply to one email as data (to, subject, body), not sent; a review step or the user sends it.
input_variables:
  - email
  - intent
output_format: "json"
output_schema:
  type: "object"
  properties:
    email_id:
      type: "string"
      description: "ID of the email answered, as imap_read_emails shows it"
    sender:
      type: "string"
      description: "Who wrote it, e.g. 'Anna Miller <anna@example.com>'"
    to:
      type: "array"
      items:
        type: "string"
      description: "Recipient addresses of the reply: the sender's address"
    subject:
      type: "string"
      description: "'Re: ' and the original subject"
    body:
      type: "string"
      description: "The reply text, in the language of the original mail"
    summary:
      type: "string"
      description: "One sentence: what the original mail wants"
  required: ["email_id", "sender", "to", "subject", "body", "summary"]
---
Draft a reply to this email in INBOX: {{ email }}
(an ID, or a search like `FROM "anna@example.com"`: then the newest match).

What the reply should say: {{ intent }}

Use the skill `email_replies`: read the mail in full, write the reply in its
language and form of address. **Do not send it**, only return the draft.
