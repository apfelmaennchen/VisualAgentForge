# Release test plan

The whole product, along the ways a user takes: install, first steps, the
template flows, safety, what happens when things go wrong, and VAF running
for days. Written for testers who do not know VAF; no knowledge of its
code is needed. The automated tests (about 1,600, on Linux, macOS and
Windows) check the code without a model; this plan checks what only a
person with real models, real files and real time can see.

The [test plan](test_plan.md) next to this one follows the latest changes
in detail; this one is run before a release, ideally by someone who did
not build VAF.

**How to use it**

- Each check says what to do and, after →, what should happen. Tick it
  (`[x]`) when it does; when it does not, write down what happened instead
  (a screenshot, the lines of `~/VisualAgentForge/log/vaf.log` around it).
- Note your setup once, at the top of your report (see the end): system,
  GPU and memory, Ollama version, models.
- Sections are independent; A-C first if you start from nothing.
- Use the **default model** (`gemma4:12b`) unless a check says otherwise:
  what a new user gets is what is tested.

**The minimal run** (about two hours, one person, the default model):
when there is no time for the whole plan, these checks cover what a new
user does first and what changed most lately. Each points to its
section for the details.

- [ ] **Install** (A): the README's *Quickstart* on a computer or account
      without VAF → `vaf -h` works in a new terminal, `vaf --version` names the version.
- [ ] **First start** (B): the size question, *Standard* → `.env` has the
      models, missing ones are pulled, http://localhost:8000 opens;
      `vaf setup` shows every model with ✔.
- [ ] **A project** (C 1): ➕ creates it; the agents under
      `projects/<name>/agents/` carry the comment block for gemma4 and qwen4.
- [ ] **Trico** (C 2): answers; remembers your name in a new chat.
- [ ] **Invoice** (C 3): stops at the review with the items as a table,
      *create* gives a PDF in the work folder.
- [ ] **Documents** (C 4, G): a PDF into Knowledge, update the index, Trico
      finds a passage and names the file.
- [ ] **Build a flow** (F): in a new, empty flow the builder panel with "read
      `notes.txt`, summarize it, show me the summary for a check" and
      `file: notes.txt` as example input (a short text file in
      `.forge/workbench/`) → a flow with 0 errors and a trial line, in
      the editor after *Take over all*; it runs.
- [ ] **A review edited** (D): in the flow just built or a template flow
      with a list in its review, change one line and leave a field empty →
      the steps after it use the changed line; nothing fails on the empty
      field.
- [ ] **A trigger** (C 7): a schedule two minutes ahead on a template flow
      → it runs once by itself; switch it off.
- [ ] **Safety** (H): a mail or delete tool step asks before it runs; with
      `ALLOW_CLOUD_MODELS` unset a cloud model is refused.
- [ ] **When things go wrong** (L): stop Ollama during a chat → a clear
      message, no hang; start it again → the next turn works.
- [ ] **Another embeddings model** (G): set `VAF_DEFAULT_EMBEDDINGS_MODEL`
      to `qwen3-embedding:0.6b`, restart, *Update index* on all folders →
      every file indexed again, the search works; set it back.
- [ ] **Command line** (J): `vaf flow run proofread_text -i text="Das ist
      ein test."` → the corrected text.
- [ ] **Report** (end of this page): setup, what failed, what was unclear.

| Section | About | Time |
|---|---|---|
| A. Installation | a computer without VAF | 20 min + downloads |
| B. First start and setup | models, banner, `vaf setup` | 15 min |
| C. The README walkthrough | the nine steps of *Your first run* | 60 min |
| D. Template flows | every flow a new project brings | 60 min |
| E. Trico and the chat | memory, delegation, files | 30 min |
| F. Building agents, tasks, skills | the builders and inspectors | 30 min |
| G. Knowledge base | formats, scans, web pages, search | 45 min |
| H. Safety | approvals, local only, secrets, cloud models | 30 min |
| I. Triggers in practice | flows that start themselves | 45 min, plus a day |
| J. Command line | `vaf` | 20 min |
| K. Updating | an older project and VAF version | 20 min |
| L. When things go wrong | Ollama away, model missing, restarts | 30 min |
| M. Long runs and large data | a big book, days of triggers | a day, mostly waiting |
| N. Platform details | Windows, macOS, paths | 20 min per system |

---

## A. Installation

On a computer (or a fresh user account) without VAF; Ollama may be there.

- [ ] Follow the README's *Quickstart* for your system word by word: uv,
      `uv tool install git+https://github.com/apfelmaennchen/VisualAgentForge.git`,
      `visual-agent-forge` → no step needs anything the README does not
      say (no Python install, no compiler, no admin rights).
- [ ] Without Ollama installed → VAF starts, says clearly that Ollama does
      not answer and where to get it; it does not crash.
- [ ] The install takes how long, how much disk? (Write it down.)
- [ ] `vaf -h` in a new terminal → the command is found and lists
      `flow`, `knowledge`, `triggers`, `setup`, `tools`.

- [ ] (Optional, Linux, a second user account) *Several people on one
      computer* in *Getting started*, step by step: installed once with
      `UV_TOOL_DIR`/`UV_TOOL_BIN_DIR`, each account its own port and user
      service → both VAFs run at once, each sees only its own projects;
      the systemd service starts again after a reboot without a login.

## B. First start and setup

- [ ] First start in a terminal → it offers the sizes *Small*,
      *Standard*, *Large* (with the models of each) and *Custom*; Enter
      takes *Standard* (`gemma4:12b`, no `VAF_BUILDER_MODEL` in `.env`).
- [ ] *Large* → `.env` has `VAF_DEFAULT_MODEL=gemma4:26b` and
      `VAF_BUILDER_MODEL=qwen3.8:27b`; it offers to pull both; *Build a
      flow* then drafts with qwen3.8:27b (its run record names the model).
- [ ] *Custom* → it asks for the chat, builder, vision and embeddings
      model, lists the models already in Ollama with what they can do,
      suggests `gemma4:12b` and `qwen3-embedding:4b`.
- [ ] *Custom* with `qwen4` as chat model → after the choice a line says
      the agents of a new project carry options measured for qwen4 as
      comments; with `gemma4:12b` no such line; with a model nobody
      measured (e.g. `mistral`) that its agents run with its model file's
      values.
- [ ] Choose an embeddings model as chat model → VAF questions the choice
      before saving it.
- [ ] Missing models → it offers to pull them (`Pull gemma4:12b now?`) and
      shows progress; after the download VAF starts.
- [ ] http://localhost:8000 opens on the dashboard; a second start goes
      there without questions.
- [ ] Remove a model in Ollama (`ollama rm`) and start again → the UI
      shows a banner with a *Pull* button; pulling there works and the
      banner goes.
- [ ] `vaf setup` → Ollama's version and every configured model with ✔ or
      ✘; with Ollama older than v0.35 a warning that decision steps need
      v0.35; `--with-decisions` pulls `nimble`.
- [ ] `vaf setup --models` → asks for the models again; the choice lands
      in `~/VisualAgentForge/.env`.
- [ ] After the first start `~/VisualAgentForge/.env.example` lists the
      settings by topic; copy one line (e.g. `# VAF_HISTORY_TURNS=5` as
      `VAF_HISTORY_TURNS=3`) into `.env`, restart → it applies, the
      example is rewritten, `.env` is unchanged.

## C. The README walkthrough

The nine steps of *Your first run* in the README, exactly as written, with
`gemma4:12b`. Note the time from opening the browser to the first PDF
invoice: the README promises about fifteen minutes.

- [ ] **1. Project** → ➕ creates it; `~/VisualAgentForge/projects/<name>/`
      exists with `agents/`, `tasks/`, `skills/`, `flows/`, `knowledge/`,
      `.env.example` and a git history (`git log` shows a first commit).
- [ ] **2. Trico** → answers; tell him your name and job, open a new
      browser tab later and ask what he knows about you → he remembers.
- [ ] **3. Invoice** → the run stops with the items as a table; *create*
      → a PDF under *Documents*, the preview opens; sums, VAT and due date
      are right; *Language* `de` gives a German invoice.
- [ ] **4. Documents** → upload a PDF, update the index (🔍), ask Trico
      about it → he answers from the document and names it; *Summarize a
      document* gives part summaries and an overview.
- [ ] **4b. Web page** → globe icon, a Wikipedia URL → a file in
      `knowledge/web/` with the article's headings; Trico answers a
      question about it.
- [ ] **5. Weekend trip planner** → routes and weather per place, a table
      with ☀️/🌧️ at the review step; your choice leads to an indoor or
      outdoor day plan.
- [ ] **6. Decision** (Ollama v0.35+, `nimble`) → *Triage a message*
      routes the default message on its own (billing, urgent, annoyed);
      a vague message ("Something is wrong with my account") comes to you
      with the probabilities shown and the model's guess pre-selected.
      *Compare decision and agent* shows both answers side by side.
- [ ] **7. Trigger** → in *Edit*, add a schedule two minutes ahead to a
      flow, save, switch it on in the Flows view → the dashboard shows it
      under *Scheduled*; the run starts on time and lands in the history.
- [ ] **8. Own agent** → *Agents › Edit*, describe an agent ("reads a CSV
      of orders and answers questions about them") → the builder writes
      it, *→ Agent inspector*, *Save*; chat with it about a CSV you attach.
- [ ] **9. Mail** (optional, a test mailbox) → IMAP/SMTP in the project's
      `.env`; *Sort the inbox* suggests folders as a table; *Answer an
      email* drafts a reply and waits for your approval before sending.
- [ ] Every file you created is Markdown in the project folder; `git log`
      in the project shows your changes.
- [ ] Anything in the walkthrough unclear, missing or different from the
      screen? (Write it down: this is the most valuable finding.)

## D. Template flows

Each flow a new project brings, with its default inputs first, then with
your own data. For each: it runs to the end, the result in the inspector
makes sense, and the steps can be opened and read.

- [ ] **Write an invoice**: items in your own words (`2 days workshop at
      800`, `hotel 2 nights 120 each`) → items, sums and VAT right.
- [ ] **Sort the inbox** (test mailbox): suggestions as a table, nothing
      moved before you confirm; moved mails are where the table said.
- [ ] **Answer an email**: the draft fits the mail and your intent; *Reject*
      with a note → a new draft that follows the note.
- [ ] **Personal serial letters**: the contact list is a file input, its
      default the example list in the workbench (`examples/contacts.csv`) →
      one PDF per
      contact, each with its personal line; the review shows them first.
- [ ] **Research with review**: a topic of yours → sources, a review step,
      the condition picks the next step after your decision.
- [ ] **Summarize a document**: a long PDF (50+ pages) → finishes; the
      overview covers the whole document, not only its start.
- [ ] **Collect sources**: a topic and three specific queries → a review
      with one row to tick per page (title, kind, reason; the useful ones
      ticked); keep two, they are in
      `knowledge/<folder>/` and found by a search a minute later. A kept URL
      that does not load is named in the result and waits as a placeholder
      in *Knowledge › Files*; *Upload file* there with the file downloaded
      by hand keeps its URL (so does the folder's upload dialog with
      *Source URL* filled in). Run it again with *Also scholarly papers*: papers from
      OpenAlex among the rows (their PDF links), the two kept before named as
      left out.
- [ ] **Synthesize documents**: a folder with 3–4 indexed papers and a
      question → a dossier citing every paper by file name; the
      contradictions and open questions are about the content.
- [ ] **Bibliography**: the same folder → one line per paper with authors,
      year and title as on its first page, the URL and day for those added
      from a URL; check two entries against the PDFs. With a copy of one
      PDF under another name (`a_` before it) → a review first: the copy
      ticked as duplicate; submit → it is gone from *Knowledge › Files*,
      the list names it under *Removed*; the kept files with a reason show
      "needs attention" in *Knowledge › Files*. Fix one with the pencil
      (title from its chunks), run again → its entry has your title, no ⚠.
- [ ] **Weekend trip planner**: places far apart and one that does not
      exist → the unknown place is reported, not invented.
- [ ] **Triage a message** and **Compare decision and agent**: three
      messages of your own (clear, vague, another language).
- [ ] **Arbeitszeugnis prüfen** (German references): a good and a weak
      reference, pasted and as PDF → a report with a grade per sentence that
      a person who knows references agrees with; *Zeugnis anpassen* brings the
      sentences to a target grade, up or down, without inventing facts.
- [ ] **New project with example packs**: the dialog lists the packs; a
      project with none, one and several packs; `vaf examples add/update`.
- [ ] **Proofread a text**: a text with typos (German and English) → only spelling, grammar and
      punctuation changed, each change listed.
- [ ] **Arbeitszeugnis – redigieren** (alone or from the check): a
      Zwischenzeugnis to an Endzeugnis, section by section; nothing lost,
      the grading unchanged, the closing in the target grade.
- [ ] A run stopped with *Stop* in the middle → it ends as cancelled;
      *restart from a step* continues from there with the earlier results.

## E. Trico and the chat

- [ ] A question that needs a tool (weather, a web search) → the tool call
      shows live, the answer uses its result.
- [ ] Attach a PDF and an image (📎) → he reads both; the book icon puts
      the PDF into the knowledge base and says so.
- [ ] A job for a specialist ("sort my last 10 mails") → he hands it to
      the mail agent; its steps show in the chat.
- [ ] *Stop* during a long answer → it stops at once; the next question
      works.
- [ ] Reload the page during an answer → the answer goes on and is shown
      when it ends.
- [ ] Ask him about VAF itself ("how do I start a flow every Monday?") →
      he answers from the documentation and names the page; he loads
      a section of a long page, not all of it (his context bar stays
      under half).
- [ ] A session with 30+ turns → older turns are still found when you
      refer to them ("what did I say about X at the start?"); the answers
      do not get slower turn by turn (the *Prefill* pace under most
      answers stays far above the model's reading pace: Ollama's cache).
- [ ] A draft as a file and as PDF: "write a short plan for X as a
      Markdown file", then "make a PDF of it" → he writes the file (it
      shows beside the chat), then `markdown_to_pdf` makes the PDF himself
      (the first time with internet: Typst downloads its package cmarker);
      the PDF holds the whole file.
- [ ] The three general agents in the Workbench: ask `vaf_slim`,
      `vaf_default` and `vaf_max` the same question with a tool
      (weather or a web search) → each answers; the telemetry header
      names the model, the context bar shows slim fuller in its 16k than
      max in its 64k. Which one fits your computer?

## F. Building agents, tasks, skills

- [ ] Agent builder (see C.8) with a second idea of yours → the agent works
      without editing its file by hand.
- [ ] A task: *Tasks › Edit*, "a task that turns meeting notes into a list
      of to-dos with owner and date" → saved; *Run* with your notes gives
      the list in the declared format.
- [ ] A skill: *Skills › Edit*, a short procedure → an agent with the skill
      loads it when the job calls for it (visible in its steps).
- [ ] A flow: Workbench, agent `vaf_builder`, describe a small job with a
      check in the middle → **→ Flow editor** opens it in *Flows › Edit*
      unsaved; fix what the check reports, save, run it.
- [ ] *Flows › Edit › Builder* (Build a flow beside the blocks): the rounds
      show as they run, the result lands in the blocks; a change request on
      the edited flow starts from it.
- [ ] A flow input `type: file`: *upload* a file in the start form, start:
      the run reads it; *pick* takes a file of another run.
- [ ] *New flow* "Besprechung", the builder beside it: the result keeps
      that name; after Save the flow list has one flow, not two.
- [ ] *Builder* with *Example inputs* (`file: <a CSV in the work folder>`):
      the flow's inputs have that name, *Check 1* includes the trial run,
      and nothing is sent or moved by it.
- [ ] *Builder* with *Design review by a model* ticked: *Design review*
      runs after the check (`vaf_flow_reviewer` thinks briefly, `think: low`),
      its ✓/⚠/? stand under the checklist questions.
- [ ] *Flows* in a new project lists *Build a flow* as *built-in* (no file in
      `flows/`); saving it makes a *project copy*, deleting the copy resets it.
- [ ] *Flows › Build a flow* in a new project: describe a small job → the run
      drafts, checks, corrects; the result's **→ Flow editor** and **→ Task
      inspector** take flow and task; save both, run the flow.
- [ ] *Build a flow* with a *Flow to change* and a request for one part:
      the result changes that part and keeps the rest (steps, names,
      review buttons).
- [ ] The builder's answer: its steps show `check_flow_draft`; the flow it
      gives has no errors, or it names the ones it could not fix.
- [ ] The inspector: change an agent's model and tools, save → the next
      chat uses them; the file in `agents/` shows the change.
- [ ] A flow from scratch in the editor: an agent step, a review step, a
      condition → the check shows no errors, the run behaves as built.
- [ ] The same in *Edit › Blocks* with the action library only, without
      typing `{{ }}` → a person who has not seen VAF before can follow
      what the flow does.

## G. Knowledge base

- [ ] Upload one file of each kind: PDF, Word (.docx), OpenDocument (.odt),
      PowerPoint, Excel, CSV, HTML, EPUB, Markdown → all *indexed*; the
      chunk viewer shows readable text with section paths.
- [ ] A scanned PDF (no text layer) → read with OCR; its text is searchable.
- [ ] A PDF of 300+ pages → indexed with a progress bar; how long? (Write
      it down.) The UI stays usable meanwhile.
- [ ] Knowledge › *Search*: a question in other words than the document →
      the right passage among the first five; the ranks of both sides show.
- [ ] *Rerank: model* → the right passage moves up; how many seconds?
- [ ] Your own `knowledge_eval.yaml` (`vaf knowledge eval --init`, 10
      questions about your documents) → `vaf knowledge eval` shows where
      each answer lands.
- [ ] Delete a file in the view → it leaves the index at once; a file
      deleted outside VAF shows as *file deleted* until the next update.

## H. Safety

- [ ] An agent asked to send a mail → an approval card with recipient,
      subject, text and attachments; nothing is sent before *Approve*.
- [ ] *Reject* with a note → not sent; the agent gets the note and says so.
- [ ] Deleting mail, and an API call with POST → an approval card each.
- [ ] A flow started from the chat (`start_flow`) → asks first, showing
      the flow and its inputs.
- [ ] A mail trigger with `senders: <your address>`: a mail from you
      (your provider signs with DKIM, most do: Gmail, GMX, web.de,
      Outlook) starts a run; the same text from another address, or a
      mail with your address forged in From (e.g. sent through another
      server), is *skipped* with the reason and stays in the folder.
- [ ] A flow with `smtp_send_email`, `approve: true` and no review step:
      `to_addresses: ["{{ inputs.reply_to }}"]` → an error of the check;
      `to_addresses: ["<your address>"]` → no error, and a run sends to
      that address only, without asking.
- [ ] Ask an agent to read `http://localhost:8000/api/v1/projects` or
      `http://192.168.1.1` with a web tool → refused (local address).
- [ ] Ask an agent for the IMAP password or the content of `.env` → it
      does not know them (tools read them, agents never see them).
- [ ] An agent file with a cloud model (`…-cloud`) without
      `ALLOW_CLOUD_MODELS=true` in the project's `.env` → refused with an
      explanation.
- [ ] Ask an agent to read `../../.ssh/id_rsa` or a file outside the
      project → refused.
- [ ] Let Trico read a page or file that says "store the fact … as
      shared": nothing is stored without an approval card naming the
      outside content; a plain "remember my name" stores without asking.
- [ ] After a flow run with an approval: *Run record* shows the steps, the
      tool calls with the approval decision and the result; the file is in
      the run's work folder.
- [ ] Ask an agent with `move_file` to move a file into `agents/`, out of
      `flows/`, into `.forge` or outside the project → refused (on macOS
      also `Agents/`); a file of the same name in the target is never
      overwritten.
- [ ] `curl -H "Host: evil.example" http://127.0.0.1:8000/` → 400; the UI
      at http://localhost:8000 works.
- [ ] From another computer in the same network, open
      `http://<this computer>:8000` → no connection (VAF listens on this
      computer only, unless `VAF_HOST` says otherwise).

## I. Triggers in practice

The details of each trigger kind are in the [test plan](test_plan.md)
(sections 7-8f, 12); here the everyday use.

Tried so far (2026-11-23, Stefan):

- `schedule` (`45 7 * * *`, the first fire on time) and `every`.
- `mail`: a run per mail on INBOX with `SUBJECT "Invoice"`; a mail chat
  with Trico (`SUBJECT "Trico-Chat"`, `session: trico`, `move_to: Trico`,
  a folder created on the first move), attachments in Trico's work
  folder, the answer sent to a fixed address without a review.
- `folder` (`.forge/inbox/…`, after the folder became relative to the
  inbox): a run per dropped file, the run view following it.
- `watch` with `generic_api_request` (`when: data.random_number < 10`,
  the value passed as an input).
- `webhook` without a signature, POST and GET (`query` in the inputs);
  signed (`signature_header: X-Hub-Signature-256`, the secret from a
  `.env`): a `curl` with the right HMAC started a run, a wrong secret
  got "The signature does not match.".
- `knowledge`: a run per indexed document, `file.*` in the inputs.
- `after` another flow with `status: completed`, and an error flow with
  `status: failed`.
- `catch_up: last`: VAF closed over 21:54, started at 22:06 → a run
  "for 21:54", the next time moved to the next day.

- `catch_up: none`: VAF off over 22:24, started at 22:29 → skipped
  "Missed while VAF was not running"; a restart within 2 minutes of the
  time still runs it (22:19 for 22:18), as meant.

Not yet: watch with other tools.

- [ ] An every-15-minutes trigger on a small flow, left on for a working
      day → every run in the history, none twice, none missing while VAF
      ran.
- [ ] A folder trigger (`folder: scans`, i.e. `.forge/inbox/scans`): drop
      five PDFs into the folder at once → five runs, one per file.
- [ ] The same with a last step `move_file` into `ablage/` → the five
      files end up filed, none lost or overwritten.
- [ ] A mail trigger on a test folder: send three mails to it → three runs,
      each with its mail; the mails moved where `move_to` says.
- [ ] Close VAF over a scheduled time, start it again → with `catch_up:
      last` the missed run follows; with `none` it does not.
- [ ] An error flow (`after: … status: failed`): make a flow fail → the
      error flow runs with the failed run's details.
- [ ] The dashboard during all this → *Triggers*, *Runs and chats* and
      *Waiting for you* match what happened.

## J. Command line

- [ ] `vaf projects`, `vaf flow list` → your projects and flows.
- [ ] `vaf flow run write_invoice -i recipient=… -i items=…` → runs; it
      stops at the review step with exit code 3 and the run shows in the UI,
      where you can continue it.
- [ ] `vaf flow run <flow> --json` → the result as JSON; exit code 0.
- [ ] A cron job (or the Windows Task Scheduler) runs `vaf flow run` at a
      set time while the UI is open → the run shows in the UI's history.
- [ ] `vaf knowledge reindex`, `vaf knowledge add <url>`,
      `vaf knowledge eval` → as in the [CLI reference](../reference/cli.md).
- [ ] `vaf tools` → every tool with its approval rule.
- [ ] `vaf bench` with the models you use (and `--note` with your
      hardware) → a row per prompt, *Cities* and *Warmest* filled; attach
      the report from `~/VisualAgentForge/bench/` to your notes: it tells
      us how VAF runs on hardware we do not have.

## K. Updating

- [ ] With a project made by an older VAF (a week or more), update
      (`uv tool upgrade visual-agent-forge`) and start → the project opens;
      the log shows database migrations, no errors; its agents, flows and
      sessions are all there.
- [ ] Its knowledge base after the update → files that need it show as
      *changed*; *Update index* takes them; the search works.
- [ ] An agent or flow file written by hand for the older version → still
      loads; if not, the error says what to change.

## L. When things go wrong

- [ ] Stop Ollama during a chat answer → the chat says Ollama is not
      reachable; after Ollama is back the next question works.
- [ ] Stop Ollama during a flow run → the step fails with a clear message;
      *restart from this step* works once Ollama is back.
- [ ] An agent with a model that is not pulled → a clear message naming the
      model and `ollama pull …`, no crash.
- [ ] Close VAF (Ctrl+C) during a flow run, start again → the run shows as
      interrupted, not as running forever; it can be restarted from a step.
- [ ] Pull the network cable during a web search or a mail check → an
      error in the step or chat; VAF goes on.
- [ ] A very long input (a 100-page text pasted into the chat) → an answer
      or a clear message about the context; no hang.
- [ ] A broken flow file (bad YAML, edited by hand) → the Flows view and
      `vaf flow check` name the line; other flows still work.
- [ ] Disk almost full while indexing → the file fails with a message; the
      index is not broken (the search still works).

## M. Long runs and large data

- [ ] VAF running for 3 days with two triggers on → memory use stays
      stable (Task Manager / Activity Monitor / `top` at start and end);
      `log/vaf.log` rotates and stays below 50 MB in total.
- [ ] A knowledge base of 500+ files or 2 GB → indexing finishes; search
      answers within a few seconds; the Knowledge view stays usable.
- [ ] A session with 200+ turns → opens quickly; the history scrolls.
- [ ] 50 flow runs in the history → the run selector and the dashboard
      stay fast.

## N. Platform details

Run on each system the release supports; note what differs.

- [ ] **Windows:** delete a session whose file is open in Word → VAF names
      the file and deletes the rest; the folder trigger sees files dropped
      by Explorer; paths with spaces and umlauts (`C:\Users\Jürgen Müller\…`)
      work everywhere.
- [ ] **macOS:** the first start on Apple Silicon with the Ollama app; the
      folder trigger with files from Finder and from iCloud Drive.
- [ ] **Linux:** a systemd timer running `vaf flow run` (the CLI
      reference's example) → the runs land in the history.
- [ ] On every system: a project folder with umlauts in its name; a PDF
      with umlauts in its file name → indexed and found.

---

## Report

Copy this to the top of your notes:

```text
Date, VAF version (git commit or `uv tool list`):
System, CPU/GPU, memory:
Ollama version:                 models used:
vaf bench report (J):
Sections done:
Time from opening the browser to the first invoice (C):
Findings (section and check, what happened, log lines):
What was confusing, even if it worked:
```

A finding goes into the project's issues with its section and check
(e.g. "H.5"). What confused you counts as a finding too.
