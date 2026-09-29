---
name: Personal letter
description: Salutation and text of a letter to one contact, from the contact's record and the letter's purpose.
input_variables:
  - contact
  - purpose
  - lang
output_format: "json"
output_schema:
  type: "object"
  properties:
    recipient:
      type: "string"
      description: "The contact's name as in the record (for your check)"
    salutation:
      type: "string"
      description: "e.g. 'Sehr geehrte Frau Schulz,' or 'Dear Dr. Kaya,'"
    body:
      type: "string"
      description: "The text: two or three paragraphs separated by a blank line; *bold* allowed; no sign-off"
  required: ["recipient", "salutation", "body"]
---
Write a letter in the language `{{ lang }}` (de = German, formal "Sie").

Purpose of the letter: {{ purpose }}

The contact (from the customer list; use only these facts):
{{ contact }}

Refer to one thing from the record where it fits the purpose (their last
order, a note). Leave out what the record does not say.
