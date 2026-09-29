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
output: result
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

  # 3. Code turns the suggestion into a table for the review
  - id: overview
    type: script
    script: overview
    execution_mode: python
    inputs:
      suggestion: "{{ steps.suggest }}"
      existing: "{{ steps.existing }}"

  # 4. You check the list; IDs you name stay in the inbox
  - id: review
    type: hitl
    message: "Suggested sorting of {{ steps.overview.count }} mails. Move them like this?"
    show: "{{ steps.overview.table }}"
    form:
      - name: decision
        type: choice
        options: [move, cancel]
      - name: skip
        type: list
        label: Leave these IDs in the inbox
        required: false

  # 5. Only after "move": tool steps in loops, one call per folder
  - id: route
    type: condition
    condition: "steps.review.decision == 'move'"
    then:
      - id: plan
        type: script
        script: plan
        execution_mode: python
        inputs:
          suggestion: "{{ steps.suggest }}"
          skip: "{{ steps.review.skip }}"
          existing: "{{ steps.existing }}"
      - id: create_folders
        type: loop
        over: "{{ steps.plan.create }}"
        item_var: folder
        concurrency: 1
        steps:
          - id: create
            type: tool
            tool: imap_create_folder
            inputs:
              folder_name: "{{ folder }}"
      - id: move
        type: loop
        over: "{{ steps.plan.moves }}"
        item_var: group
        concurrency: 1
        steps:
          - id: move_group
            type: tool
            tool: imap_move_email
            inputs:
              email_ids: "{{ group.email_ids }}"
              target_folder: "{{ group.target_folder }}"

  - id: result
    type: script
    script: result
    execution_mode: python
    inputs:
      suggestion: "{{ steps.suggest }}"
      review: "{{ steps.review }}"
      existing: "{{ steps.existing }}"
---

### Sort the inbox

Bulk work with a person in the loop; the agent only suggests:

| Step | Shows |
|---|---|
| `existing` | a **tool step** without a model: `imap_list_folders` |
| `suggest` | `email_manager` with the task `sort_suggestions` (skills `email_search`, `email_triage`): data, nothing moved |
| `overview` | inline Python: a table of the suggestion, new folders marked |
| `review` | you check the table, leave single mails out, or cancel |
| `create_folders`, `move` | **loops over tool steps**: missing folders are created, then one `imap_move_email` per folder |
| `result` | inline Python: what was moved where |

Moving needs no approval; nothing is deleted. Needs the IMAP settings of the
project's `.env`.

```python
def _folders(existing):
    """Folder names from imap_list_folders' text ('- Name (Trash)')."""
    names = set()
    for line in str(existing).splitlines():
        if line.startswith("- "):
            name = line[2:]
            if name.endswith(")") and " (" in name:
                name = name[: name.rindex(" (")]
            names.add(name.strip())
    return names


def _groups(suggestion, skip):
    """Target folder -> email IDs, without the ones to leave in the inbox."""
    skipped = {str(i).strip() for i in (skip or [])}
    groups = {}
    for move in (suggestion or {}).get("moves", []):
        ids = [str(e["email_id"]) for e in move.get("emails", []) if str(e["email_id"]) not in skipped]
        if ids:
            groups.setdefault(move["target_folder"], []).extend(ids)
    return groups


def overview(suggestion, existing):
    known = _folders(existing)
    rows, count = [], 0
    for move in suggestion.get("moves", []):
        folder = move["target_folder"] + ("" if move["target_folder"] in known else " *(new)*")
        for mail in move.get("emails", []):
            count += 1
            rows.append(f"| {folder} | {mail['email_id']} | {mail['sender']} | {mail['subject']} | {move['reason']} |")
    kept = [f"{m['email_id']} · {m['sender']} · {m['subject']}" for m in suggestion.get("keep", [])]
    table = "| Folder | ID | From | Subject | Why |\n|---|---|---|---|---|\n" + "\n".join(rows)
    if kept:
        table += "\n\n**Stays in the inbox:**\n" + "\n".join(f"- {k}" for k in kept)
    return {"table": table, "count": count}


def plan(suggestion, skip, existing):
    groups = _groups(suggestion, skip)
    known = _folders(existing)
    return {
        "create": sorted(f for f in groups if f not in known),
        "moves": [{"target_folder": f, "email_ids": ids} for f, ids in groups.items()],
    }


def result(suggestion, review, existing):
    if review.get("decision") != "move":
        return "Nothing moved: the sorting was cancelled."
    groups = _groups(suggestion, review.get("skip"))
    if not groups:
        return "Nothing to move."
    new = sorted(set(groups) - _folders(existing))
    lines = [f"- **{folder}**: {len(ids)} mail{'' if len(ids) == 1 else 's'}" for folder, ids in groups.items()]
    return "Moved:\n" + "\n".join(lines) + (f"\n\nNew folders: {', '.join(new)}" if new else "")
```
