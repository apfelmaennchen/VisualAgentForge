---
name: Personal serial letters
description: Letters to the contacts of a list (e.g. a CRM export), each with a text the model writes from that contact's record; you check all drafts, then PDFs, optionally by mail.
session_history: false
inputs:
  - name: contacts
    type: file
    label: Contact list
    default: examples/contacts.csv
    description: A CSV or Excel file (upload it, or pick one of the workbench) with a header row (name, company, street, zip, city, email; German column names work too). Other columns are facts for the letter.
  - name: purpose
    type: textarea
    label: What the letters are about
    default: Invitation to our customer day on 14 November 2026, 10 am to 4 pm, in our showroom; a personal reference to what the customer bought or asked.
  - name: subject
    type: text
    label: Subject line
    default: Invitation to our customer day on 14 November
  - name: lang
    type: choice
    label: Language
    options: [en, de]
    default: en
  - name: limit
    type: number
    label: At most this many contacts
    default: 20
  - name: sender
    type: textarea
    label: Your name and address
    default: "Anna Example\n1 Sample Street\n20095 Hamburg"
    description: Put your own details here once (Edit › Flow inputs › Default)
output: route
steps:
  # 1. A tool step: the rows of the list as data
  - id: contacts
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: "{{ inputs.contacts }}"
      rows: "0-{{ inputs.limit - 1 }}"

  # 2. The model writes one text per contact, from that contact's row only
  - id: drafts
    type: loop
    over: "{{ steps.contacts.rows }}"
    item_var: contact
    concurrency: 1
    on_error: collect
    steps:
      - id: text
        type: agent
        agent_id: letter_writer
        task_id: personal_letter
        inputs:
          contact: "{{ contact }}"
          purpose: "{{ inputs.purpose }}"
          lang: "{{ inputs.lang }}"

  # 3. All drafts on one page
  - id: review
    type: hitl
    message: "{{ steps.drafts | length }} letters written. Create them?"
    show: "{{ steps.drafts }}"
    form:
      - name: decision
        type: choice
        options: [create, send, cancel]
        description: "'send' also mails each letter to contacts with an 'email' column"
      - name: skip
        type: list
        label: Leave out these numbers
        required: false

  # 4. Per letter: the PDF (template 'letter' reads the contact's row itself),
  #    then, with 'send', the mail with the PDF attached
  - id: route
    type: condition
    condition: "steps.review.decision != 'cancel'"
    then:
      - id: each
        type: loop
        over: "{{ range(steps.drafts | length) | list }}"
        item_var: i
        concurrency: 1
        on_error: collect
        steps:
          - id: wanted
            type: condition
            condition: "steps.drafts[i].get('body') and (i + 1) | string not in steps.review.skip"
            then:
              - id: pdf
                type: tool
                tool: render_typst
                inputs:
                  template: letter
                  output_name: "{{ 'brief' if inputs.lang == 'de' else 'letter' }}-{{ i + 1 }}.pdf"
                  data:
                    lang: "{{ inputs.lang }}"
                    sender: "{{ inputs.sender }}"
                    recipient: "{{ steps.contacts.rows[i] }}"
                    subject: "{{ inputs.subject }}"
                    salutation: "{{ steps.drafts[i].salutation }}"
                    body: "{{ steps.drafts[i].body }}"
              - id: mail
                type: condition
                condition: "steps.review.decision == 'send' and steps.contacts.rows[i].get('email')"
                then:
                  - id: send
                    type: tool
                    tool: smtp_send_email
                    approve: true
                    inputs:
                      to_addresses: ["{{ steps.contacts.rows[i].email }}"]
                      subject: "{{ inputs.subject }}"
                      body: "{{ steps.drafts[i].salutation }}\n\n{{ 'anbei erhalten Sie meinen Brief.' if inputs.lang == 'de' else 'please find my letter attached.' }}\n\n{{ inputs.sender.splitlines()[0] }}"
                      attachments: ["{{ 'brief' if inputs.lang == 'de' else 'letter' }}-{{ i + 1 }}.pdf"]
---

### Personal serial letters

Serial letters where each text is written for its reader, without code: the
model gets one contact's row at a time (what they bought, what they asked)
and invents nothing beyond it.

| Step | Shows |
|---|---|
| `contacts` | a **tool step**: `analyze_tabular_file` reads the list from `knowledge/`; in a flow its result is data (`rows`) |
| `drafts` | a loop: `letter_writer` with the task `personal_letter` |
| `review` | all drafts on one page; create, create and send, leave numbers out, or cancel |
| `each` | per letter: `render_typst` with the template `letter` (it finds name, company and address in the row, German column names too), then optionally the mail with the PDF (`approve: true`) |

Try it with the example list (`examples/contacts.csv` in the workbench,
the default); put your own details into the
default of *sender* (Edit › Flow inputs). The PDFs appear under *Documents*
in the result.
