---
name: Sort the inbox
description: The email agent suggests which mails go into which folder, you check the list, then the flow creates missing folders and moves the mails.
session_history: false
inputs:
  - name: search_criteria
    type: text
    label: Which mails
    default: UNSEEN
    description: 'An IMAP search in INBOX, e.g. UNSEEN, SINCE 01-Sep-2026, FROM "shop" (up to 50 mails)'
  - name: folders
    type: list
    label: Target folders
    default: [Newsletters, Invoices, Archive]
    description: One per line; missing ones are created after your review
output: route
steps:
  # 1. A tool step, no model: the folders the server already has
  - id: existing
    type: tool
    tool: imap_list_folders
    inputs: {}

  # 2. The agent decides from sender and subject; nothing is moved yet
  - id: suggest
    type: agent
    agent_id: email_manager
    task_id: sort_suggestions
    inputs:
      search_criteria: "{{ inputs.search_criteria }}"
      folders: "{{ inputs.folders | join(', ') }}"

  # 3. You check the suggestion; IDs you name stay in the inbox
  - id: review
    type: hitl
    message: "Move the mails like this?"
    show: "{{ steps.suggest }}"
    form:
      - name: decision
        type: choice
        options: [move, cancel]
      - name: skip
        type: list
        label: Leave these IDs in the inbox
        required: false

  # 4. One pass per target folder: create it if missing, then one move
  - id: route
    type: condition
    condition: "steps.review.decision == 'move'"
    then:
      - id: each
        type: loop
        over: "{{ steps.suggest.moves }}"
        item_var: group
        concurrency: 1
        steps:
          - id: new_folder
            type: condition
            condition: "group.target_folder not in (steps.existing.folders | map(attribute='name') | list)"
            then:
              - id: create
                type: tool
                tool: imap_create_folder
                inputs:
                  folder_name: "{{ group.target_folder }}"
          - id: has_mails
            type: condition
            condition: "group.emails | map(attribute='email_id') | reject('in', steps.review.skip) | list | length > 0"
            then:
              - id: move
                type: tool
                tool: imap_move_email
                inputs:
                  email_ids: "{{ group.emails | map(attribute='email_id') | reject('in', steps.review.skip) | list }}"
                  target_folder: "{{ group.target_folder }}"
---

### Sort the inbox

Bulk work with a person in the loop, without code; the agent only suggests:

| Step | Shows |
|---|---|
| `existing` | a **tool step** without a model: `imap_list_folders` returns the folders as data |
| `suggest` | `email_manager` with the task `sort_suggestions` (skills `email_search`, `email_triage`): data, nothing moved |
| `review` | the suggestion as tables per folder; leave single mails out, or cancel |
| `each` | a loop per target folder: a condition creates it if it is new, then one `imap_move_email` with all its IDs (`map`/`reject` filters leave out the skipped ones) |

Moving needs no approval; nothing is deleted. Needs the IMAP settings of the
project's `.env`.
