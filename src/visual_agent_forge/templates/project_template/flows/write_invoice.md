---
name: Write an invoice
description: An invoice as PDF from a few lines, without a model; optionally sent by mail after your check.
session_history: false
inputs:
  - name: recipient
    type: textarea
    label: Recipient
    description: Name on the first line, then the address lines
  - name: items
    type: list
    label: Items
    description: 'One per line: description; quantity; unit price; unit (optional), e.g. "Consulting; 6; 95; h"'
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
    options: [de, en]
    default: de
  - name: email_to
    type: text
    label: Send to (optional)
    required: false
    description: An email address; the invoice is sent after your check
output: result
steps:
  # 1. Code, no model: parse the items, add dates and your details
  - id: build
    type: script
    script: build
    execution_mode: python
    inputs:
      recipient: "{{ inputs.recipient }}"
      items: "{{ inputs.items }}"
      number: "{{ inputs.number }}"
      tax_rate: "{{ inputs.tax_rate }}"
      due_days: "{{ inputs.due_days }}"
      lang: "{{ inputs.lang }}"

  # 2. A tool step: the template of the skill typst_documents makes the PDF
  - id: render
    type: tool
    tool: render_typst
    inputs:
      template: invoice
      data: "{{ steps.build.data }}"
      output_name: "{{ steps.build.file_name }}"

  # 3. Only with an address: you check, then the mail goes out
  - id: mail
    type: condition
    condition: "inputs.email_to"
    then:
      - id: review
        type: hitl
        message: "Send invoice **{{ inputs.number }}** ({{ steps.build.total }}) to {{ inputs.email_to }}?"
        show: "{{ steps.build.summary }}"
        form:
          - name: decision
            type: choice
            options: [send, keep]
          - name: text
            type: textarea
            label: Mail text
            default: "{{ steps.build.mail_text }}"
      - id: send_check
        type: condition
        condition: "steps.review.decision == 'send'"
        then:
          - id: send
            type: tool
            tool: smtp_send_email
            approve: true
            inputs:
              to_addresses: ["{{ inputs.email_to }}"]
              subject: "{{ steps.build.subject }}"
              body: "{{ steps.review.text }}"
              attachments: ["{{ steps.build.file_name }}"]

  - id: result
    type: script
    script: result
    execution_mode: python
    inputs:
      build: "{{ steps.build }}"
---

### Write an invoice

A document flow without a model: code parses and computes, a template lays
out, a person decides about sending.

| Step | Shows |
|---|---|
| `build` | inline Python: items parsed and checked, dates, **your details** (`SENDER` below) |
| `render` | a **tool step**: `render_typst` with the template `invoice` of the skill `typst_documents` |
| `mail` | only with an address: a review with the mail text, then `smtp_send_email` with the PDF attached (`approve: true`) |
| `result` | inline Python: file and total |

**Before the first run:** put your name, address, tax ID and bank details
into `SENDER` below (Edit › Scripts). The PDF lands in the run's work folder;
sending needs the SMTP settings of the project's `.env`.

```python
import datetime

# Your details: they appear in the header, the address window and the footer
SENDER = {
    "name": "Anna Beispiel",
    "address": ["Musterweg 1", "20095 Hamburg"],
    "email": "anna@example.com",
    "tax_id": "DE123456789",
    "bank": {"name": "Musterbank", "iban": "DE02 1203 0000 0000 2020 51", "bic": "BYLADEM1001"},
}


def _number(text, line):
    try:
        return float(str(text).strip().replace(".", "").replace(",", ".") if "," in str(text) else str(text).strip())
    except ValueError:
        raise ValueError(f"Item line {line}: '{text}' is not a number.")


def _items(lines):
    items = []
    for n, line in enumerate(lines or [], start=1):
        if not str(line).strip():
            continue
        parts = [p.strip() for p in str(line).split(";")]
        if len(parts) < 3:
            raise ValueError(f"Item line {n}: 'description; quantity; unit price; unit' expected, got '{line}'.")
        item = {"description": parts[0], "quantity": _number(parts[1], n), "price": _number(parts[2], n)}
        if len(parts) > 3 and parts[3]:
            item["unit"] = parts[3]
        items.append(item)
    if not items:
        raise ValueError("No items.")
    return items


def _money(value, lang):
    text = f"{value:,.2f}"
    if lang == "de":
        text = text.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{text} EUR"


def build(recipient, items, number, tax_rate, due_days, lang):
    lines = [l.strip() for l in str(recipient or "").splitlines() if l.strip()]
    if not lines:
        raise ValueError("The recipient is empty.")
    today = datetime.date.today()
    due = today + datetime.timedelta(days=int(due_days or 0))
    fmt = "%d.%m.%Y" if lang == "de" else "%Y-%m-%d"
    parsed = _items(items)
    net = round(sum(i["quantity"] * i["price"] for i in parsed), 2)
    tax = round(net * float(tax_rate) / 100, 2)
    total = _money(net + tax, lang)
    rows = "\n".join(f"| {i['description']} | {i['quantity']:g} {i.get('unit', '')} | {_money(i['price'], lang)} |" for i in parsed)
    de = lang == "de"
    return {
        "data": {
            "lang": lang,
            "number": str(number),
            "date": today.strftime(fmt),
            "due_date": due.strftime(fmt),
            "sender": SENDER,
            "recipient": {"name": lines[0], "address": lines[1:]},
            "items": parsed,
            "tax_rate": float(tax_rate),
        },
        "file_name": f"{'rechnung' if de else 'invoice'}-{str(number).replace('/', '-')}.pdf",
        "total": total,
        "summary": f"| Item | Quantity | Unit price |\n|---|---|---|\n{rows}\n\n**Total: {total}** (due {due.strftime(fmt)})",
        "subject": f"{'Rechnung' if de else 'Invoice'} {number}",
        "mail_text": (
            f"Guten Tag,\n\nanbei erhalten Sie meine Rechnung {number} über {total}.\n\nMit freundlichen Grüßen\n{SENDER['name']}"
            if de else
            f"Hello,\n\nplease find attached my invoice {number} for {total}.\n\nKind regards\n{SENDER['name']}"
        ),
    }


def result(build):
    # Whether it was sent shows in the run (the steps of 'mail')
    return f"Invoice **{build['file_name']}** created, total {build['total']}."
```
