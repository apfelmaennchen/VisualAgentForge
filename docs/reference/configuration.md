# Configuration

**Two places, two purposes: app settings (models, Ollama, data folder) as
`VAF_*` variables, and each project's credentials and rules in its own
`.env`.**

```bash
# ~/VisualAgentForge/.env  — app settings, shared by all projects
VAF_DEFAULT_MODEL=gemma4:26b
OLLAMA_HOST=http://gpu-box:11434

# ~/VisualAgentForge/projects/demo/.env  — this project's secrets and rules
IMAP_SERVER=imap.example.com
IMAP_USER=me@example.com
IMAP_PASSWORD=app-password
ALLOW_CLOUD_MODELS=true
```

## Where settings are read from

For every name, the first place that has it wins:

1. the project's `.env` (`~/VisualAgentForge/projects/<project>/.env`) —
   project settings only
2. `~/VisualAgentForge/.env`
3. the shell environment
4. `~/.env`

So `VAF_RERANKER_MODEL=… vaf knowledge eval` in a shell does not override
a value in `~/VisualAgentForge/.env`: change it there, or comment it out
for the test.

Changes to a project's `.env` apply to the next tool call; app settings are
read at start (restart VAF after changing them).

## App settings

All app settings, their defaults and descriptions live in
[`src/visual_agent_forge/config.py`](../../src/visual_agent_forge/config.py).
Override any of them with `VAF_<NAME>`.

At each start VAF writes `~/VisualAgentForge/.env.example`: every app
setting commented out with its default, grouped by topic, with alternatives
(and what we measured with them) below. Copy a line into
`~/VisualAgentForge/.env` and remove the `#`; the example is rewritten with
the installed version's defaults, your `.env` stays as it is.


| Variable | Default | Meaning |
|---|---|---|
| `VAF_DIR` | `~/VisualAgentForge` | Data folder: projects, `projects.json`, `project_keys.json`, logs |
| `OLLAMA_HOST` | `http://localhost:11434` | The Ollama server, same variable as for the `ollama` command (`0.0.0.0:11434` or a bare host name work too) |
| `VAF_ROUTER_CONFIG` | – | The [VAF Router](router.md)'s file, e.g. `~/VisualAgentForge/router.toml`: VAF starts the router with it and stops it at the end. The router sends each model name to its server (Ollama, another Ollama, an OpenAI server such as Gufo or llama-server, also on other machines); point `OLLAMA_HOST` at it (`http://127.0.0.1:11435`) |
| `VAF_DEFAULT_MODEL` | `gemma4:12b` | What `model: default` in an agent file means. With about 19 GB to spare, `gemma4:26b` (a mixture of experts, 4B active, also with a draft head) writes better and is faster: 53–60 tokens/s writing against 41–46 on a Ryzen AI Max 385. Ollama's `gemma4:12b` has multi-token prediction (a draft head: about twice the writing speed of `gemma4:12b-it-qat`, the same answers); pull it again after an Ollama update |
| `VAF_BUILDER_MODEL` | `VAF_DEFAULT_MODEL` | What `model: default-builder` means: the model of `vaf_builder` (writes flows, agents and tasks in the Workbench) and `vaf_flow_writer` (writes in *Build a flow*). Unset, it is the default model. Writing a flow asks more of a model than running it: `qwen3.8:27b` built right flows every time, smaller models' flows passed the check and did not always do the job ([model benchmarks](model_benchmarks.md#in-short-which-model-for-what)). The first start's size *Large* sets it |
| `VAF_DEFAULT_VISION_MODEL` | `VAF_DEFAULT_MODEL` | What `model: default-vision` means (image analyzer). Unset, it is the default model (one download serves both, and changing the default model changes it too); set it for a separate vision model |
| `VAF_DECISION_MODEL` | `nimble` | The model of the flows' [decision steps](../concepts/flows.md#decisions-decision): a System One model of Ollama (v0.35 or later); a step's `model:` overrides it |
| `VAF_KNOWLEDGE_RERANK` | `off` | Whether the agents' `knowledge_search` reranks its hits: `off`, `model` (the chat model scores the best candidates, `VAF_RERANK_MODEL`), `decision` (System One, `VAF_DECISION_MODEL`) or `reranker` (a dedicated reranking model, `VAF_RERANKER_MODEL`). Costs a model call per search; also the Knowledge view's preset ([knowledge](../concepts/knowledge.md)) |
| `VAF_RERANKER_MODEL` | – | A reranking model pulled into Ollama: a small chat model (`gemma4:e2b` was as good as Qwen3-Reranker 0.6B and as fast, 2026-11-16) or Qwen3-Reranker as users provide it on ollama.com (`B-A-M-N/Qwen3-Reranker-4B`, `B-A-M-N/qwen3-reranker-0.6b-fp16`; Ollama has none of its own) or a GGUF from Hugging Face (`hf.co/<user>/<repo>`); a name with "reranker" gets Qwen3-Reranker's own prompt format. It scores each candidate by the probability of its answer "yes" (needs Ollama's token log-probabilities); far fewer tokens than `model`. Used by *Rerank: reranker* and `VAF_KNOWLEDGE_RERANK=reranker` |
| `VAF_RERANK_CANDIDATES` | `10` | How many of the search's best hits a reranking reads; fewer is faster (10 instead of 20 halved the time at nearly the same places on the Raumfahrt set) (`vaf knowledge eval --rerank-candidates 10` measures the cost) |
| `VAF_RERANK_MODEL` | `VAF_DEFAULT_MODEL` | The model behind the experimental *Rerank* switch of the Knowledge search: it scores the best `VAF_RERANK_CANDIDATES` hits 0–10 and reorders them |
| `VAF_KNOWLEDGE_KEYWORD_WEIGHT` | `0.5` | Weight of the keyword side (full text) in the knowledge search's rank fusion; the meaning side (vectors) counts 1. Lower it when your documents are found better by meaning (`vaf knowledge eval --keyword-weights 0.75,0.5,0.25` shows the effect on your questions first, without reindexing) |
| `VAF_KNOWLEDGE_RRF_K` | `5` | k of the knowledge search's rank fusion: a place counts 1/(k + place). Smaller lets a side's first places count more against chunks both sides find lower (`vaf knowledge eval --rrf-k 10,20,30` measures it first) |
| `VAF_DEFAULT_MAX_TOOL_TURNS` | `10` | Tool turns of new agents |
| `VAF_DEFAULT_CONTEXT` | `32768` | Context size (`num_ctx`) of agents with `num_ctx: default` (all agents VAF ships but `vaf_builder` and `vaf_flow_writer`, which have 98304; new agent files) and of reranking with the chat model. One size for all: Ollama reloads a model whose `num_ctx` changes, seconds on every hand-over between agents. `16384` for 8–16 GB of GPU memory |
| `VAF_HISTORY_TURNS` | `5` | Earlier turns of a session the model gets at least; the window moves this many turns at once, so it holds up to twice as many less one, and Ollama reuses its cache between the steps. Older turns are found with `session_history_search` ([agents](../concepts/agents.md)) |
| `VAF_HISTORY_CONTEXT_SHARE` | `0.5` | Share of an agent's `num_ctx` those turns may fill (estimated at 3.5 characters a token, tool calls' arguments included; 4,096 tokens for an agent without `num_ctx`) before the tool results and long arguments of older turns are shortened to outlines, oldest turn first; the newest and dropping the oldest turns only as a last resort ([agents](../concepts/agents.md)) |
| `VAF_DEFAULT_EMBEDDINGS_MODEL` | `qwen3-embedding:4b` | Embeddings for the knowledge base; after a change the next update of all folders indexes every file again by itself ([knowledge](../concepts/knowledge.md)). Much faster for large collections: `qwen3-embedding:0.6b` |
| `VAF_APPROVAL_TIMEOUT_SECONDS` | `1800` | How long a tool call waits for approval in the UI before it is denied |
| `VAF_MAX_PARALLEL_JOBS` | `4` | How many agent turns (chats, flow steps, Tasks-view runs) run at once. More wait in order: the chat says *Waiting for a free place … number N in line*, the dashboard shows them as *queued*. A sub-agent runs in its caller's place. Ollama serves the model calls anyway (`OLLAMA_NUM_PARALLEL`), so more rarely helps; with cloud models it can. `OLLAMA_NUM_PARALLEL=2` (Ollama's setting) lets two calls of one model run at once, worth it for flow loops with `concurrency: 2` over many short calls; embeddings models stay at one slot (see the model benchmarks) |
| `VAF_API_URL` | `http://localhost:8000` | The REST API as seen by the UI; the server listens on its port |
| `VAF_PUBLIC_URL` | `VAF_API_URL` | The address senders outside this computer reach VAF at, through a tunnel or reverse proxy (e.g. `https://vaf.example.com`): the Flows view shows webhook URLs with it. It opens nothing itself; see [webhooks](../concepts/triggers.md#a-webhook) |
| `VAF_HOST` | `localhost` | Where the server listens. `localhost`: 127.0.0.1 and ::1, this computer only. VAF answers only requests addressed to these names, the addresses given here and the hosts of `VAF_API_URL` and `VAF_PUBLIC_URL` (others get 400: a web page cannot point its own name at 127.0.0.1 and use the UI); with `::` or `0.0.0.0` every name. For other computers: addresses separated by commas, e.g. `::` (all, IPv6 and IPv4), `0.0.0.0` (all IPv4) or `localhost, 192.168.1.20`. **The UI has no login:** whoever reaches it can use your projects, keys and mailboxes and run the flows' scripts; VAF warns at start |
| `VAF_API_KEY` | – | A project key the UI imports on its very first start |
| `VAF_ENV` | `production` | `development` starts uvicorn with `--reload` (on changes to VAF's own code only) |
| `VAF_ACCESS_LOG` | `false` | `true`: one console line per HTTP request (uvicorn's access log), e.g. to follow other apps using the API. Requests with a wrong or missing API key are always logged as warnings; the secret part of webhook URLs is shown as `***` |

Knowledge chunking (`VAF_DEFAULT_CHUNK_TOKENS` 260,
`VAF_DEFAULT_CHUNK_MAX_TOKENS` 320, `VAF_DEFAULT_CHUNK_OVERLAP_TOKENS` 0:
tokens of a full chunk repeated at the start of the next, off since it made
the search worse in our measurement; after a change the next index update takes the files again, they
show as *changed*) and the project folder layout are in `config.py` too; the folder names are not meant to be changed.

### Ollama's settings for VAF

Ollama has settings of its own, set where Ollama runs, not in VAF's
`.env`. Three matter for VAF:

| Variable | Ollama's default | For VAF |
|---|---|---|
| `OLLAMA_KEEP_ALIVE` | `5m` | How long a model stays loaded without a call. Unloaded, its cache is gone: the next prompt of a chat loads the model and reads the whole history again. `30m` keeps it through a pause, `-1` until Ollama stops (the memory stays taken) |
| `OLLAMA_NUM_PARALLEL` | `1` | Calls of one model at once, each in a slot with its own cache. `2` helps flow loops with `concurrency: 2`; a chat and a flow running at the same time then take a slot each instead of pushing each other's cache out |
| `OLLAMA_MAX_LOADED_MODELS` | depends on memory | Models loaded at once. Agents on different models (Trico on gemma4:26b, a flow on gemma4:12b) unload each other below 2, losing their caches |

On Linux with the systemd service: `sudo systemctl edit ollama`, then

```ini
[Service]
Environment="OLLAMA_KEEP_ALIVE=30m"
Environment="OLLAMA_NUM_PARALLEL=2"
```

and `sudo systemctl restart ollama`. On Windows and macOS as environment
variables of the user, then quit and start Ollama again. Whether Ollama
reused its cache, the *Prefill* line under an answer shows: it counts
every token of every call, the cached ones too, so with the cache its
pace is far above what the model reads per second (gemma4:26b about
1,000, qwen3.8:27b about 200–230); near that pace it read everything
again. `vaf bench` lists each call with the tokens it read new.

### Model aliases

An agent file may name a model directly (`model: llama3.3:70b`) or use an
alias that follows the app settings:

- `model: default` → `VAF_DEFAULT_MODEL`
- `model: default-vision` → `VAF_DEFAULT_VISION_MODEL`
- `model: default-builder` → `VAF_BUILDER_MODEL` (the built-in `vaf_builder` and `vaf_flow_writer`)

The example agents of a new project use the aliases, so they run with the
models you pulled. The inspector shows what an alias resolves to and marks
models that are not installed. Flow runs record the real model per step.

## Project settings

Every setting a tool reads is listed with examples in the project's
**`.env.example`** (copied into each new project). Copy what you need into
`.env`. The `.env` is in the project's `.gitignore`: secrets never go into
the project's git history.

| Setting | Used by | Meaning |
|---|---|---|
| `ALLOW_CLOUD_MODELS` | agents, flow check | `true` allows Ollama cloud models (`…-cloud`). Default: refused |
| `RECORD_SYSTEM_PROMPTS` | agent turns, run records | `true` keeps the system prompt each agent turn was sent; run records show it. Default: not kept (it can be long) |
| `ALLOW_PRIVATE_HOSTS` | web tools | Local hosts the web tools may call anyway, e.g. `nas.local, 192.168.178.20`. Default: public hosts only |
| `IMAP_SERVER`, `IMAP_USER`, `IMAP_PASSWORD`, `IMAP_USE_SSL`, `IMAP_PORT` | `imap_*` tools | Mailbox access (SSL on port 993 by default) |
| `SMTP_SERVER`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_PORT`, `SMTP_USE_TLS`, `SMTP_USE_SSL`, `SMTP_SENDER_EMAIL` | `smtp_send_email` | Sending mail (STARTTLS on port 587 by default; sender defaults to `SMTP_USER`) |
| `<NAME>` + `<NAME>_HOSTS` | `generic_api_request` | An API key and the hosts it may be sent to. Without `_HOSTS` the key is not used |
| any name, e.g. `GITHUB_WEBHOOK_SECRET` | webhook triggers | The secret a webhook's `signature_secret` names: requests must carry an HMAC-SHA256 signature of their body made with it |

## Files in the data folder

| File | Written by | Content |
|---|---|---|
| `projects.json` | backend | Registered projects with a hash of their API key |
| `project_keys.json` | UI | The projects' API keys and the active project (readable by your user only) |
| `storage_secret` | UI | Signs the browser's storage cookie; made at the first start (readable by your user only) |
| `.env` | you | App settings (see above) |
| `.nicegui/` | UI | The browser tabs' state (NiceGUI's storage; `NICEGUI_STORAGE_PATH` puts it elsewhere) |
| `log/vaf.log` | VAF | Log file (rotating, 10 MB × 5) |

## Under the hood

- `config.py` loads `~/.env` and `~/VisualAgentForge/.env` into the process
  environment when it is imported; `Settings` (pydantic-settings, prefix
  `VAF_`) reads them. Project `.env` files are read by
  `ProjectContext.get_env`, re-read when the file changes.
- `tests/test_config.py` fails if a tool reads a project setting that
  `.env.example` does not document, or if code outside `config.py` reads
  `os.environ` directly. New app settings go into `config.py`, new project
  settings into the template's `.env.example`.
- **One server process.** VAF runs as a single uvicorn process with one
  event loop; do not start it with several workers (`--workers`). The UI
  (NiceGUI) and the live parts (job streams, approvals, running flows) live
  in that process, and the model calls, not the web server, set the pace.
  A job runs in a thread of a pool of its own (`VAF_MAX_PARALLEL_JOBS`
  places, `backend/services/job_slots.py`), so long turns never take the
  threads the short calls of the UI need; `vaf flow run` from cron is a
  second process on the same project database, which is safe.
