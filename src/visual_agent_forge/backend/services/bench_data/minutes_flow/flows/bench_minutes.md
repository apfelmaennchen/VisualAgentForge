---
name: Tasks from a meeting (bench)
description: The reference flow of `vaf bench-flow`; every task of a transcript in one call, a review of the list, one mail draft per person, an overview. Nothing is sent.
session_history: false
inputs:
  - name: transcript
    type: textarea
    label: Transcript
output: overview
steps:
  # 1. One call over the whole transcript: it sees the summary and the turns
  #    it corrects at once (parts lose that, measured 2026-11-06)
  - id: extract
    type: agent
    agent_id: meeting_extractor
    task_id: extract_meeting_tasks
    inputs:
      transcript: "{{ inputs.transcript }}"

  # 2. The list as the person edits it: one task a line
  - id: listing
    type: script
    script: listing
    execution_mode: python
    inputs:
      tasks: "{{ steps.extract.tasks }}"

  - id: review
    type: hitl
    message: "{{ steps.listing.count }} tasks found. Correct the list (one task a line: person | task | until; 'offen' for nobody), then go on."
    form:
      - name: tasks
        type: textarea
        label: Tasks
        default: "{{ steps.listing.text }}"

  # 3. The list as the person left it, per person; the open ones apart
  - id: grouped
    type: script
    script: grouped
    execution_mode: python
    inputs:
      text: "{{ steps.review.tasks }}"

  # 4. One short mail per person, a step each
  - id: mails
    type: loop
    over: "{{ steps.grouped.people }}"
    item_var: person
    on_error: collect
    steps:
      - id: mail
        type: agent
        agent_id: meeting_mailer
        task_id: draft_task_mail
        inputs:
          who: "{{ person.who }}"
          tasks: "{{ person.tasks }}"

  - id: overview
    type: script
    script: overview
    execution_mode: python
    inputs:
      grouped: "{{ steps.grouped }}"
      mails: "{{ steps.mails }}"
---

```python
OPEN = "offen"


def listing(tasks):
    lines = []
    for task in tasks or []:
        who = (task.get("who") or "").strip() or OPEN
        until = (task.get("until") or "").strip()
        lines.append(" | ".join([who, (task.get("what") or "").strip()] + ([until] if until else [])))
    return {"text": "\n".join(lines), "count": len(lines)}


def grouped(text):
    people, open_tasks = {}, []
    for line in (text or "").splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 2 or not parts[1]:
            continue
        task = parts[1] + (f" (bis: {parts[2]})" if len(parts) > 2 and parts[2] else "")
        if parts[0].lower() in ("", OPEN):
            open_tasks.append(task)
        else:
            people.setdefault(parts[0], []).append(task)
    return {"people": [{"who": who, "tasks": "\n".join(f"- {t}" for t in tasks)} for who, tasks in people.items()],
            "open": open_tasks}


def overview(grouped, mails):
    lines = ["Tasks per person:"]
    for person in grouped["people"]:
        lines.append(f"{person['who']}:\n{person['tasks']}")
    lines.append("Open: " + ("; ".join(grouped["open"]) or "none"))
    drafted = [m for m in mails or [] if isinstance(m, dict) and m.get("body")]
    lines.append(f"Mail drafts: {len(drafted)} of {len(grouped['people'])}")
    return "\n\n".join(lines)
```

### Tasks from a meeting (bench)

The flow `vaf bench-flow` runs with each model: the extraction is the step
that judges (merging, corrections, hand-overs, tasks nobody took on), the
mails are many short steps. The bench answers the review with the list as
it stands, as a person who changes nothing.
