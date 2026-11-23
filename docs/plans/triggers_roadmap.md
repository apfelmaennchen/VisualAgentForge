# Flow Triggers Roadmap

> Status: phases 1–6 done · Last update: 2026-09-30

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
| LLM tool call: Trico's `start_flow` (with approval), `get_flow_run`, a session notice when the run ends | ✅ |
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
| Chat command `/flow name` | form values | Start from the chat input without asking Trico; moved to the main [roadmap](roadmap.md) as D5 *Chat commands* (not a trigger, and more commands will come) | – |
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
      args: {url: "https://api.example.com/stock/4711"}
      when: "data.quantity < 10"
    inputs:
      article: "{{ data.id }}"
      quantity: "{{ data.quantity }}"
```

(As built in phase 4: the tool's arguments are `args`, the flow's inputs
the trigger's usual `inputs`, with templates on the result.)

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
  flows of the open projects, runs schedules and probes on the event loop
  (APScheduler, see §6), starts runs through `FlowRunManager` like the UI
  does. Reloads when a flow file changes.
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
  task) and catch up missed schedules on start (`catch_up: last |
  none`).
- **CLI:** `vaf triggers list`, `vaf triggers fire <flow> [<trigger>]`
  for tests and scripts.

---

## 6. Runtime: process, scheduler, threads

Decided on 2026-09-30, after a review of how VAF uses its event loop and
threads.

### One server process, on purpose

VAF runs as **one** uvicorn process with **one** event loop, and stays so:
no `--workers N`.

- NiceGUI supports a single process only: the UI's state and websockets
  live in it.
- The in-process registries (`broadcaster`, `approval_registry`,
  `flow_run_manager`, `ingestion_tracker`, the event bus) assume it: with
  several workers a live stream could attach to worker A while the job
  runs on worker B, and an approval would never reach the job waiting for
  it.
- It would not be faster: the model calls are the bottleneck, served by
  one Ollama and usually one GPU.

If a split is ever needed, it is a UI/API process plus **one** engine
process (jobs, flows, triggers), not N identical workers. The
[configuration page](../reference/configuration.md#under-the-hood) says so.

### Still safe with more than one process

A second process exists already: `vaf flow run` from cron works on the
same project DB (SQLite in WAL mode, lock files per flow and session), and
two VAF servers on different ports can open the same project. So a trigger
fires through a **fire key** in the DB: `INSERT` of (trigger, planned time)
into the trigger log under a unique constraint. The process whose insert
succeeds starts the run, every other one skips. No lease, no heartbeat; the
same table is the trigger log of §5.

### Scheduler: APScheduler 3

| Option | Verdict |
|---|---|
| **APScheduler 3.11** | ✅ Mature; no dependency beyond `tzlocal` (already installed); cron and interval triggers, time zones, daylight saving. Used for its triggers, see below |
| APScheduler 4 | ❌ Alpha for years, different API; its multi-worker coordination is not needed (see above) |
| Celery beat, Huey, arq, RQ | ❌ Need Redis or another broker: not local-first |
| `croniter` / `cronsim` + our own loop | Possible, but that is the wheel we do not reinvent |
| OS scheduler (cron, launchd, Task Scheduler) + `vaf flow run` | Works today; different per system, invisible in the UI. Stays the answer for "VAF is not running" |

How it is used (built in phase 1, with one change to the plan):

- **APScheduler's triggers, our own loop.** Its scheduler does not tell a
  job which planned time it runs for, and the fire key and the catch-up
  need exactly that. So `CronTrigger`/`IntervalTrigger` do the arithmetic
  (cron fields, time zones, daylight saving) and a small asyncio task per
  switched-on trigger sleeps until the next time (at most 60 s at a time,
  so a sleeping computer or a changed clock does not shift it). Found on
  the way: APScheduler 3 counts weekdays from Monday = 0, so `0 7 * * 1`
  would fire on Tuesdays; weekday numbers are turned into names first.
- **Triggers in memory only, rebuilt from the flow files** on start, when a
  flow file changes and when a trigger is switched (the flow files and the
  switches are checked every 30 s). The flow file stays the single source
  of truth.
- **Our own tables:** `trigger_states` (on/off, switched on at, last
  planned time) and `trigger_fires` (the log, unique per trigger and
  planned time: the fire key).
- **Catch-up from our table:** the latest missed time since the last
  planned one (at most 35 days back); `catch_up: last | none`. `all` was
  left out: with one run at a time it would start one and skip the rest.
- **One run at a time:** the trigger's previous run (running, paused,
  waiting for a review) makes the next time a logged skip.
- **The other types reuse it:** `watch` and `mail` (IMAP polling) are
  interval loops like `folder`, which polls every 5 s (phase 2: simpler
  than `watchfiles` and the same everywhere; `watchfiles` stays an option
  if a folder ever needs to react faster).

### Threads and the event loop

How it works today: the ReAct orchestrator is synchronous (Ollama calls,
tools), so a job runs it in a worker thread (`asyncio.to_thread`); tools run
synchronously in that thread; stream events and the flow tools' calls go
to the server loop with `run_coroutine_threadsafe`; cancellation is
cooperative (`threading.Event`, checked between steps). A model call
blocks for seconds to minutes, so a thread per job is the honest model and
stays.

Found in the review:

- ✅ **Sub-agents ran on a loop of their own** (`run_async_sync`: a thread
  with `asyncio.run`). Their stream events went into queues of the server
  loop without waking it, so the UI saw a sub-agent's steps only when
  something else woke the loop, and *Stop* on the caller did not reach the
  sub-agent: the caller's thread waited for its end. Async tools now run
  on the job's server loop and are cancelled with their job (tests in
  `tests/test_tool_sub_agent.py`).
- ✅ **One thread pool for everything.** `to_thread` uses the default
  executor, `min(32, CPUs + 4)` threads (8 on four cores). Jobs that last
  minutes (a sub-agent holds two threads: its caller's and its own),
  parallel loop passes and indexing take them; short calls (saving a flow
  run's state, a DB read of an endpoint) then queue behind them and the UI
  stalls. Triggers add unattended runs. Now: at most
  `VAF_MAX_PARALLEL_JOBS` (4) agent turns run at once, in a thread pool of
  their own; the next ones wait in order and say so in the chat and on the
  dashboard (*queued*). A sub-agent runs in its caller's place, since a
  place of its own could deadlock (every place held by a caller waiting
  for its sub-agent). Tests in `tests/test_job_slots.py`.

---

## 7. Phases

| Phase | Content | State |
|---|---|---|
| 0 | Runtime review (§6): ✅ sub-agents on the server loop; ✅ *one process* in the docs; ✅ job places (`VAF_MAX_PARALLEL_JOBS`) with their own thread pool and a visible queue | ✅ |
| 1 | APScheduler 3 triggers, `triggers:` field (`schedule`, `every`) + flow check, trigger service, state and log in the DB, switch / Fire now / last fires in the Flows view, next times on the dashboard, `vaf triggers`, catch-up, approvals waiting on the dashboard | ✅ |
| 2 | `folder`: new files in a project folder (settle time, a run per file one after the other, copied or moved into the run's work folder, files seen in `trigger_seen`, baseline when switched on) — the Automator folder action. Polled every 5 s instead of `watchfiles`: the same on every system and on network drives, and it finds files that came while VAF was off | ✅ |
| 3 | `mail`: IMAP folder, optional search, a run per new mail (fields as inputs, attachments into the run's work folder), one after the other; new = UID above the cursor (`UIDVALIDITY:last UID`), a recreated folder starts over; `mark_read`, `move_to` once the run started. Polled (`poll`, default 2m); IMAP IDLE and "mail as a command" (parsing the subject) later | ✅ |
| 4 | `watch`: a read-only tool (new `read_only` flag on tools; needing no approval is not enough) every `every`; `when` fires on the edge (false → true, once until false again), `items` + `once_per` a run per new item, without `when` on a changed result (cursor = fingerprint, swapped atomically); inputs as templates on `data`/`item`; Fire now says what the tool returned. Also: trigger problems no longer block the flow's runs | ✅ |
| 5 | `webhook`: secret URL per trigger (`/api/v1/hooks/<token>`, kept across off/on, New URL), inputs as templates on `body`/`query`/`headers`, optional HMAC signature (secret from the project `.env`), `once_per` against repeated deliveries, parallel runs, 30 calls/min, 1 MB; `VAF_PUBLIC_URL`, docs for tunnels and reverse proxies (forward only `/api/v1/hooks/`); the token never in the access log | ✅ |
| 6 | `after` (flow events): a run per end of another flow (`status`), `after: "*"` for an error flow, inputs from `run.output`/`run.error`, `share_session`; ends found in the project DB (server, `vaf`, other servers alike), the run's `chain` against loops (max. 5). `knowledge`: a run per document of a knowledge folder once indexed, new or changed (path, size, time: a rebuild starts nothing). `/flow` moved to the roadmap (D5) | ✅ |
| 7 | Trigger editor: a *Triggers* section in the flow editor, a card per trigger with the fields of its kind, pickers (cron presets, flows, read-only tools, knowledge folders, declared inputs), a preview in words, the check's messages on the card, `{}` menus for the event's values | ✅ |
| later | `mqtt`, `calendar`, `idle` / night | open |
| later | **Mail from a verified sender** (idea 2026-11-23, small): an option on a `mail` trigger, e.g. `require_dkim: true`, fires only for mails whose `Authentication-Results` header (written by the receiving mail server) says `dkim=pass` for the domain of the `From` address; others are skipped and said so in the trigger's last fires. A forged sender is then not enough, e.g. for a flow that talks with Trico by mail (his answers go to a fixed address; acting still asks in VAF). Open: servers that write no such header (say so when the option is on), several `Authentication-Results` lines (only the receiving server's own, by its `authserv-id`). PGP signatures are not planned | open |

Each phase updates `docs/concepts/flows.md` (a *Triggers* section), the
CLI reference and this table.

---

## 8. Open questions

- **Where the service runs** when several projects are open: one scheduler
  for all, triggers of closed projects paused?
- **The CLI and the server at once:** a schedule in the server and a cron
  job for the same flow; the fire key and the lock file keep them from
  running twice, but should the docs recommend one or the other?
- **Mail "seen" state** (phase 3: a UID cursor in VAF's DB): also set an
  IMAP keyword (visible in the mail client, survives a new project DB)?
- **Folder trigger outside the project** (a Downloads folder, a scanner's
  network share): phase 2 allows folders of the project only. Allowed
  roots named in the app `.env`, or a symbolic link into the project
  (refused today: the folder must resolve inside the project)?
- **Webhook security** (phase 5: token in the URL, generic HMAC-SHA256):
  Stripe's signature scheme (`t=…,v1=…` over timestamp and body) and
  replay windows; file uploads (multipart) as files in the run.
- **Idle detection** across macOS, Linux and Windows without new
  dependencies.
