# Flow Triggers Roadmap

> Status: draft · Last update: 2026-09-30

This document plans **triggers**: what starts a flow besides a person
clicking *Run*. It collects the ideas from the brainstorming of 2026-09-29
and puts them in an order. The flow engine itself is planned in
[`flows_roadmap.md`](flows_roadmap.md), the project as a whole in
[`roadmap.md`](roadmap.md).

Comparison points: **Apple Automator / Shortcuts** (folder actions: drop a
file, something happens) and **n8n** (trigger nodes, webhooks, polling).
VAF's edge is not the number of connectors but that a trigger starts a flow
of local agents whose every step is a visible, versioned file and a session.

---

## 1. Principles

- **A trigger is part of the flow file.** `triggers:` in the flow's
  frontmatter, versioned with git, checked by the flow check like every
  other field. No trigger configuration hidden in the database.
- **A trigger only starts a flow.** Its event becomes the flow's declared
  **inputs**; everything else is the flow's work. A trigger never runs an
  agent or a tool on its own, except the read-only probe of `watch` (§4).
- **Unattended is the normal case.** A triggered run has nobody watching:
  approvals must wait somewhere visible, errors must be reported, and a
  burst of events must not start a hundred runs.
- **Nothing starts by surprise.** A new or changed trigger is off until a
  person switches it on in the UI; every trigger can be paused and fired
  by hand for a test.
- **Local first.** Polling and a local folder before cloud webhooks; VAF
  listens on localhost, so anything from outside comes through a tunnel or
  a reverse proxy the user sets up deliberately.

---

## 2. Where we stand

| Trigger | State |
|---|---|
| Manual: *Run* in the Flows view, the start form | ✅ |
| VAF API: `POST /api/v1/flows/{flow_id}/run` (the UI uses it) | ✅ |
| Terminal / cron / systemd timer: `vaf flow run` with locks and exit codes | ✅ ([CLI](../reference/cli.md)) |
| LLM tool call: Rufus's `start_flow` (with approval), `get_flow_run`, a session notice when the run ends | ✅ |
| Sub-flow: a `flow` step starts another flow | ✅ |

`start_flow` is already the universal trigger: anything an agent can notice
(a mail it reads, a file it sees, a user's request) can start a flow. What
is missing is everything that happens **while nobody chats**.

---

## 3. Trigger catalog

| Trigger | Event → inputs | Notes | Phase |
|---|---|---|---|
| `schedule` | time of the run | Cron expression or `every: 1h`; catch-up of missed runs on start | 1 |
| `folder` | the new file's path | New or changed file in a folder of the project (inbox of scans, exports); settle time so half-written files are not taken | 2 |
| `mail` | message id, sender, subject, attachments | New mail matching an IMAP search, **or a mail moved into a folder** (a human gesture: "move to *VAF/Invoices*" is the button) | 3 |
| `watch` | the probe's data | Generic polling: a tool on a schedule plus a condition (§4); covers foreign APIs, a DB field over a threshold, a web page that changed, RSS | 4 |
| `webhook` | the request body, mapped | One URL per flow and trigger, with a token; a mapping from the body to inputs; also for bookmarklets and "share to VAF" | 5 |
| `flow` | the other run's status and result | A flow finished or failed → start this one (chaining); an **error flow** per project for failed runs | 6 |
| `knowledge` | the file's path | A document was indexed (summarize it, classify it) | 6 |
| Chat command `/flow name` | form values | Start from the chat input without asking Rufus | 6 |
| `mqtt` | topic and payload | Home automation, sensors; the event bus of choice when a real one is needed | later |
| `calendar` | the event | ICS / CalDAV: before a meeting, prepare a brief | later |
| `idle` / night | – | Heavy runs when the machine is idle or at night (the GPU belongs to the user during the day) | later |
| VAF start | – | Catch-up is part of `schedule`; a plain "on start" trigger only if asked for | later |

**MCP is not a trigger.** MCP servers are a source of tools (planned in
the main roadmap); a flow step can use them, and `watch` can probe them.
Push events from outside belong to `webhook` or `mqtt`.

---

## 4. The generic `watch` trigger

Most "when X happens in system Y" wishes are polling in the end: n8n's
many trigger nodes mostly poll too. Instead of one trigger per system, one
generic trigger runs a **read-only tool** on a schedule and starts the flow
when a condition holds:

```yaml
triggers:
  - watch:
      every: 15m
      tool: generic_api_request
      inputs: {url: "https://api.example.com/stock/4711"}
      when: "data.quantity < 10"
      once_per: "data.id"
      flow_inputs:
        article: "{{ data.id }}"
        quantity: "{{ data.quantity }}"
```

- `tool`: any tool marked read-only (no approval needed); its `_json_output`
  result is `data`. Tools that write are refused by the flow check.
- `when`: a Jinja expression, the same syntax as flow conditions.
- `once_per`: a key; the flow starts once per value until the condition
  was false in between (the stock was refilled, then low again). Without
  it: once per change of the probe's result.
- `flow_inputs`: templates from `data` to the flow's declared inputs.
- A list result (`items: ...`) starts one run per new item: new rows of a
  table (with a watermark column), new RSS entries, new tickets.

The same mechanism serves a web page that changed (`scrape_website` + a
hash), a foreign API (`generic_api_request`), a DB field with a threshold
(a read-only database tool, still to be written), a file on a share. New systems then need a read-only tool, not a new trigger type.

---

## 5. Common requirements

Every trigger type needs the same machinery; it is built once in phase 1
and grows with each type.

- **Trigger service** in the server process: loads the `triggers:` of all
  flows of the open projects, runs schedules and probes on the event loop,
  starts runs through `FlowRunManager` like the UI does. Reloads when a
  flow file changes.
- **State in the project DB:** per trigger enabled/paused, last fire, last
  error, the dedupe keys already seen (`once_per`, processed files and
  mails), the watermark of `watch`.
- **Trigger log:** every fire and every skip with its reason ("condition
  false", "duplicate", "previous run still busy"), shown per flow; old
  entries pruned.
- **Concurrency:** one run per trigger at a time by default (`max_runs`),
  further events wait or are dropped (`on_busy: queue | skip`); a rate
  limit per trigger so a flood of mails cannot start a flood of runs.
- **Approvals in unattended runs:** the call waits on the dashboard (and as
  a notification) instead of being rejected as in the CLI; a timeout
  rejects it. `auto_approve` per agent stays the deliberate way to let a
  triggered flow send mail on its own.
- **Failures:** a failed triggered run shows on the dashboard; the error
  flow (phase 6) can report it by mail or chat.
- **Sessions:** a trigger names a session (`session: weekly-report`) or
  gets a new one per run, as `vaf flow run --session` does today.
- **UI:** in the Flows view a *Triggers* section per flow: the triggers
  with their state, a switch to enable or pause, *Fire now* for a test,
  the log. The dashboard lists the next scheduled fires.
- **Server as a service:** triggers only fire while VAF runs. Document
  running it as a login item (macOS launchd, systemd user unit, Windows
  task) and catch up missed schedules on start (`catch_up: last | all |
  none`).
- **CLI:** `vaf triggers list`, `vaf triggers fire <flow> [<trigger>]`
  for tests and scripts.

---

## 6. Phases

| Phase | Content | State |
|---|---|---|
| 1 | `triggers:` field + flow check, trigger service, state and log in the DB, enable/pause/fire in the Flows view, `schedule` with catch-up, approvals waiting on the dashboard | planned |
| 2 | `folder`: new files in a project folder (settle time, one run per file, moved to `done/` or marked seen) — the Automator folder action | planned |
| 3 | `mail`: IMAP search and "moved into a folder", attachments into the run's work folder | planned |
| 4 | `watch`: read-only tool + `when` + `once_per` + `flow_inputs`, list results with watermark | planned |
| 5 | `webhook`: URL per trigger with token, body → inputs mapping, docs for tunnels / reverse proxy | planned |
| 6 | `flow` events (chaining, error flow), `knowledge` indexed, `/flow` chat command | planned |
| later | `mqtt`, `calendar`, `idle` / night | open |

Each phase updates `docs/concepts/flows.md` (a *Triggers* section), the
CLI reference and this table.

---

## 7. Open questions

- **Where the service runs** when several projects are open: one scheduler
  for all, triggers of closed projects paused?
- **The CLI and the server at once:** a schedule in the server and a cron
  job for the same flow; the existing lock file covers the session, but
  should the docs recommend one or the other?
- **Mail "seen" state:** keep it in VAF's DB, or set an IMAP flag or
  keyword (visible in the mail client, survives a new project DB)?
- **Folder trigger outside the project** (a Downloads folder): only through
  `path_resolver`'s allowed roots, or not at all?
- **Webhook security:** token in the URL or a header, HMAC for services
  that sign (GitHub, Stripe), and whether a webhook can ever be on without
  `VAF_HOST` opened deliberately.
- **Idle detection** across macOS, Linux and Windows without new
  dependencies.
