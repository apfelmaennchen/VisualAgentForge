---
name: Write an invoice
description: Type the items as you would say them, check them in a table, get the invoice as PDF; optionally sent by mail.
session_history: false
inputs:
  - name: recipient
    type: textarea
    label: Recipient
    description: Name on the first line, then the address lines
  - name: items
    type: textarea
    label: Items
    description: 'One per line, as you like, e.g. "6h consulting at 95 €" or "travel costs flat 64.50"'
  - name: number
    type: text
    label: Invoice number
  - name: tax_rate
    type: number
    label: VAT in %
    default: 19
  - name: due_days
    type: number
    label: Payable within (days)
    default: 14
  - name: lang
    type: choice
    label: Language
    options: [en, de]
    default: en
  - name: sender
    type: textarea
    label: Your name and address
    default: "Anna Example\n1 Sample Street\n20095 Hamburg"
    description: Put your own details here once (Edit › Flow inputs › Default)
  - name: payment_details
    type: textarea
    label: Bank and tax details (footer)
    default: "IBAN DE02 1203 0000 0000 2020 51 · BIC BYLADEM1001\nTax ID DE123456789"
  - name: email_to
    type: text
    label: Mail to (optional)
    required: false
    description: With an address, 'send' in the check mails the PDF
output: route
steps:
  # 1. The model turns your lines into data (no maths: the template computes)
  - id: parse
    type: agent
    agent_id: data_extractor
    task_id: invoice_items
    inputs:
      text: "{{ inputs.items }}"

  # 2. You check what the model read
  - id: review
    type: hitl
    message: "Invoice **{{ inputs.number }}** to {{ inputs.recipient.splitlines()[0] }}: are the items right?"
    show: "{{ steps.parse.items }}"
    form:
      - name: decision
        type: choice
        options: [create, send, cancel]
        description: "'send' also mails the PDF to the address given at the start"

  # 3. A tool step makes the PDF; the template adds dates, sums and VAT
  - id: route
    type: condition
    condition: "steps.review.decision != 'cancel'"
    then:
      - id: pdf
        type: tool
        tool: render_typst
        inputs:
          template: invoice
          output_name: "{{ 'rechnung' if inputs.lang == 'de' else 'invoice' }}-{{ inputs.number | replace('/', '-') }}.pdf"
          data:
            lang: "{{ inputs.lang }}"
            number: "{{ inputs.number }}"
            tax_rate: "{{ inputs.tax_rate }}"
            due_days: "{{ inputs.due_days }}"
            sender: "{{ inputs.sender }}"
            recipient: "{{ inputs.recipient }}"
            payment_details: "{{ inputs.payment_details }}"
            items: "{{ steps.parse.items }}"
      - id: mail
        type: condition
        condition: "steps.review.decision == 'send' and inputs.email_to"
        then:
          - id: send
            type: tool
            tool: smtp_send_email
            approve: true
            inputs:
              to_addresses: ["{{ inputs.email_to }}"]
              subject: "{{ 'Rechnung' if inputs.lang == 'de' else 'Invoice' }} {{ inputs.number }}"
              body: "{{ 'Guten Tag,\n\nanbei erhalten Sie meine Rechnung ' if inputs.lang == 'de' else 'Hello,\n\nplease find attached my invoice ' }}{{ inputs.number }}.\n\n{{ inputs.sender.splitlines()[0] }}"
              attachments: ["{{ 'rechnung' if inputs.lang == 'de' else 'invoice' }}-{{ inputs.number | replace('/', '-') }}.pdf"]
---

### Write an invoice

No code: the model reads your item lines, you check them, a template does
the rest.

| Step | Shows |
|---|---|
| `parse` | `data_extractor` with the task `invoice_items`: "6h consulting at 95 €" becomes data |
| `review` | the items as a table; create, create and send, or cancel |
| `pdf` | a **tool step**: `render_typst` with the template `invoice`, which adds today's date, the due date, sums and VAT |
| `send` | only with 'send' and an address: the PDF by mail (`approve: true`: your check was the approval) |

**Before the first run:** put your name, address and bank details into the
defaults of *sender* and *payment_details* (Edit › Flow inputs). The PDF
appears under *Documents* in the result.
