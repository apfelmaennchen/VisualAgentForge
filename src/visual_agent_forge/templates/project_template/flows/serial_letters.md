---
name: Personal serial letters
description: Letters to the contacts of a list (e.g. a CRM export), each with a text the model writes from that contact's record; you check all drafts, then PDFs, optionally by mail.
session_history: false
inputs:
  - name: contacts
    type: text
    label: Contact list
    default: examples/contacts.csv
    description: A CSV or Excel file in knowledge/ with a header row (name, company, street, zip, city, email; any other columns are facts for the letter)
  - name: purpose
    type: textarea
    label: What the letters are about
    default: Invitation to our customer day on 14 November 2026, 10 am to 4 pm, in our showroom; a personal reference to what the customer bought or asked.
  - name: subject
    type: text
    label: Subject line
    default: Einladung zum Kundentag am 14. November
  - name: lang
    type: choice
    label: Language
    options: [de, en]
    default: de
  - name: limit
    type: number
    label: At most this many contacts
    default: 20
  - name: send
    type: bool
    label: Also send by mail (contacts with an address; each mail needs your OK)
    default: false
output: result
steps:
  # 1. Code, no model: the contacts from the file
  - id: contacts
    type: script
    script: load_contacts
    execution_mode: python
    inputs:
      file: "{{ inputs.contacts }}"
      limit: "{{ inputs.limit }}"

  # 2. The model writes one text per contact, from that contact's record only
  - id: drafts
    type: loop
    over: "{{ steps.contacts }}"
    item_var: contact
    concurrency: 1
    on_error: collect
    steps:
      - id: text
        type: agent
        agent_id: letter_writer
        task_id: personal_letter
        inputs:
          contact: "{{ contact.facts }}"
          purpose: "{{ inputs.purpose }}"
          lang: "{{ inputs.lang }}"

  # 3. All drafts on one page for your check
  - id: overview
    type: script
    script: overview
    execution_mode: python
    inputs:
      contacts: "{{ steps.contacts }}"
      drafts: "{{ steps.drafts }}"

  - id: review
    type: hitl
    message: "{{ steps.overview.count }} letters written. Create them?"
    show: "{{ steps.overview.text }}"
    form:
      - name: decision
        type: choice
        options: [create, cancel]
      - name: skip
        type: list
        label: Leave out these numbers
        required: false

  # 4. Code puts each letter together, a tool step renders it (template 'letter')
  - id: route
    type: condition
    condition: "steps.review.decision == 'create'"
    then:
      - id: letters
        type: script
        script: letters
        execution_mode: python
        inputs:
          contacts: "{{ steps.contacts }}"
          drafts: "{{ steps.drafts }}"
          skip: "{{ steps.review.skip }}"
          subject: "{{ inputs.subject }}"
          lang: "{{ inputs.lang }}"
      # One pass per letter: the PDF, then (optional) the mail with it
      # attached; each pass works in its own subfolder of the session
      - id: each
        type: loop
        over: "{{ steps.letters.all }}"
        item_var: letter
        concurrency: 1
        on_error: collect
        steps:
          - id: pdf
            type: tool
            tool: render_typst
            inputs:
              template: letter
              data: "{{ letter.data }}"
              output_name: "{{ letter.file_name }}"
          - id: mail
            type: condition
            condition: "inputs.send and letter.email"
            then:
              - id: send
                type: tool
                tool: smtp_send_email
                approve: true
                inputs:
                  to_addresses: ["{{ letter.email }}"]
                  subject: "{{ inputs.subject }}"
                  body: "{{ letter.mail_text }}"
                  attachments: ["{{ letter.file_name }}"]

  - id: result
    type: script
    script: result
    execution_mode: python
    inputs:
      contacts: "{{ steps.contacts }}"
      drafts: "{{ steps.drafts }}"
      review: "{{ steps.review }}"
---

### Personal serial letters

Serial letters where each text is written for its reader: the model gets one
contact's record at a time (what they bought, what they asked), never the
whole list, and invents nothing beyond it.

| Step | Shows |
|---|---|
| `contacts` | inline Python reads a CSV or Excel file from `knowledge/` (German column names work too) |
| `drafts` | a loop: `letter_writer` with the task `personal_letter`, JSON per contact |
| `overview`, `review` | all drafts on one page; you create them, leave single ones out, or cancel |
| `letters` | code puts sender, address and text together |
| `each` | a loop per letter: `render_typst` makes the PDF (template `letter`); optionally a mail with it attached, to contacts with an address, each with your OK |

Try it with `knowledge/examples/contacts.csv`. **Before real use:** put your
details into `SENDER` below. The PDFs appear under *Documents* in the result.

```python
import csv
from pathlib import Path

# Your details: the letterhead and the signature
SENDER = {
    "name": "Anna Beispiel",
    "address": ["Musterweg 1", "20095 Hamburg"],
    "email": "anna@example.com",
}
PLACE = "Hamburg"

# Column names as CRM exports write them -> the letter's fields
ALIASES = {
    "name": ("name", "kontakt", "ansprechpartner", "contact"),
    "company": ("company", "firma", "unternehmen", "organisation", "organization"),
    "street": ("street", "straße", "strasse", "adresse", "address"),
    "zip": ("zip", "plz", "postleitzahl", "postcode", "postal code"),
    "city": ("city", "ort", "stadt", "town"),
    "email": ("email", "e-mail", "mail"),
}


def _rows(path):
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook

        sheet = load_workbook(path, read_only=True, data_only=True).active
        values = [[("" if v is None else str(v)) for v in row] for row in sheet.iter_rows(values_only=True)]
        return [dict(zip(values[0], row)) for row in values[1:]] if values else []
    text = path.read_text(encoding="utf-8-sig")
    dialect = csv.Sniffer().sniff(text[:2000], delimiters=";,\t")
    return list(csv.DictReader(text.splitlines(), dialect=dialect))


def load_contacts(file, limit):
    knowledge = Path("knowledge").resolve()
    path = (knowledge / str(file)).resolve()
    if not path.is_relative_to(knowledge) or not path.is_file():
        raise ValueError(f"'{file}' is not a file in knowledge/.")
    contacts = []
    for number, row in enumerate(_rows(path), start=1):
        row = {str(k).strip(): str(v or "").strip() for k, v in row.items() if k}
        fields = {}
        for field, names in ALIASES.items():
            fields[field] = next((v for k, v in row.items() if k.lower() in names and v), "")
        if not fields["name"] and not fields["company"]:
            continue  # an empty line
        facts = "\n".join(f"{k}: {v}" for k, v in row.items() if v and k.lower() != "email")
        contacts.append({"number": number, **fields, "facts": facts})
        if len(contacts) >= int(limit or 20):
            break
    if not contacts:
        raise ValueError(f"No contacts in '{file}': it needs a header row with at least 'name' or 'company'.")
    return contacts


def _draft(drafts, index):
    draft = drafts[index] if index < len(drafts) else None
    if not isinstance(draft, dict) or draft.get("error") or not draft.get("body"):
        return None
    return draft


def overview(contacts, drafts):
    parts, count = [], 0
    for index, contact in enumerate(contacts):
        draft = _draft(drafts, index)
        who = contact["name"] or contact["company"]
        if draft is None:
            error = drafts[index].get("error") if index < len(drafts) and isinstance(drafts[index], dict) else "no text"
            parts.append(f"### {contact['number']}. {who}\n\n_No letter: {error}_")
            continue
        count += 1
        mail = f" · ✉ {contact['email']}" if contact["email"] else ""
        parts.append(f"### {contact['number']}. {who}{mail}\n\n{draft['salutation']}\n\n{draft['body']}")
    return {"text": "\n\n---\n\n".join(parts), "count": count}


def letters(contacts, drafts, skip, subject, lang):
    import datetime

    skipped = {str(s).strip() for s in (skip or [])}
    months = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
              "September", "Oktober", "November", "Dezember"]
    today = datetime.date.today()
    date = f"{today.day}. {months[today.month - 1]} {today.year}" if lang == "de" else today.strftime("%d %B %Y")
    result = []
    for index, contact in enumerate(contacts):
        draft = _draft(drafts, index)
        if draft is None or str(contact["number"]) in skipped:
            continue
        name = contact["name"] or contact["company"]
        address = [line for line in (contact["company"] if contact["name"] else "", contact["street"],
                                     f"{contact['zip']} {contact['city']}".strip()) if line]
        slug = "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-")
        result.append({
            "name": name,
            "email": contact["email"],
            "file_name": f"{'brief' if lang == 'de' else 'letter'}-{contact['number']:02d}-{slug[:40]}.pdf",
            "data": {
                "lang": lang, "sender": SENDER, "recipient": {"name": name, "address": address},
                "place": PLACE, "date": date, "subject": subject,
                "salutation": draft["salutation"], "body": draft["body"],
            },
            "mail_text": (
                f"{draft['salutation']}\n\nanbei erhalten Sie meinen Brief.\n\nMit freundlichen Grüßen\n{SENDER['name']}"
                if lang == "de" else
                f"{draft['salutation']}\n\nplease find my letter attached.\n\nKind regards\n{SENDER['name']}"
            ),
        })
    return {"all": result}


def result(contacts, drafts, review):
    if review.get("decision") != "create":
        return "No letters created: cancelled."
    skipped = {str(x).strip() for x in (review.get("skip") or [])}
    made = [c for i, c in enumerate(contacts) if _draft(drafts, i) and str(c["number"]) not in skipped]
    names = ", ".join(c["name"] or c["company"] for c in made)
    return f"{len(made)} of {len(contacts)} letters created: {names}. The PDFs are under Documents."
```
