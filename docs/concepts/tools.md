# Tools

**Tools are what agents can actually do: read mail, work through a
spreadsheet, search your documents, call an API. Each agent only gets the
tools you allow, and sensitive ones wait for your OK.**

![An agent waits for approval before it sends an email](../img/chat-approval.png)

```yaml
# agents/mail_assistant.md
---
name: mail_assistant
model: default
tools: [imap_read_emails, imap_move_email, smtp_send_email, knowledge_search]
auto_approve: []                      # nothing runs without asking
---
```

`tools: ["*"]` allows every tool — convenient for a general assistant, too
much for an agent that reads untrusted mail.

In the agent inspector, the 🛠 button in the *Tools* field opens the **tool
picker**: all tools grouped by category with what they do, whether they ask
for approval and which settings they need; ⓘ shows a tool's full
description and parameters. Tick the tools the agent needs and *Apply*.

## The tools

Every tool with its parameters, approval rule and settings:
[tool reference](../reference/tools.md) (or `vaf tools <name>` in a terminal).

| Area | Tools |
|---|---|
| Mail (IMAP) | `imap_read_emails` (search with IMAP criteria), `imap_list_folders`, `imap_create_folder`, `imap_move_email`, `imap_set_flags`, `imap_delete_email` (these three take a list of up to 50 IDs: one call, one approval), `imap_download_attachments` |
| Mail (SMTP) | `smtp_send_email` (with attachments from the work or knowledge folder) |
| Spreadsheets (CSV/XLSX/ODS) | `analyze_tabular_file`, `search_tabular_file_rows`, `compare_tabular_files`, `add_tabular_column`, `append_tabular_rows`, `update_tabular_file_cell`, `batch_update_tabular_rows` |
| Documents | `analyze_pdf_file`, `ocr_image_file`, `download_file` |
| Knowledge | `knowledge_list_structure`, `knowledge_search`, `knowledge_fetch_chunk`, `knowledge_fetch_context_window` |
| Web | `websearch`, `scrape_website`, `xray_search_linkedin`, `generic_api_request` |
| Places | `geocode_search`, `route_planner` (OpenStreetMap) |
| Agent helpers | `run_sub_agent`, `load_skill_profile`, `load_skill_resource`, `memory_store_fact`, `memory_retrieve_fact`, `memory_list_keys`, `calculator`, `get_current_datetime` |

Credentials (IMAP, SMTP, API keys) come from the project's `.env`, see
[configuration](../reference/configuration.md#project-settings). The model
never sees them.

## Approvals

These calls wait for a person by default:

| Tool | When |
|---|---|
| `smtp_send_email` | always |
| `imap_delete_email` | always |
| `imap_set_flags` | when it sets `\Deleted` |
| `generic_api_request` | every method except `GET` |

The chat and the flow run view show an approval card with the exact
arguments (recipient, subject, text, attachments …). *Approve* runs the tool,
*Reject* returns your note to the agent. The decision stays in the session
history. Without a decision the call is denied after
`VAF_APPROVAL_TIMEOUT_SECONDS` (30 minutes).

Per agent, in its file:

- `approval_required: [imap_move_email]` — also ask before these tools
  (`["*"]`: before every tool).
- `auto_approve: [smtp_send_email]` — run these without asking. Use it for
  agents in unattended flows, deliberately. It takes names only (no `*`)
  and wins over `approval_required`.

A sub-agent's approvals are asked in the calling chat or flow step.

**In the `vaf` CLI** nobody can approve from the UI: in a terminal `vaf` asks
`Approve? [y/N]`, unattended (cron) the call is rejected at once — see
[the CLI](../reference/cli.md#approvals).

## Safety rules

Every tool follows the same rules, so a prompt injection (e.g. text in a
received mail or on a scraped page) cannot turn an agent against you:

- **Files** only inside the project: the session's work folder
  (`.forge/workbench/<session>/`, with its sub-folders) and the `knowledge/`
  folder. Files of other sessions, the project's `.env`, `~/.ssh`… are
  unreachable; `..` and symlinks are resolved first. New files go into the
  session folder; shared files (knowledge, parent sessions) are copied before
  they are changed. A sub-agent works with its caller's files and rights.
- **Web tools** (`download_file`, `scrape_website`, `generic_api_request`)
  reach public hosts only — not `localhost` (the VAF API), not your router
  or other devices on your network, also not through a redirect. A project
  allows local services with `ALLOW_PRIVATE_HOSTS`.
- **API keys** are sent only to the hosts listed in `<NAME>_HOSTS`, never
  on a redirect, and are masked in responses.
- **Mail** attachments can only come from the work or knowledge folder;
  message ids are real IMAP UIDs, each checked on its own; ranges like `1:*`
  are refused, and move/delete/flag take at most 50 IDs per call. Deleting
  a list asks once, with all IDs on the approval card; the result names IDs
  that were not found.
- **Skills** an agent may load are limited by its `skills:` list. Besides
  the project's `skills/`, VAF ships built-in skills, e.g. `vaf_help`
  (answers questions about VAF from this documentation); a project skill
  with the same name replaces it.

## Images and sub-agents

`run_sub_agent` hands a self-contained job to another agent with a fresh
context, e.g. an image to `image_analyzer` (a vision model, `model:
default-vision`). Images can be passed in `images` or just named in the
prompt (`"describe scan.png"`); both are found with the caller's file rules.
If a name is wrong, the error lists the images of the session.

## Under the hood

- Tools live in `src/visual_agent_forge/backend/forge/tools/library/`, one
  function per tool with `@ollama_tool(name, description, category=ToolCategory.MAIL,
  requires_approval=...)`. The category (`schemas/tools.py`) groups the tool
  in the reference, in `GET /api/v1/tools` and in the tool picker; a test
  fails for a tool without one; parameters starting with `_` (`_project`,
  `_session_id`) are filled by the executor, never by the model.
- `ToolExecutor` (`tool_executor.py`) validates and converts arguments, runs
  the approval gate and turns exceptions into error results for the model.
- File access only through `path_resolver.py`; HTTP checks in
  `http_utils.py`.
- Tests: `tests/test_tool_*.py`, `test_path_resolver.py`. A registry test
  fails for a new tool with a file parameter until its path rules are
  tested.
- Writing a new tool: `docs/developer/writing-tools.md` (planned).
