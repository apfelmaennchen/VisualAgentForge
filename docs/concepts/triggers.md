# Triggers: flows that start themselves

A flow can start on a schedule, for every file dropped into a folder, for
every new mail, when a tool it watches finds something, when its secret
URL is called, when another flow's run ends, or when a document was
indexed, while VAF runs, with the inputs you give it:

```yaml
triggers:
  - id: weekly                # optional; default: its kind, numbered
    schedule: "0 7 * * 1"     # cron: Mondays at 7:00, this computer's time
    inputs: {client: miller}  # checked like the start form
    session: weekly-miller    # optional: all its runs in one session
  - every: 15m                # or an interval: 15m, 2h, 1d (at least 1m)
    catch_up: none            # missed runs: last (default) or none
  - folder: scans                # a folder of .forge/inbox: a run per new file
    pattern: "*.pdf"          # optional: which files (a list works too)
    move: true                # optional: move the file into the run (default: copy)
  - mail: VAF/Invoices        # or a mail folder: a run per new mail
    search: 'FROM "billing@acme.com"'   # optional IMAP search
    move_to: VAF/Done         # optional: where the mail goes once its run started
  - watch:                    # or a read-only tool, called every so often
      tool: generic_api_request
      args: {url: "https://api.example.com/stock/4711"}
      every: 15m
      when: "data.quantity < 10"
    inputs:
      article: "{{ data.id }}"
  - webhook: true             # or a secret URL: a run per call
    inputs:
      order: "{{ body.id }}"
  - after: write_invoice      # or when a run of another flow ends
    inputs:
      invoice: "{{ run.output.file }}"
  - knowledge: contracts      # or when a document of a knowledge folder is indexed
    inputs:
      document: "{{ file.path }}"
```

**In the editor** you don't have to write this by hand: *Edit* mode has a
**Triggers** section below the flow's description. *Add trigger* offers
the eight kinds; each card shows the fields of its kind, a preview in
words ("Mon–Fri at 08:00", "every new *.pdf file in inbox/"), and the
consistency check's messages for that trigger.

- **Pickers** where VAF knows the answer: common schedules next to the
  cron field, the project's flows for *after*, the read-only tools for a
  watch, the knowledge folders, the declared flow inputs.
- **Inputs of its runs:** *Add flow inputs* adds an entry for every
  declared input the trigger does not set yet. The `{}` menu inserts what
  the event offers: `data`/`item` for a watch, `body`/`query` for a webhook
  (and the keys of its example body), `run.…` after another flow,
  `file.…` for a knowledge document.
- The card's **id** is optional (default: its kind). The on/off state is
  kept under the id, so renaming a trigger switches it off.
- Switching triggers on and off, *Fire now* and the last fires stay in
  *Run* mode (Triggers panel), which shows a saved trigger right away.

## A knowledge folder

**A knowledge folder** (`knowledge: contracts`, `"."` for the whole
knowledge base, optionally `pattern: "*.pdf"`) starts a run per document
once it has been **indexed**, so the flow can already search and read it
with the knowledge tools: summarize it, classify it, note it in a
register.

- The inputs are templates on `file`: `file.path` (as the knowledge tools
  take it), `file.name`, `file.folder`, `file.language`, `file.chunks`,
  `file.size`.
- New or changed documents count; a **Rebuild** of the index (which
  indexes every file again) starts nothing, and neither do documents that
  failed to index. Documents indexed when you switch the trigger on are
  left alone. Indexing by `vaf knowledge reindex` counts too.
- One run after the other; ⚡ *Fire now* takes the most recently indexed
  document of the folder.

## After another flow

**After another flow** chains flows and gives a project an error flow.

- `after: write_invoice` starts this flow when a run of *write_invoice*
  ends; `status:` which ends count: `completed` (default), `failed`,
  `cancelled`, `any`, or a list. `after: "*"` means any other flow.
- **An error flow** is `after: "*"` with `status: failed`: it gets every
  failure of the project, e.g. to mail the error or note it for Trico.
- The inputs are templates on the run that ended: `run.flow_id`,
  `run.status`, `run.output` (its result), `run.error`, `run.results` (every
  step's result), `run.inputs`, `run.session_id`, `run.execution_id`.
- `share_session: true` runs it in the ended run's session: it sees that
  run's files (*Files of this run*) and, with `session_history`, its
  history.
- Ends are found in the project database every 5 seconds, so runs started
  from a terminal or cron (`vaf flow run`) count as much as runs of the
  UI; each end starts one run, one after the other. Ends before the
  trigger was switched on do not count; ⚡ *Fire now* takes the newest
  matching run, as if it had just ended.
- **No loops:** a run remembers the flows whose ends started it. A flow is
  not started again inside its own chain (A after B after A), a chain
  stops after 5 flows, and `after: "*"` never means the flow itself. A
  stopped chain is logged as skipped with the reason.

## A webhook

**A webhook** is a URL that starts the flow: a shop that reports an order,
GitHub that reports a push, Home Assistant, a script, a bookmarklet.

- Switching it on makes its URL, `…/api/v1/hooks/<secret>`, shown in the
  *Triggers* section with a copy button (and by `vaf triggers list`). The
  secret is the only thing that protects it: whoever has the URL can
  start the flow (with what the flow's inputs allow, nothing else). It
  stays the same when you switch the trigger off and on; *New URL* makes a
  new one and the old one stops working at once. Switched off, the URL
  answers 404 like any unknown one.
- The run's inputs are templates on the request: `body` (JSON as data,
  form fields as a dict, anything else as text), `query` (URL
  parameters), `headers` (without credentials like `Authorization` or
  cookies) and `text` (the raw body). A missing field is an error the
  sender sees (422) and the log shows; `{{ body.note | default('') }}`
  makes a field optional, `{{ body.get('customer', {}).get('name', '') }}`
  a nested one.
- POST by default; `webhook: {get: true}` also takes GET (bookmarklets:
  `…?url=…`, read as `{{ query.url }}`).
- **Signed senders:** `signature_header: X-Hub-Signature-256` and
  `signature_secret: GITHUB_WEBHOOK_SECRET` (a setting in the project's
  `.env`) check an HMAC-SHA256 of the body (`sha256=<hex>` or plain hex);
  a wrong signature is refused (401).
- **Repeated deliveries:** senders retry; `once_per:
  "headers['x-github-delivery']"` (or `body.id`) starts one run per event,
  a repeat gets 200 with `duplicate`.
- Each call starts its own run, in parallel (events are not refused while
  one runs; the [job places](../reference/configuration.md#app-settings)
  limit the model load), at most 30 a minute per trigger (429), bodies up
  to 1 MB (413). The sender gets 202 with the run's id.
- `example:` a sample body: the check fills the inputs with it, ⚡ *Fire
  now* sends it.
- **Reaching it:** VAF listens on this computer only. Senders on the same
  computer (scripts, Home Assistant on the same machine, a bookmarklet in
  your browser) call `http://localhost:8000/api/v1/hooks/…` directly.
  Senders on the internet need a tunnel or a reverse proxy that forwards
  **only `/api/v1/hooks/`** to VAF, e.g. Cloudflare Tunnel, Tailscale
  Funnel, ngrok or Caddy with a path rule; set `VAF_PUBLIC_URL` to its
  address so the shown URL is the public one. Never forward the whole
  server: the UI has no login.

## A watch

**A watch** covers every "when X happens in Y" that can be read: a stock
level (`generic_api_request`), a web page that changed (`scrape_website`),
new mails matching a search (`imap_read_emails`), rows of a table
(`search_tabular_file_rows`), knowledge hits.

- `tool` must be **read-only** (the [tool reference](../reference/tools.md)
  marks them) and need no approval with its `args`; the check refuses
  others. It is called every `every` (default `15m`, at least `1m`) with
  its `args` (in the editor: *Arguments of <tool>*, one field per
  argument, below the tool); its result is `data` (the data a flow's tool
  step gets, or its text).
- **`when`** (optional), a condition like in a flow's `condition` step:
  the flow starts when it **becomes** true, once; again only after it was
  false (stock below 10 starts one run, not one every 15 minutes). A
  condition that already holds when you switch the trigger on starts a run
  on the first look.
- **`items`** (optional), an expression giving a list (`data.entries`):
  a run per **new** item, in the order of the list (`list_files`: by
  name, not by when a file came); `item` is the element, `when` can test
  it. New items wait for the previous run and start as soon as it ended
  (checked every few seconds, without calling the tool again).
- **`once_per`** (optional): what makes two events the same, e.g.
  `item.id` (new entries) or `data.version` (a new release); default: the
  item itself, or the condition.
- **Without `when`**: the flow starts when the result **changed** (or a
  new item came); the first look after switching on is the baseline.
- `inputs` take templates on the result: `{{ data.id }}`, `{{ item.title }}`
  (a single `{{ … }}` keeps its type, a number stays a number).
- The *Triggers* section shows when it last looked and what the tool
  returned (or its error). ⚡ *Fire now* calls the tool once: with
  `items` it starts the next **new** item and counts it as seen, like a
  look (the next click takes the one after it); without, it starts a run
  if the condition holds now. Otherwise it says what the tool returned,
  which is how you find the right `when`.
- One run after the other; an event waits while the previous run goes on.

## A mail folder

**A mail folder** turns a gesture into a command: move a mail into
*VAF/Invoices* in your mail program, and a run starts with it.

- The mailbox is the project's (`IMAP_SERVER`, `IMAP_USER`,
  `IMAP_PASSWORD` in its `.env`, the same as for the mail tools). Switching
  the trigger on checks the connection and the folder; it stays off with
  the reason otherwise.
- The run gets the mail as inputs: `email_id`, `mail_folder`, `sender`,
  `to`, `subject`, `date`, `body` (the text, up to 20,000 characters) and
  `attachments` (a list of file names); the attachments are in the run's
  work folder. A flow that declares inputs gets the ones it declares (the
  check wants at least one), a flow without declared inputs gets all.
  With `email_id` and `mail_folder` its agents can use the mail tools
  (reply, move, flag), but only without `move_to`: that moves the mail as
  the run starts, and `email_id` (its number in `mail_folder`) no longer
  finds it. Its text and attachments are in the inputs already, so the
  flow needs no mail tool to read them (not `imap_download_attachments`).
- **Only proven senders** (`senders: you@example.com`, or `@example.com`
  for a whole domain, several as a list): a mail starts a run only if
  its sender is one of them **and** it carries a valid DKIM signature of
  the sender's domain. The From line is written by whoever sends the
  mail, so anyone can write `From: you@…`; the signature is made by the
  sender's mail provider and checked with the key in that domain's DNS
  (a subdomain may sign for its domain). Only that domain's DNS is asked:
  a signature of another domain counts for nothing, and one that covers
  only the first part of the text (`l=`) neither, since text appended to
  a real mail would still pass. A mail that fails starts
  nothing, leaves no attachment and stays in the folder; the Triggers
  section lists it as *skipped* with the reason ("Not signed", "No valid
  DKIM signature of example.com"). When DNS cannot be asked, the mail
  waits and is tried again on the next look. Forwarded mails and mailing
  lists often break signatures: they do not get in. A flow that acts on
  mails without a review step gets a warning of the check without
  `senders`, e.g. a mail chat with Trico.
- Only new mails: those in the folder when you switch the trigger on are
  left alone; mails that came while VAF was not running are processed when
  it runs again. Moving a mail into the folder counts as new. `search`
  narrows them (IMAP search: `FROM "…"`, `SUBJECT "…"`, `UNSEEN`).
- VAF looks every `poll` (default `2m`, at least `1m`) and reads without
  marking the mail read. Once its run started, `mark_read: true` marks it
  read and `move_to` moves it (a folder that is not there is created);
  that is written in the flow file, so it needs no approval. A run that
  cannot start leaves the mail where it is.
- One run after the other, as for folders; ⚡ *Fire now* runs the newest
  matching mail as a test, without marking or moving it.

## A folder

**A folder** is the scanner inbox or the Automator folder action: drop a
file in, a run starts with it.

- The run gets the file in its work folder, a copy or (`move: true`) the
  file itself, so the folder empties as files are done. Its name is the
  flow input `file` (another one with `input: scan`); declare it in the
  flow's `inputs`, the check says so otherwise. Tools then read it by that
  name, like a file attached in the chat.
- Filing it at the end is a `tool` step with `move_file`: `source: "{{
  inputs.file }}"`, `target_folder: "ablage/{{ steps.art.category }}"`
  (missing folders are created, nothing is overwritten). `list_files`
  gives the folders that exist, e.g. as the options of a decision.
- Only new files: those already in the folder when you switch the trigger
  on are left alone; files that arrived while VAF was not running are
  processed when it runs again. A file replaced by a new version counts as
  new.
- A file is taken once it stopped changing for a few seconds (a scan still
  being written waits); hidden files, office lock files (`~$…`) and
  unfinished downloads (`.part`, `.crdownload`) are ignored, sub-folders
  too.
- One run after the other: with ten files dropped at once, the next starts
  when the previous run ended or **waits for its review**: while you read
  one, the next runs up to its own review, so the model does not idle
  (with a fixed `session:` the next waits until the review was answered).
  The Triggers section shows how many wait. A run that cannot start (check errors)
  puts a moved file back and logs why; that file is not retried until it
  changes.
- The folder lies in the project's inbox `.forge/inbox` and is written
  relative to it: `folder: scans` watches `.forge/inbox/scans`, created
  when you switch the trigger on. Git ignores `.forge`, so scans and
  transcripts (private, and only passing through) never end up in the
  project's history. In Finder `.forge` is hidden (Cmd+Shift+. shows
  it); a scanner or a folder action is set up once anyway. ⚡ *Fire now*
  takes the oldest new file.
- **Nothing happens?** Switching on logs the full path watched and how
  many files there are left alone. A ⚡ *Fire now* without a new file
  says why: files seen (there before the switch, or done: drop a new
  one) and files `pattern` leaves out.

## Switching on, schedules, safety

- **Off until you switch it on.** The *Triggers* section of the run view
  (above *Inputs*, only for flows that have triggers) lists each trigger
  with a switch, its next time and what it did last; the switch is not in
  the file, so a flow copied or pulled from git never starts by surprise.
  ⚡ *Fire now* starts a test run with the trigger's inputs and session,
  on or off. A run a trigger starts is shown at once, with its result;
  a run you are on (running, in review) stays, and a note says so. From a terminal: [`vaf triggers`](../reference/cli.md).
  *Start* (▶) is one run and does not switch triggers on: a flow with
  triggers says so after a manual start ("1 of 1 on", "all off").
- **Schedule** is a standard cron expression (minute hour day month
  weekday; weekday 0 or 7 is Sunday, 1 Monday, names like `mon-fri` work
  too). **every** counts from the moment the trigger was switched on.
- **Only while VAF runs.** Missed times (VAF not running, the computer
  asleep): with `catch_up: last` the latest one runs when VAF runs again,
  with `none` it is logged as skipped. A time missed by less than 2
  minutes still runs, also with `none` (VAF was busy or just restarting,
  not away). For a computer where VAF is not
  running, schedule [`vaf flow run`](../reference/cli.md#scheduling) with
  cron instead.
- **One run at a time:** while the trigger's previous run is still going
  (running, paused, waiting for a review), the next time is skipped and
  logged with the reason. Triggers of a queue (folder, mail, watch, after,
  knowledge) do not wait for a review, only for a run still working.
- **Unattended approvals:** a tool that needs approval waits for you on
  the dashboard (*Waiting for you*) until `VAF_APPROVAL_TIMEOUT_SECONDS`;
  `auto_approve` on the agent lets a triggered flow send mail on its own.
- **Checked:** the consistency check reports an invalid schedule and
  inputs that do not fit the declared ones. A typo in a trigger's fields
  is an error, not ignored. Quote ids like `on`, `off`, `yes`: YAML reads
  them as true/false. A faulty trigger does not block the flow: it still
  runs by hand and by its other triggers; the faulty one's fires fail
  with the reason.
- **Where it shows:** the dashboard's *Triggers* lists the switched-on
  triggers of all flows (what each watches, its next time or last fire,
  files or mails waiting, a problem in red; a click opens the flow with
  its Triggers panel); every run a trigger started is in *Runs and chats*
  like any other. Changes to the file apply within half a minute.
- **Once per time, even with two VAFs:** a run is recorded under its
  planned time in the project database before it starts; a second VAF on
  the same project (or a `vaf` process) sees the record and skips it.

Typing `/flow` in the chat to start a flow is planned as a chat command
(roadmap D5); a model is not needed for that either
in the [triggers roadmap](../plans/triggers_roadmap.md).
