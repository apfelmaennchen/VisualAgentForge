# The VAF Router

VAF talks to Ollama. The VAF Router is a small server that speaks Ollama's
API and sends each model name where that model lives: to Ollama, to another
Ollama, or to a server of the OpenAI API (llama-server, Gufo, FastFlowLM,
vLLM, LM Studio, a cloud provider), translated. VAF then reaches all of them through
one address, and an agent picks its server with its model name alone:
`model: qwen4-gufo` goes to Gufo, `model: gemma4:12b` to Ollama as before.

On the Ryzen AI Max it can also run a local Gufo on the GPU itself,
started and switched on demand like Ollama's models
([A local Gufo](#a-local-gufo-ollamas-feel-gufos-speed)), and a local
FastFlowLM on the NPU ([FastFlowLM](#fastflowlm-kind--flm)).

It is its own program (`src/vaf_router`, nothing of VAF imported), so other
clients of Ollama can use it too.

## Why not Lemonade?

Lemonade also speaks Ollama's API in front of other engines, Gufo among
them. Measured on 2027-01-01 with Qwen4 35B-A3B on Gufo behind it:

- A request with tools was not streamed: the first piece of text arrived
  with the end of the answer (16.1 of 16.1 s). VAF sends tools with every
  agent turn, so a chat showed nothing until a turn was done.
- It reported only the prompt tokens not taken from the cache (47 for a
  prompt of over 6,000), so the context looked nearly empty, and negative
  durations.
- Gufo wrote about 65 tokens a second behind it, against 164 on its own
  with its draft model (2026-12-30).

The router streams text, thinking and tool calls as they come, reports the
whole prompt (read now plus from the cache) and leaves out what a server
does not send.

## The file

One TOML file, e.g. `~/VisualAgentForge/router.toml`. It lists only the
models that live elsewhere; every other name goes to Ollama unchanged.

```toml
listen = "127.0.0.1:11435"          # where the router listens (this computer only)
ollama = "http://localhost:11434"   # every model not listed below

[models.qwen4-gufo]                 # the name agents use
url = "http://gpu-box:8081"         # Gufo on another machine
kind = "gufo"
family = "qwen35"                   # what VAF decides the thinking history by
capabilities = ["completion", "tools", "thinking"]

[models.nemochonk-gufo]
url = "http://gpu-box:8082"         # one model per Gufo process: one port each
kind = "gufo"
timeout = 600                       # seconds without a byte before the call fails

[models.big-cloud]
url = "https://api.example.com"
kind = "openai"
model = "provider-model-name"       # its name on that server
context = 128000                    # no /props there: the router must be told
api_key_env = "EXAMPLE_API_KEY"     # the variable holding the key

[models.gemma-laptop]
url = "http://laptop:11434"         # a second Ollama, passed through
kind = "ollama"
model = "gemma4:12b"

[models.gemma4-npu]
url = "http://127.0.0.1:52625"      # FastFlowLM (flm serve), e.g. on the NPU
kind = "flm"
model = "gemma4-mtp:e4b"            # one flm serve holds several: the name picks one
family = "gemma4"
```

| Key | Meaning |
|---|---|
| `listen` | `host:port` the router listens on; default `127.0.0.1:11435` |
| `ollama` | The Ollama for every model not listed; default `http://localhost:11434`. Not `OLLAMA_HOST`: that points at the router |
| `url` | The server of this model, `http://` or `https://`, on this or another machine |
| `kind` | `ollama` (passed through), `openai` (any OpenAI server), `llama-server`, `gufo` (the same API plus `/props`, where they report their context size), `flm` (FastFlowLM; below) |
| `model` | The model's name on that server. Gufo and llama-server serve one model and need none; `openai` needs it; for `ollama` it defaults to the listed name |
| `context` | The server's context size in tokens. Read from `/props` for `llama-server` and `gufo`; `openai` needs it. For a local Gufo: the limit of `num_ctx` |
| `api_key_env` | An environment variable whose value is sent as `Authorization: Bearer`. Read per request, never logged or put into an error |
| `family` | What `/api/show` reports as the family: VAF leaves the thinking of earlier turns out for `gemma4` and keeps it for every other family |
| `capabilities` | What `/api/show` reports: `completion`, `tools`, `thinking`, `vision`, `embedding`; default `completion` and `tools`. VAF shows them when you choose models (`vaf setup --models`) |
| `timeout` | Seconds without a byte from the server before the call fails; default none (a long prefill on a slow machine can take minutes) |

A mistake in the file (an unknown key or kind, a URL without `http://`, an
`openai` model without `model` or `context`, the router's own address as a
server) stops the router's start with a message naming the key.

## Starting it

With VAF: set both in `~/VisualAgentForge/.env` and start VAF as always.

```
VAF_ROUTER_CONFIG=~/VisualAgentForge/router.toml
OLLAMA_HOST=http://127.0.0.1:11435
```

VAF starts the router before its own check of the models and stops it at the
end. If `OLLAMA_HOST` does not point at the router, VAF says so at the start.
Use `127.0.0.1`, not `localhost`: the router listens on IPv4 only.

On its own, e.g. for `vaf` commands without the UI, in a terminal of its own:

```console
$ vaf router                  # VAF_ROUTER_CONFIG, else ~/VisualAgentForge/router.toml
$ vaf router --check
  ✔ (Ollama, every other model) ollama        http://localhost:11434  Ollama 0.40.26
  ✔ qwen4-gufo                   gufo          http://gpu-box:8081  context 32768
  ✘ big-cloud                    openai        https://api.example.com  not reachable (…)
```

`--check` asks each server whether it answers (and Gufo and llama-server for
their context) and ends; its exit code is 1 if one does not answer.

### In the dashboard

With a router at `OLLAMA_HOST`, the dashboard's *Backends* (above *VAF
default models*) lists what it serves:

```
VAF Router at http://127.0.0.1:11435
Ollama 0.40.26 at http://localhost:11434 · every other model
Gufo 0.45.0 (local) · running qwen4-gufo, context 32,768 · stops in 12 min
FastFlowLM 1.0.18 (local) · started on demand
gpu-box (qwen3.8-27b) · llama-server at http://gpu-box:8081
```

The tooltips show the router's file and the models of each local server.
The versions are the Gufo image's label (`podman image inspect`) and
`flm version`, asked once at the first look and kept until the router
restarts; "version unknown" if the image is not pulled yet or `flm` does
not say. It reads them from the router's `GET /vaf-router/status` (JSON);
a plain Ollama answers that path with 404, and the card shows Ollama as
before.

### FastFlowLM (`kind = "flm"`)

FastFlowLM runs models on the Ryzen AI NPU (and some on the GPU), at low
power and apart from the GPU: slower than Gufo or Ollama on the GPU (for
Gemma 4 E4B about half the reading and a tenth of the writing pace, see
the [model benchmarks](model_benchmarks.md)), for small work beside them.
A plain `flm serve` without a model loads on demand whatever a request
names. List its models with `kind = "flm"` and `model`:

```toml
[flm]                              # optional, for the local one; the defaults:
port = 52625
idle_stop = 900                    # seconds without a request until it is stopped; 0: never
ready_timeout = 120
options = []                       # more for flm serve, e.g. ["--max-loaded-models", "2"]
command = "flm"

[models.gemma4-npu]
kind = "flm"
model = "gemma4-mtp:e4b"           # without url: the router's own flm serve
family = "gemma4"
```

- **Without `url`** the router starts `flm serve --port 52625` (plus
  `options`) at the first request for such a model and waits for
  `/health`; FastFlowLM then loads and switches the models itself, so one
  process serves all of them. It is stopped after `idle_stop`, when the
  router ends, and on a client's unload (`keep_alive: 0`; `vaf bench`
  measures a real cold start that way). A model not installed is refused
  at once: `vaf router --pull gemma4-npu` runs `flm pull` with its
  progress.
- **With `url`** FastFlowLM is yours to start (a service, another machine);
  the router only forwards.

Either way the router:

- reads each model's context and capabilities from FastFlowLM
  (`/v1/models/{id}`); `context` and `capabilities` in the file are not
  needed;
- takes FastFlowLM's times from its `usage` (`prefill_duration_ttft`,
  `decoding_duration`, `load_duration`), so the telemetry shows reading,
  writing and loading as with Ollama;
- sends `repeat_penalty` under FastFlowLM's name (`repetition_penalty`) and
  refuses `stop`, which FastFlowLM would ignore without a word;
- checks with `--check` whether the model is installed and on which device
  it runs (a local one only if it runs at that moment; else it says it is
  started on demand).

With `--max-loaded-models 2` in `options` an NPU and a GPU model stay
loaded side by side. The router does not stop the local Gufo for
FastFlowLM, nor Ollama's models: the NPU model is small, and running
beside the GPU is its point. Gufo's container gets `/dev/accel/accel0`
(`[gufo] devices`), but Gufo itself does not use the NPU; only an
extension of it (a fork) uses it to help with reading the prompt. Tried
2027-01-01: Gufo and FastFlowLM side by side, no conflict. With such an
extension the NPU may be taken; then take the device out of the list for
one of them.

## A local Gufo: Ollama's feel, Gufo's speed

Two ways to use the router, kept apart:

- **Servers with a `url`** (everything above): the router forwards and
  translates. It cannot start or restart them; their context is what they
  were started with (`/props`), on any system.
- **A local Gufo** (a `gufo` model with `gufo_model` and without `url`):
  the router runs Gufo itself, so that it feels like Ollama, with Gufo's
  speed (reading about three times, writing about twice as fast as Ollama
  with the same model, 2027-01-01). Only on the machine Gufo is made for:
  a Ryzen AI Max (Strix Halo) on Linux, with podman.

```toml
[gufo]                      # all optional: the defaults
port = 8090                 # the local Gufo's port (127.0.0.1 only)
idle_stop = 900             # seconds without a request until it is stopped; 0: never
ready_timeout = 600         # seconds a start may take
data = "~/.local/share/gufo"
image = "ghcr.io/gufo-org/toolboxes/gufo-runtime:latest"
devices = ["/dev/kfd", "/dev/dri", "/dev/accel/accel0"]

[models.qwen4-gufo]
kind = "gufo"
gufo_model = "qwen4-35b-a3b-q4"   # Gufo's name of the model
context = 131072                  # optional: the largest num_ctx it is started with
family = "qwen35"
capabilities = ["completion", "tools", "thinking", "vision"]

[models."qwen3.8-gufo"]             # a name with a dot in quotes
kind = "gufo"
gufo_model = "qwen27-q4"
gufo_options = ["--sessions", "2"]  # more options for gufo serve llm
```

- The first request for such a model starts Gufo's container and waits
  until it is ready; VAF sees the wait as the load time, as with Ollama.
- **Downloading is a step of its own**, as `ollama pull` is:
  `vaf router --pull qwen3.8-gufo` downloads the model with Gufo's
  progress (19.7 GB took 3 minutes) and stops before Gufo loads it. The
  router starts Gufo with `--no-download`: a model not downloaded yet is
  refused at once ("not downloaded yet; download it with 'vaf router
  --pull qwen3.8-gufo'") instead of a request waiting for a download
  nobody sees. `--pull` is only for a local Gufo.
- **The context comes from the agent's `num_ctx`**, as with Ollama: Gufo
  starts with the first request's. A request asking for more waits for the
  running requests and restarts it with that (about 5 to 7 s, its cache
  lost); a smaller one runs as it is, so agents with different sizes on one
  model (Trico 131072, the builders 98304) do not make it reload back and
  forth. Without `num_ctx` in the request: 32768, or `context` if smaller.
  `context` in the file is a limit: a larger `num_ctx` is refused before
  anything starts (without it, whether the cache fits is Gufo's call).
- A request for another local Gufo model waits until the running requests
  end, stops the loaded one and starts the other. One local Gufo at a time.
- Before a start, Ollama's chat models are unloaded (when Ollama runs on
  the same machine); its embedding models stay. Two heavyweights side by
  side had filled the memory (Gufo's Qwen4 with 28.8 GB and Ollama's
  `qwen4` with 22 GB left about 5 GB of 61).
- After `idle_stop` seconds without a request, and when the router ends,
  the container is stopped.
- Ollama's way to load and unload works for it (`/api/generate` without a
  prompt, with `keep_alive: 0` to unload, `num_ctx` in its options);
  `vaf bench` measures a cold start this way. `/api/ps` lists it with the
  context it runs with, `/api/show` reports the limit.
- A failed start answers with the end of Gufo's log (e.g. not enough
  memory) and removes the container.
- The container is the router's own (`vaf-router-gufo`); containers
  started by hand with `scripts/gufoctl` are left alone and still count
  in memory.

Gufo's model names: `podman run --rm ghcr.io/gufo-org/toolboxes/gufo-runtime:latest gufo serve llm --help`.

### Where it still differs from Ollama

| Point | Ollama | A local Gufo |
|---|---|---|
| Context | per request; any other `num_ctx` reloads | from `num_ctx`; only a larger one restarts |
| Loading options (`num_gpu`, `draft_num_predict`, …) | take effect | left out: Gufo sets its draft and GPU use itself |
| Models loaded at once | as many as fit | one local Gufo; a switch takes about 5 to 7 s |
| Ollama beside it | – | its chat models unloaded before each start, whether or not they would fit |
| `keep_alive` | per request | only `0` counts; otherwise `idle_stop` |
| Embeddings | yes | no: the knowledge base stays on Ollama |
| `/api/generate` with a prompt | yes | no, chat only (VAF uses chat) |
| Sampling defaults | the model file's | Gufo's own (Inkling 2 Mini: `top_k` 0, `top_p` 1); set them under the agent's `options:` if needed |
| `/api/show`, `/api/ps` | size, quantization, memory | what the router's file says; memory 0 |
| Getting a model | `ollama pull`, `vaf setup` | `vaf router --pull NAME` (not `vaf setup`) |
| An unknown option | ignored | refused with an error |

### When podman refuses: "crun: sd-bus call: Operation not permitted"

Rootless podman asks systemd, over the session's D-Bus, for a scope for
the container. VAF started in an old tmux (or screen) session keeps the
`DBUS_SESSION_BUS_ADDRESS` of the session tmux was started in; after the
user's D-Bus was renewed (a new login, an update) its `guid` no longer
matches, and systemd's sd-bus refuses with this message, while podman in a
new terminal works (seen 2027-01-02; the router's error then says "you may have to restart your terminal session"). Start VAF in a new tmux session, or
in the old one first
`export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus` (1000: your
`id -u`); `set -g update-environment "DBUS_SESSION_BUS_ADDRESS XDG_RUNTIME_DIR"`
in `~/.tmux.conf` takes the current one at each `tmux attach`.

### Gufo in a container, by hand

`scripts/gufoctl` starts and stops Gufo models with podman, one container
per model (written for a Ryzen AI Max on Linux; the devices are in the
script):

```console
$ scripts/gufoctl models
$ scripts/gufoctl start qwen4-35b-a3b-q4              # port 8081, waits until ready
$ scripts/gufoctl start nemochonk-nano-95b-a7b-q4 8082 --stream-experts
$ scripts/gufoctl start qwen27-q4 8083 --context 98304 --sessions 2
$ scripts/gufoctl status
$ scripts/gufoctl stop                                # all
```

Gufo's own options go after the port: `--context` (else `GUFO_CONTEXT`,
default 32768; at least an agent's `num_ctx`, e.g. 98304 for the
builders), `--sessions` (requests computed at once). A failed start shows the
end of Gufo's log and removes its container. Each model's port goes into
`router.toml` as its `url`.

## What goes through

For a model on an OpenAI server:

| Ollama | OpenAI server |
|---|---|
| `/api/chat`, streamed or not | `/v1/chat/completions`; the stream passed on piece by piece |
| `tools`, the model's `tool_calls` | the same schema; calls handed on whole, the arguments as an object |
| the history's tool results (no call ids) | ids given to each call, each result paired with the open call of its name |
| `thinking` (answer and history) | `reasoning_content` (or `reasoning`); earlier thinking goes back only to `llama-server` and `gufo`, which read it (other servers may refuse the field) |
| `think`: `true`, `false`, `low` … | `reasoning_effort`: `medium`, `none`, `low` … |
| `format`: `json` or a schema | `response_format`: `json_object` or `json_schema` |
| `images` | `image_url` parts (data URLs) |
| options `temperature`, `top_p`, `top_k`, `min_p`, `seed`, `stop`, `repeat_penalty`, `repeat_last_n`, `presence_penalty`, `frequency_penalty`, `num_predict` | the same fields, `num_predict` as `max_tokens` |
| `/api/embed` | `/v1/embeddings`, in order |
| `/api/show` | from the file (family, capabilities) and the server's context |
| `/api/tags` | Ollama's list plus the routed names as the file writes them, without Ollama's `:latest`, so VAF's check of an agent's model finds them (a routed name hides Ollama's model of the same name) |

What is refused with an error instead of dropped:

- `num_ctx` above the server's context: the server sets its context at its
  start, and an agent would count on room it does not have. A smaller one
  is fine.
- An option with no counterpart (e.g. `mirostat`) or a field the router does
  not know.
- Other paths for such a model: `/api/generate`, `/api/pull`, unloading with
  `keep_alive: 0`.
- A call of a tool the request did not offer, or arguments that are no JSON:
  the same errors Ollama gives (`tool 'x' not found`, `invalid arguments in
  call to tool "x"`), so VAF tells the model and lets it answer again.

Left out on purpose: the options that say how Ollama loads a model on its
own machine (`num_gpu`, `num_thread`, `num_batch`, `draft_num_predict` …).
A server of the OpenAI API sets those at its own start, and they change no
answer.

Errors name the model and the server (`qwen4-gufo (http://gpu-box:8081): not
reachable`), never a key. While Gufo loads, the error says how far it is
(`Loading model: Loading weights (5%)`).

A name neither in the file nor in Ollama gets Ollama's "not found" with
the router's file and its model names added, so a name mistyped from the
file shows as such (VAF then says to check it against the file, not only
to pull it).

## What the telemetry shows

| Ollama's field | From |
|---|---|
| `prompt_eval_count` | `timings.prompt_n + cache_n` (llama-server, Gufo): the whole prompt; else `usage.prompt_tokens` |
| `eval_count` | `timings.predicted_n`, else `usage.completion_tokens` |
| `prompt_eval_duration`, `eval_duration` | `timings.prompt_ms`, `predicted_ms`, where a server sends them; a cloud server sends none, and the telemetry shows no times rather than made-up ones |
| `total_duration` | measured by the router |
| `load_duration` | 0: the model is loaded at the server's start |

The prefill rate VAF shows counts the whole prompt against the time of the
part read now, so with a large cached part it is higher than the server's
real reading speed.

## Not yet

- `/api/ps` lists Ollama's loaded models and the local Gufo's, not those
  of servers with a `url`.
- Reranking with Gufo's `/v1/rerank`, prefill progress and the exact prompt
  length (`input_tokens`) are not passed on: Ollama's API has no place for
  them.
- Tested against the shapes Gufo's and llama-server's documentation gives;
  a recorded stream of a real Gufo is still to come (test plan, 2027-01-01).
