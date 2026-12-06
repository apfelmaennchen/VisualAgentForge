# Which models work: measured

**What local models really do as VAF agents, measured with `vaf bench`
on real hardware: speed, tool calls, the right answer, and why a model
is fast or slow.** Much is written about models; this page keeps what
we measured. Add your own runs: the command, the hardware, the table.

How the bench works (two prompts as a chat would send them, a weather
stand-in, the agent's tools and options): [the vaf command](cli.md#measuring-models).
As flow builders, `vaf bench-build` measures them:
[measuring builders](cli.md#measuring-builders).

## In short: which model for what

What the runs below measured, as a choice (November 2026):

| Role | Take | Why |
|---|---|---|
| **Building flows** (`vaf_flow_writer`, *Build a flow*) | `qwen3.8:27b` with the default thinking: about 22 GB of graphics memory with the builder's 64K context (a 24 GB graphics card) | in the comparison of 2026-12-05 the only one with all three right and no round, its *minutes* merging duplicates with an agent, by meaning; five of six right before; 38 to 56 minutes for the three requests; nothing leaves the computer: [side by side](#qwen4-as-a-flow-builder-2026-12-04) |
| Building flows, fast | `qwen4` with `think: high` and `draft_num_predict: 2`: about 25.5 GB of graphics memory with the builder's 64K context (a 32 GB graphics card, or 64 GB of shared memory), its n-gram table in the computer's RAM on top | in six runs *sources* right in 4, *reminders* in 6, *minutes* always in the right shape but never merging duplicates by meaning; 4 to 10 minutes a build with the review, less than half of qwen3.8:27b's time; most builds need a round for a slip of form, which the check catches; read a built flow before you trust it (2026-12-04/05): [as a builder](#qwen4-as-a-flow-builder-2026-12-04) |
| Building flows, a second choice with 64 GB | `inkling-2-mini` with `think: medium` (about 22 GB with Ollama 0.40.19) | one and a half to two times as fast as qwen3.8:27b; with every fix in two runs each four of six right (qwen3.8:27b: five of six), each with a broken or weak build now and then (2026-11-26/27): [as a builder](#as-a-flow-builder-2026-11-26) |
| Building flows in the cloud, when the request may leave the computer | `inkling-2-small:cloud`, `glm-5.3-flash:cloud` or `beam:cloud` (a project copy of `vaf_flow_writer` with that model, `ALLOW_CLOUD_MODELS=true`) | inkling-2-small built all three requests right in 3 minutes for about 7 cents (2026-11-27), glm-5.3-flash and beam in 5 to 7 minutes for a few cents (2026-11-11); glm-5.3-flash with the more thorough flows. The request, the names and descriptions of the project's agents, tasks and tools, and the trial's messages go to the cloud; the flow then runs locally. `glm-5.3:cloud` built as well, at ten times the price |
| Running flows, agents, chat | `gemma4:26b` (32 GB or more), else `gemma4:12b` (the default) | fast, right in the bench, the best dossier in *Synthesize documents* |
| Small computers (8–16 GB) | `gemma4:e4b`, `gemma4:e2b` | the small ones that call tools and compare right; a small model's slips in long flows |
| Reranking the knowledge search | with a System One model pulled anyway: `VAF_KNOWLEDGE_RERANK=decision` with `d3:2b` (51/68 on place 1, 0.9 s) or `d3:4b` (54/68, 2.2 s); else `VAF_RERANKER_MODEL=gemma4:e2b` | a decision model judges all ten candidates in one call and put more on place 1 than any dedicated reranker; without one, e2b is as good as Qwen3-Reranker 0.6B and as fast ([Reranking](#reranking-the-knowledge-search-2026-11-16)) |

The first start offers these as sizes (*Small*, *Standard*, *Large*),
which only fill in `VAF_DEFAULT_MODEL` and `VAF_BUILDER_MODEL`. A flow built on a big computer runs on a small one: the builder is
needed once, the flow every day. Read a built flow before you trust it
(the check and the trial catch the form, not every mistake of meaning):
[As flow builders](#as-flow-builders-vaf-bench-build-2026-11-02).

What did not make local building better (2026-11-10/11): more thinking
(`qwen3.8:27b` with `think: xhigh`: care in details, twice the time, the
same structure), a bigger dense model (`ripple-preview`, 65B: right, the
same way, four times as long), smaller or MoE models (more flows that pass
the check and do not do the job). On a computer like the one below
(Ryzen AI Max 385, 64 GB unified memory, about 256 GB/s), the speed of
answers is set by the memory bandwidth: every token reads all active
weights once (`ripple-preview`, 39 GB: 5.4 tokens a second;
`qwen3.8:27b`, 17 GB: 23–24 in the table below); more memory at the same bandwidth only
fits bigger models, it does not make them faster. Graphics cards are
several times faster, but 24–32 GB rarely fit a builder and a working
model side by side. Long inputs are bound by prefill (250–330 tokens a
second here): short, stable system prompts (the prompt cache), documents
in parts and `think: false` for simple tasks help most.

## Ryzen AI Max 385, 64 GB, Vulkan (2026-11-02)

Linux, Ollama 0.40.11, agent `vaf_default` (`num_ctx` 32768,
`num_gpu` 99, `draft_num_predict` 4). Prompt 1 after unloading the model
(cold), prompt 2 in the same session. *Cities*: all four looked up;
*warmest*: the last line names the warmest city (known from the
stand-in's numbers).

| Model | Total cold / warm | Writing | Reading (prefill) | Cities | Warmest | Memory |
|---|---|---|---|---|---|---|
| `gemma4:26b` | 34.2 / 30.6 s | 53–60 tok/s | 1,400–2,000 tok/s | ✔ | ✔ | ~19 GB |
| `qwen3.6:35b` | 34.5 / 30.7 s | 62–64 tok/s | 1,300–1,900 tok/s | ✔ | ✔ | 22.2 GB |
| `gpt-oss:20b` | 31.0 / 22.1 s | 47–48 tok/s | 2,400–3,350 tok/s | ✔ | ✔ | 13.2 GB |
| `bvassie/gemma4:26b-a4b-it-qat-mtp` | 31.2 / 22.5 s | 57–65 tok/s | 1,500–2,750 tok/s | ✔ | ✔ | ~19 GB |
| `gemma4:12b` | 42.9–49.2 / 47.6–57.8 s | 41–46 tok/s | 700–1,560 tok/s | ✔ | ✔ | ~8 GB |
| `bvassie/gemma4:12b-it-qat-mtp` | 38.4–44.1 / 44.2–47.3 s | 45–51 tok/s | 780–2,160 tok/s | ✔ | ✔ | ~8 GB |
| `gemma4:12b-it-qat` | 57.6 / 72.1 s | 23 tok/s | 810–1,170 tok/s | ✔ | ✔ | 8.7 GB |
| `gemma4:e4b` | 24.5 / 32.1 s | 64–67 tok/s | 1,800–2,500 tok/s | ✔ | ✔ | small (draft head) |
| `gemma4:e2b` | 17.0 / 21.4 s | 96–105 tok/s | 2,800–3,800 tok/s | ✔ | ✔ | small (draft head) |
| `qwen3.5:4b` | 30.6 / 32.1 s | 48–51 tok/s | 1,600–2,400 tok/s | ✔ | ✘ | 3.7 GB |
| `nemotron-3-nano:4b` | 12.2 / 37.2 s | 61–65 tok/s | 2,450–5,570 tok/s | ✘ 1/2, then ✔ | ✔ | 3.2 GB |
| `llama3.2:3b` | 15.2 / 8.7 s | 63–72 tok/s | 2,000–3,100 tok/s | ✔ | ✘ | 6.4 GB |
| `granite4.2:8b`, `think=false` | 45.9 / 34.2 s | 27–30 tok/s | 1,370–3,500 tok/s | ✔ | ✔ | 11.4 GB |
| `granite4.2:8b` | 71.7 / 78.0 s | 27–31 tok/s | 1,350–3,170 tok/s | ✔ | ✔ | 11.4 GB |
| `qwen3.5:9b` | 42.4 / 45.0 s | 32–33 tok/s | 1,200–1,780 tok/s | ✔ | ✘ | 6.2 GB |
| `devstral-small-2:24b` (2026-11-03) | 110.9 / 78.2 s | 12.5–12.7 tok/s | 350–460 tok/s | ✔ | ✔ | 20.0 GB |
| `mistral-small3.2:24b` | 449.9 / 173.8 s | 13–14 tok/s | 280–1,050 tok/s | ✔ | ✔ | 20.0 GB |
| `mistral-nemo:12b-instruct-2407-q5_K_M` | 64.4 / 75.2 s | 21–23 tok/s | 520–780 tok/s | ✔ | ✘ | 14.3 GB |
| `granite4.2:30b`, `think=false` | 120.1 / 89.7 s | 10–10.5 tok/s | 300–900 tok/s | ✔ | ✔ | 26.9 GB |
| `granite4.2:30b` | 261.3 / 314.0 s | 10–11 tok/s | 465–1,230 tok/s | ✔ | ✔ | 26.9 GB |
| `qwen3.8:27b` | 107.9 / 80.8 s | 23–24 tok/s | 350–540 tok/s | ✔ | ✔ | 17.4 GB |
| `qwen3.6:27b` | 82.5 / 84.0 s | 22–25 tok/s | 350–530 tok/s | ✔ | ✔ | 17.5 GB |
| `gemma4:31b` | 111.3–113.6 / 106.2–125.7 s | 18–20 tok/s | 270–400 tok/s | ✔ | ✔ | ~19 GB |
| `bvassie/gemma4:31b-it-qat-mtp` | 107.5 / 105.4 s | 21–22 tok/s | 300–435 tok/s | ✔ | ✔ | ~18 GB |
| `deepseek-r1:32b` | 51.4 / 56.6 s | 11 tok/s | – | ✘ none | – | 28.8 GB |
| `qwen2.5-coder:32b` | 40.4 / 8.0 s | 10.5 tok/s | – | ✘ none | – | 28.8 GB |
| `phi4-mini:3.8b` | 7.3 / 1.1 s | 57–60 tok/s | – | ✘ none | – | 7.5 GB |
| `llama3.3:70b` | did not start: not enough GPU memory with num_ctx 32,768 | | | | | ~43 GB weights |
| `glm-4.7-flash` (2026-11-10, Ollama 0.40.16) | 93.0 / 119.3 s | 21–27 tok/s | 320–324 tok/s, no cache | ✔ | ✔ | 20.8 GB |
| `glm-4.7-flash`, `think=false`, `temperature=0.6` | 76.3 / 102.1 s | 21–27 tok/s | 332–336 tok/s, no cache | ✔ | ✔ | 20.8 GB |
| `ripple-preview` (65B dense, 2026-11-10) | 481.0 / 311.3 s | 5.4 tok/s | 253–255 tok/s | ✔ (+calculator) | ✔ | 39.3 GB |
| `nemotron-3.5-lightning` (hybrid Mamba-Transformer MoE, 32.9B, 2026-11-10) | 49.2 / 36.9 s | 57–59 tok/s | 1,000–1,500 tok/s cold, later calls from the cache | ✔ | ✔ | 25.9 GB |
| `gemma4:26b` again (2026-11-10, same session) | 36.3 / 33.6 s | 57–58 tok/s | 1,100–2,000 tok/s | ✔ | ✔ | ~19 GB |
| `flint` (39.8B, NVFP4, 2026-11-10) | 53.9 / 33.4 s | 50–51 tok/s | 1,650–2,540 tok/s | ✔ (+get_current_datetime) | ✔ | 22.4 GB |
| `qwen3.8:27b` again (2026-11-15, Ollama 0.40.16: an update meant for Vulkan had not been installed; `vaf_default` with one tool more, `openalex_search`) | 121.5 / 60.1 s | 21–24 tok/s | 328 / 676 tok/s | ✔ | ✔ | 18.4 GB |
| `gemma4:26b`, the same | 37.6 / 28.9 s | 58 tok/s | 1,530–2,120 tok/s | ✔ | ✔ | (1.3 GB shown) |
| `gemma4:12b`, the same | 47.6 / 49.2 s | 41 tok/s | 1,040–1,550 tok/s | ✔ | ✔ | (2.2 GB shown) |
| `qwen3.8:27b` (2026-11-19, Ollama 0.40.17-rc1, three runs) | 104.6–111.7 / 80.4–87.5 s | 20.7–23.7 tok/s | 343–545 tok/s; new tokens 195–231 tok/s | ✔ | ✔ | 18.4 GB |
| `gemma4:26b`, the same | 35.7–40.7 / 23.8–38.8 s | 54.1–61.8 tok/s | 1,547–3,236 tok/s; new tokens about 900–1,100 tok/s | ✔ | ✔ | (1.3 GB shown) |
| `nemotron-3.5-lightning`, the same (`vaf_default` without `draft_num_predict`: its own 2) | 49.3–59.9 / 35.0–55.7 s | 65.0–74.4 tok/s | 1,527–3,446 tok/s; new tokens about 900–1,000 tok/s | ✔ (+get_current_datetime once) | ✔ | 25.7 GB |

Run again on 2026-11-15 (the same Ollama; an update had failed): the
speeds are those of before within the spread of single runs;
`qwen3.8:27b`'s second prompt was faster (60 s against 81 s) by its cache,
not by reading. Ollama's `ps` showed only 1.3 and 2.2 GB for the gemma4
models (19 and 8 GB before), though they ran as fast and wholly on the
GPU: what it reports varies, not what they use.

Run three times on 2026-11-19 (Ollama 0.40.17-rc1), the three candidates
for Trico. All three read only the new tokens of a call; each call in the
bench brings about 5,700 new ones (the weather data of a tool result), so
the seconds per call are the reading pace of new tokens: `qwen3.8:27b`
about 200–230 per second (26.8 s for +5,681), `gemma4:26b` and
`nemotron-3.5-lightning` about 900–1,100 (6.4 s and 6.7 s for the same).
(A first reading as "qwen3.8:27b has no cache" was wrong: reading all
12,600 tokens anew would have taken about 55 s.) In a long chat that is
qwen's cost of each tool round: a PDF page set of 10,000 tokens takes it
about 45 s to read, on top of its 15 tok/s writing with 64k. Two runs
with `LLAMA_ARG_CHECKPOINT_MIN_SPACING_NT=0` on `ollama serve` (more
checkpoints for hybrid models, from ollama/ollama#19767) changed nothing:
the same 5,546 new tokens in 26.7–26.8 s. The cache already worked; the
reading pace is the model's. What the three took on the graphics side while
loaded (num_ctx 32,768, read from the system, not `ollama ps`): `qwen3.8:27b`
21.0 GB VRAM + 0.2 GB GTT, `gemma4:26b` 19.8 + 0.3 GB (`ollama ps` said
1.3), `nemotron-3.5-lightning` 24.9 + 0.2 GB: about 4–5 GB more, most of
it its larger weights (32.9B against 25–27B). With num_ctx 65,536 the
context's cache shows: `qwen3.8:27b` 23.4 GB (+2.4 GB for 32k tokens
more), `nemotron-3.5-lightning` 25.3 GB (+0.35 GB: its Mamba layers keep a
state of fixed size, only its few attention layers grow); at about 128k
qwen would take more than nemotron. The speeds stayed (qwen writing 20
tok/s with the same 19,000 tokens in use, against 21–24 with 32k).
`nemotron-3.5-lightning` now writes 65–74 tok/s (its own draft value 2,
no longer the 4 of `vaf_default`); how long it thinks varies (1,500–3,100
tokens an answer), so it took 35–56 s warm, against 24–39 s for gemma and
80–88 s for qwen. The first prompts are about 1,000 tokens longer than on
2026-11-02 (more tools in `vaf_default`).

`inkling-2-mini` as Trico (2026-11-29, after its update, `think: low`,
Unsloth's sampling, tried in the Workbench): it uses the tools very well
and keeps a very matter-of-fact tone, but writes only 18–28 tok/s there
(38 in the bench's short answers) and reads new tokens at about
310–360 a second: too slow for a conversation partner, and drier than
Trico is meant to be. gemma4:26b stays the model for Trico.

Ranges where a model ran twice. *Reading* is the reported prompt tokens
over the prefill seconds: with the cache it counts tokens that were not
read again, so it is a comparison, not a pace.

### What it shows

- **Multi-token prediction (MTP) doubles the writing.** A small draft
  head guesses several tokens, the model checks them at once; the answers
  stay the same. Ollama's own `gemma4:12b` and `gemma4:26b` have one now;
  `gemma4:12b-it-qat` has none and writes half as fast (23 against 41–46
  tokens/s). Pull Ollama's tags again after an Ollama update.
- **`gpt-oss:20b` keeps up with `gemma4:26b`** (31/22 s against 34/31 s,
  both right) with 13 GB instead of ~19: also a mixture of experts (about
  3.6B active), in OpenAI's MXFP4 format, and the cache works (each later
  call read its new 2,000–2,500 tokens in about 2.5 s). Its template
  writes the tools more compactly (4,808 prompt tokens against 5,850).
  It thinks by default; it was measured that way.
- **`qwen3.6:35b` is qwen as a mixture of experts** (`qwen35moe`, about
  3B active): the fastest writer measured (62–64 tokens/s), right both
  times, three times as fast as the dense `qwen3.8:27b`. As a builder it is not
  as good: [see below](#as-flow-builders-vaf-bench-build-2026-11-02).
- **`gemma4:e2b` is the small one that works:** about 2B effective
  parameters with a draft head, 96–105 tokens/s writing, 17/21 s, and with
  `gemma4:e4b` (about 4B effective, 64–67 tokens/s, 25/32 s) the only
  models under 8B that also named the warmest city. `qwen3.5:4b` and
  `llama3.2:3b` looked up the cities and got the comparison wrong;
  `nemotron-3-nano:4b` stopped after one city in its first prompt;
  `phi4-mini:3.8b` called no tool at all.
- **`granite4.2:8b` with `think=false` matches `gemma4:12b`:** 46/34 s
  against 43–49/48–58 s, both right; it writes slower (27–30 against
  41–46 tokens/s, no draft head) but less (600–760 tokens per answer).
  With thinking it took 72/78 s. It reads no images; `gpt-oss:20b` is
  faster still with a little more memory.
- **`granite4.2:30b` is right, but slow and wordy:** 10 tokens/s, and
  1,800 tokens per final answer (it thinks at length): 4–5 minutes per
  prompt. The 10 tokens/s are what a dense 30B model without a draft head
  writes here (`ollama show`: architecture `granite`, 29.3B, all on the
  GPU), like `deepseek-r1:32b` and `qwen2.5-coder:32b`; the wordiness
  is what costs. With `think=false` (2026-11-03): 120/90 s instead of
  261/314, right both times, 600 tokens per answer instead of 1,800: as
  fast as `gemma4:31b` and `qwen3.8:27b`, though it writes at half their
  pace. Reading new tokens stays slow (150–200 per second, about 30 s for
  a tool result of 4,400 tokens). The bench first called its calls uncached; they were not (it
  reads new tokens at 160–180 per second either way): the note's measure
  now comes from the model's first, cold call only.
- **A mixture of experts is faster than a dense model of half its size.**
  `gemma4:26b` works with 4B of its 25B parameters per token and beat
  `gemma4:12b` (all 12B work) in every row; it needs the memory for all
  of them (~19 GB).
- **The same model twice differs by up to 15 %:** `gemma4:31b` took
  106 s and 126 s warm in two runs (the second with one call more). Read
  differences below that as noise.
- **Q4_0 (QAT) against Q4_K_M** makes a few percent (12B, 26B and 31B
  alike): the community MTP
  builds on Google's quantization-aware weights write a little faster
  than Ollama's tags with the same draft head. Not worth a community
  model you cannot pull again (`ollama cp` keeps one under your own name).
- **A model that cannot see the tools.** `deepseek-r1:32b` lists *tools*
  in `ollama show`, but its first prompt had 1,225 tokens where the
  agent's system prompt and tools make 5,850: its chat template leaves
  them out. It never called a tool. The bench notes this by itself now.
  `qwen2.5-coder:32b` had the tools in its prompt (5,369 tokens) and still
  called none: 52 tokens, then it stopped (its fast times are answers
  without work). The bench now shows the start of such an answer and says
  when the model wrote its call as text. `phi4-mini:3.8b` wrote "I will
  use the `bench_weather_forecast` tool" and stopped there: it names the
  tool and does not call it (the bench says so too).
- **The cache decides what a tool round costs.** Each tool round sends
  the whole conversation again; Ollama reads only the new part when the
  start is unchanged. gemma4 and qwen use it; `mistral-nemo` read 12,146
  tokens again for 17 new ones (its template puts the tools before the
  last message, so the start changes every round). The bench notes such
  calls now.
- **An answer that does not end.** `mistral-small3.2:24b` wrote 5,508
  tokens as its first answer (two cities' weather; the others wrote
  300–1,000): 7.5 minutes at 14 tokens/s. Like `mistral-nemo` it reads
  the whole prompt again each tool round (its template). The bench now
  notes an answer over 3,000 tokens, and says when a line repeats.
- **`devstral-small-2:24b` (Mistral, dense, no thinking) is right and as
  fast as `qwen3.8:27b`** (111/78 s), writing 12.5 tokens/s with short
  answers (270–680 tokens). Its tool rounds use the cache, but a new
  message does not: prompt 2's first call read all 11,919 tokens again
  (46.9 s, the cold pace). In a long chat every message costs a full
  prefill; in a flow, where each agent step starts its own conversation,
  it hardly matters. The bench's note now looks across the prompts of a
  session too (it only looked inside a prompt and missed this).
- **Big and dense is slow to read.** `qwen3.8:27b` reads about 220 new
  tokens per second, `gemma4:31b` about 170 (and writes 19–20 tokens/s
  even with its draft head), `gemma4:26b` about 850: a flow build with qwen takes
  10–20 minutes, though its drafts were the most reliable. `qwen3.6:27b`
  reads and writes at the same pace (same architecture): between the
  versions, pick by what they write, not by speed
  ([Build a flow with small models](../plans/builder_journey.md)).
- **Finding the data is not reasoning on it.** Every model with working
  tools looked up all four cities; `qwen3.5:9b`, `mistral-nemo` and
  `llama3.2:3b` then named the wrong city as the warmest. The 3B model is
  by far the fastest (9–15 s) and fine for a lookup, not for a comparison.
- **`glm-4.7-flash`: no prompt cache in the bench, but in the chat**
  (2026-11-10): in `vaf bench` a call whose prompt had grown by one tool
  result (+4,400 tokens) read the whole prompt again (30 s), with thinking
  and with `think=false` alike. In the chat, with the weather skill and
  `generic_api_request` (one or two calls a round), the cache worked
  (21,800 tokens in 10.6 s): 32–47 s for a weather question, about twice
  as long as `gemma4:26b` (22 s), whose answer had the weekday wrong while
  GLM's summary contradicted its own table. The clearest difference is the
  size of the tool results (the bench's hourly stand-in adds 4,000–5,700
  tokens a round, the chat a few hundred); the cause is open. Its chat
  template is built into Ollama (`renderer glm-4.7`); Ollama's debug log
  (`OLLAMA_DEBUG=1`) shows per request how much came from the cache. For a
  mixture of experts it is slow here (21–35 tok/s writing, about 330
  reading without the cache, against 53–64 and 1,300–2,000 for
  `gemma4:26b` and `qwen3.6:35b`).
- **`nemotron-3.5-lightning` keeps up with `gemma4:26b`** (2026-11-10):
  a hybrid of Mamba and attention layers with experts (`nemotron_h_moe`,
  32.9B, 25.9 GB), right in both prompts, writing as fast as gemma4:26b
  (57–59 tok/s), within 15 s of it overall because it thinks longer
  (1,300–1,800 tokens an answer against 770–1,080). Its later calls in a
  turn came from the cache (+2,900 tokens in 3.5 s). The small
  `nemotron-3-nano:4b` missed its first tool call; this one did not. A
  family of its own next to gemma and qwen, worth a run in a flow and as
  builder (`vaf bench-build`). In the chat ("the weather tomorrow in
  Munich and Hamburg", weather skill and `generic_api_request`) it was the
  only one of three without a mistake (the weekday, the values, the
  summary), in about 45 s warm against 22 s for `gemma4:26b` (weekday
  wrong) and 47 s for `glm-4.7-flash` (a summary against its own table):
  it writes as fast as gemma but nearly twice as many tokens. With
  `think=medium`, `draft_num_predict=2` and `temperature=0.6` (53.4 / 39.7
  s) it wrote faster (68–69 tok/s: its draft head is made for 2, the
  model's own default, not the 4 of `vaf_default`) but no shorter (2,100
  and 1,700 tokens): `medium` does not cut the thinking here. For this
  model an agent of its own with `draft_num_predict: 2`.
- **`draft_num_predict`: the model's own value** (2026-11-10). gemma4:12b
  and gemma4:26b bring 3 (`ollama show`), nemotron-3.5-lightning 2. For
  gemma4:12b 3 and 4 wrote equally fast (40–40 against 40–44 tok/s, 45/48
  against 40/52 s, the same answers), nemotron wrote faster with its 2 than
  with 4. The agents VAF ships no longer set it (the measurements above
  ran with 4); an agent sets it only for a model without a value of its
  own or after measuring.
- **`flint` is as fast as `gemma4:26b` warm** (2026-11-10): 39.8B in
  NVIDIA's 4-bit format NVFP4, which ran 100 % on the GPU here (Vulkan,
  AMD), 22.4 GB; right in both prompts, 33.4 s warm against gemma's 33.6 s,
  writing 50–51 tok/s and reading fastest of the three (up to 2,540 tok/s);
  the cache works within a turn. It thinks more than gemma (1,200–1,600
  tokens an answer), so its cold start took 53.9 s. A third fast family
  next to gemma4 and nemotron; as builder not measured yet.
- **`ripple-preview` (65B dense, made for agentic coding) fits, but
  crawls:** 39.3 GB at Q4_K_M ran 100 % on the GPU with a 32k context,
  right in both prompts, but writes 5.4 tokens/s and thinks long (1,100–
  1,900 tokens an answer): 5 to 8 minutes where `gemma4:31b` needs about 2
  for the same right answers.
- **The memory a model needs is its weights plus the context's cache.**
  `llama3.3:70b` (about 43 GB at Q4_K_M) did not start with a 32k context
  on 64 GB of shared memory: "radv/amdgpu: Not enough memory". The bench
  now says what to try (`--num-ctx 8192`, a smaller quantization, a larger
  GPU share of the memory).

### In a flow: *Synthesize documents*

The same four papers and question, the model as `text_summarizer` (35
calls: 30 parts, 4 overviews, the dossier); the runs of 2026-11-02:

| Model | Time | Dossier: tokens out | Sources cited | Numbers | What stands out |
|---|---|---|---|---|---|
| `gemma4:26b` | 3:46 | 1,076 | 3 of 4 | 1, right | the first run to name a real contradiction (calling as a "transcendent summons" against "pro-self" modern calling) and the kinds of calling (religious, secular, modern) |
| `qwen3.6:35b` | 4:01 | 1,507 | 3 of 4, under a wrong name | none | **invented a file name** (`fpsyg-11-552828-with-cover.pdf`) and put the workaholism findings of another paper under it; the check caught both; a section on what documents lack |
| `gpt-oss:20b` | 9:04 | 3,176 | 4 of 4 | 11, all in the summaries | the most numbers (B, r, indirect effects, confidence interval), weaker definitions, an open question "why does this document say nothing"; it thinks although the agent says `think: false` |
| `gemma4:e2b` | **2:05** | 955 | 2 of 4 by name, one under the task's example name | none | 113 tokens/s; fpsyg-10's job involvement and job crafting, the mediations; but it took the task's example file name ("Calling_2021.pdf") for behavsci and its label "— the question it is about" into the title; English headings (fixed in the task: no example name any more, the question and the sources stand alone) |
| `gemma4:e2b`, new task | **1:15** | 1,129 | 4 of 4 | none | with the task without an example name: every citation right; the kinds of calling, the "enthusiastic addict", job involvement; but English and German sentences mixed |
| `gemma4:e4b`, new task | 3:37 | 1,341 | 4 of 4 | 9, all in the summaries | every citation right, z = 2.30 and 0.724; but mostly English, a list of copied definitions (some twice), open questions of the "document X does not detail" kind |
| `gpt-oss:20b`, `think: "medium"` | 7:46 | 1,935 | 4 of 4 (names shortened) | 5 correlations | the job orientation's negative correlations too, fpsyg-10's job crafting remark; no contradiction named, no kinds of calling; good open questions |
| `gpt-oss:20b`, `think: "low"` | 3:43 | 963 | 2 of 4 | none | as fast as gemma4:26b, five good open questions; but half the sources, "contradictions" that are only differences of scope, and one sentence that contradicts the one before (no source on workaholism and calling, after citing one) |

`gemma4:26b` wrote the best dossier in the shortest time. A wrong
citation (qwen3.6:35b) is the worst kind of mistake in a dossier: it
reads right. The check at the end of the flow found it; that is what it
is for. gpt-oss:20b wrote its file names with non-breaking hyphens
(U+2011): the check read none of them (fixed). gpt-oss cannot switch its
thinking off (`false` does nothing); with `think: "low"` it is as fast as
gemma4:26b but loses what its thinking gave it: sources and numbers;
`"medium"` keeps most of it at twice gemma4:26b's time. It shortens file
names (`behavsci‑13‑00684`): the check now counts that as cited.

### As flow builders: `vaf bench-build` (2026-11-02)

Five models as `vaf_builder`, two requests each, overnight. The flows
read by hand afterwards: does the flow do what the request asks?

| Model | Minutes (sources / reminders) | Errors per check | The flows |
|---|---|---|---|
| **`qwen3.8:27b`** | 11.5 / 7.4 | 0 / 0 | both right at the first draft; *reminders*: one script groups per customer, the review shows the list with OK and cancel, a new task for the letter, German letters: the reference for this request |
| `gemma4:31b` | 6.8 / 6.9 | 0 / 1 → 0 | both usable; the review shows the raw overdue rows (its own summary unused), English letters |
| `gemma4:26b` | 8.6 / 3.8 | 4 → 1 → 0 / 1 → 0 | *sources* right; *reminders*: the review shows **no list**, a check per draft instead |
| `qwen3.6:35b` | 5.2 / 8.3 | 5 → 0 / 5 → 10 → 0 | *sources* broken: a script reads `url` from the ratings, which have none: a table without URLs, `keep` empty; *reminders* works, but the review has no cancel |
| `gpt-oss:20b` | 4.7 / 4.2 | 2 → 0 / 4 → 1 → 0 | *sources*: `knowledge_add` takes the computed list, **not your `keep`** (the review changes nothing), `max_chars` 4000 instead of 8000; *reminders*: cancel ignored, a script maps the drafts from the wrong step's result |

- **0 errors does not mean right.** All ten builds ended without errors
  and with a trial, and three have a bug the check did not see: a field a
  Python script reads that is not there, a review whose answer no step
  uses, a cancel button without a condition after it. The last two are
  warnings of the check now (both gpt-oss:20b's flows get one).
- **qwen3.8:27b is the builder**: the slowest, but the only model with
  two right flows at the first draft. `gemma4:31b` comes second; the fast
  mixtures of experts (`qwen3.6:35b`, `gpt-oss:20b`) write flows that pass
  the check and do not do the job.
- In this run the project still had the example *Collect sources* (flow,
  `source_rater`, `rate_source`): every model reused the agent and task,
  and could see the flow. The bench now removes them for this request.
- **`nemotron-3.5-lightning` builds nothing** (2026-11-10, its own
  defaults: thinking on, temperature 1): no flow in three requests
  (*sources* 33 minutes, *minutes* 27, *reminders* aborted after 8 by
  Ollama's token repeat limit). Instead of writing the files it loaded the
  builder's skills again and again (25 `load_skill_profile` calls in one
  build, although `vaf_builder` has them in its system prompt already),
  until the tool limit or the context ran out (up to 119 % of 64k, 18,000
  to 58,000 tokens written a round), and sent the check a sentence ("I
  need to write the files now …") instead of a flow. Good in the chat,
  no builder.
- **`qwen3-coder` is fast and builds nothing usable** (2026-11-10, a
  mixture of experts without thinking, 30.5B, 24.4 GB with two slots):
  2.5, 9.4 and 11.9 minutes for the three requests, no flow that does its
  job. *sources* passed the check (`1 → 0`), but its script took
  `scrape_website`'s result for a dict with `text` and `url` (in a flow
  it is the text): no page gets through, and the URLs are lost anyway; the
  trial warned that the rating loop had nothing to go over, which as a
  warning started no further correction. *reminders*: three rounds of
  announcements and a summary ("I've created a complete flow …") without
  a code block. *minutes* (`3 → 5 → 1`): split a transcript that fits,
  a review step without a form whose answer the next loop goes over as
  if it were the task list (the trial caught it), the mail agent
  `email_manager` for the drafts. Without thinking, speed does not make
  a builder.
- **Ten builders, one request** (2026-11-11, *sources*, with the checks
  for `loop.item` and for task inputs a prompt does not use; read by hand
  afterwards):

  | Model | Minutes | Errors per check | The flow |
  |---|---|---|---|
  | **`qwen3.8:27b`** | 12.1 | 4 → 0 | right: pages paired with their hits by position, the URL from the hit, a table and the useful URLs from one script |
  | `ripple-preview` | 46.1 | 0 | right, the same way, with a list of the dropped pages and why |
  | `qwen3.6:35b` | 5.8 | 2 → 0 | works: the rater gets the URL and gives it back, the table and `keep` take it from the answer |
  | `gpt-oss:20b` | 3.8 | 1 → 0 | works: a script inside the loop keeps URL and text together; the review shows the raw ratings, no table |
  | `gemma4:26b` | 7.3 | 1 → 1 → 0 | works, but 4 hits a query and 4,000 characters a page instead of the asked 8 and 8,000 ("to align with the tool specifications") |
  | `gemma4:31b` | 13.6 | 1 → 0 | broken: its script reads each search as `{'web_search': …}`, a loop's result is the step's result itself: no hits, nothing read |
  | `flint` | 11.5 | 0 | broken: the script that should join hits and texts ignores the hits, the URLs are lost |
  | `ornith-1.5:35b` | 12.8 | 5 → 0 | broken: the useful list and `keep` take the URL from ratings that have none |
  | `glm-4.7-flash` | 18.2 | 4 → 1 → 2 | no flow: its rating task never uses `topic` (the new check), the last round made it worse |
  | `nemotron-3.5-lightning` | 8.6 | 5 → – | no flow: Ollama aborted on its token repeat limit |
  | `beam:cloud` (an Ollama cloud model, as reference; run the same evening, about 0.01 USD) | 1.1 | 0 | right at the first draft, the same way as qwen3.8; its scripts also accept results keyed by step id, guarding against the mistake gemma4:31b made |
  | `glm-5.3:cloud` (cloud reference, about 0.26 USD) | 3.5 | 0 | right at the first draft and the most careful: the only one with `on_error: collect` on the rating loop too (a failed rating shows as such, like the template's), the URL taken from the search on purpose ("the model does not echo URLs"), a table of all sources with their count |

  `beam:cloud` then built all three requests (2026-11-11, 20:33): *sources*
  0.8 minutes right, *reminders* 1.4 (`1 → 0`) right (grouped per customer
  in a script, the review shows the list with *Erstellen*/*Abbrechen*, one
  German draft per customer), *minutes* 2.9 (`5 → 0`) right (sections as
  asked, the review list written by a script and read back by a script
  after your corrections, *offen* without a mail, an overview at the end;
  thinking only for extracting and merging). Three of three in about five
  minutes for a few cents: as right as `qwen3.8:27b`, ten times as fast.

  `glm-5.3-flash:cloud` built all three right too (2026-11-11, 20:40;
  1.6, 2.5 and 2.7 minutes, at most one correction), in places more
  thoroughly: *sources* with `on_error: collect` on the rating like the
  big GLM-5.3; *reminders* comparing dates as dates (`fromisoformat`, rows
  with an unreadable date counted), totals and days overdue per customer,
  a field to skip customers in the review, the existing `letter_writer`;
  *minutes* merging duplicate tasks in a script (same person, similar
  wording) instead of a model, two text fields in the review (with a
  person, open) read back by a script. It thinks more than beam (18,000
  to 36,000 tokens a draft). `glm-5.3:cloud` built *minutes* right as
  well (3.7 minutes, no correction), merging only tasks of the same
  wording (and saying so in its answer); its draft round thought 50,638
  tokens and filled 99% of the builder's 65,536-token context, a little
  more and the draft would have been cut. Cost by Ollama's usage page
  (prices of 2026-11-11): beam under a cent per request, about 2 cents for
  all three builds; glm-5.3-flash about 6 cents for all three; glm-5.3
  26 cents for *sources* and 23 for *minutes*. Beam and glm-5.3 read
  most of a correction round from the prompt cache (58–98%),
  glm-5.3-flash 24–32%.

  `qwen3.8:27b` with `think: xhigh` (2026-11-11, 21:11, *reminders*
  only): right at the first draft, 9.9 minutes and 10,208 tokens out
  against 5.8 minutes and 5,679 tokens with the default (2026-11-03).
  The same structure; more care in the details: `concurrency: 2` and
  `on_error: collect` on the drafts, a language input, more spellings of
  "not paid", amounts with € and a decimal comma, the invoice list
  prepared by the script. Both compare due dates as text (right for ISO
  dates only), neither offers to skip a customer. Twice the time for
  details a correction by hand also gives; one run each.

  `muse-glimmer` (local, 2026-11-11, 22:19): *sources* right (14.9
  minutes, no correction; pages paired with their hits, the URL from the
  hit; for once two of five pages loaded, so the trial reached the
  rating), *reminders* right (14.6 minutes, `1 → 0`: `output` named a
  step inside the condition; dates compared as text, a letter task with
  only a body), *minutes* **broken** (11.9 minutes, `0` errors, two
  warnings): its scripts read each loop result as `{'extract': …}` and
  `{'draft_mail': …}`, keyed by the step's id, so no task and no draft
  arrive; the trial warned that the mail loop had nothing to go over,
  and the warning started no correction. Besides: `split_text` by
  paragraph (one agent call per paragraph of a long transcript), only
  identical tasks merged, the review as raw JSON in a text field.

  `lfm2.5:24b` (local, 2026-11-11, 23:00): **no flow** for any of the
  three, after two corrections each: *sources* 8.8 minutes (`2 → 1 → 6`),
  *reminders* 9.4 (`4 → 3 → 2`), *minutes* 13.4 (`19 → 14 → 11`). It
  does not write VAF's flow format: inputs as `topic: string`, loop steps
  without `type`, scripts as quoted one-line strings in the frontmatter
  instead of a ```` ```python ```` block, a missing closing `---`; the
  corrections fixed one thing and broke another. Fast for its size
  (about 70 tokens a second out, 9,000 to 21,000 tokens a round), but
  not a builder.

  Four of ten right or working as asked, two more working with a
  deviation. In five trials all five pages failed to load ("failed and
  kept as error entries … × 5"; the flows pass the URL right, so the pages
  themselves refused), and the rating half of those flows was never
  tried: flint's lost URLs would have shown there. `qwen3.8:27b` stays the
  builder; `qwen3.6:35b` and `gpt-oss:20b` built working flows this time,
  where both failed on 2026-11-02.

- **Again without the example** (2026-11-03, Ollama 0.40.13):
  `qwen3.8:27b` built *sources* twice more, with `think: "low"` (9.7 min,
  12,003 tokens out) and with its default `medium` (5.0 min, 4,367 tokens
  out), both at the first draft without errors, both right: its own
  rater agent (no tools, `think: false`) and task, ratings paired with
  their pages, the table and `keep` in the review, `knowledge_add` over
  `keep`. With `low`, `on_error: collect` on every loop. `low` did not
  think less: how much qwen3.8 thinks varies more from run to run (4,400
  to 12,900 tokens for the same request) than between the levels. Writing
  21–25 tokens/s, as on Ollama 0.40.11.
- **`devstral-small-2:24b` is no builder** (2026-11-03): 11.8 minutes,
  `1 → 1 → 1`, the last check still with an error. Its script read `url`
  from each search loop's result (a `{results: [...]}` per query, as the
  data note says), and two corrections with the error and the line did
  not fix it; only its last answer had the fix, unchecked. The rest:
  `text_summarizer` as the rater, a review table in a format of its own
  (`show` with `columns`), `keep` pre-filled with the ratings' `url`
  (they have none) and not only the useful ones. It writes little (about
  2,000 tokens a round, no thinking): it plans little too.
- **`granite4.2:30b` with `think: false` neither** (2026-11-03): 23.3
  minutes, `1 → 0`, but the flow has no Python at all: its two scripts
  are "built-in script helpers" VAF does not have, and no rating step
  (folded "into the filter script, which can call an agent if needed").
  It passed because a script name without a function counts as a command,
  and the trial only gives commands a sample: now an error of the check.
  It read 253,000 tokens in its first round, mostly its own checks and
  the docs, at 9 tokens/s writing.
- **`gpt-oss:20b` with `think: "high"`** (2026-11-03): 16.7 minutes,
  `1 → 1 → 1`, no trial: it closed the frontmatter before `steps:`, so
  the check found no flow and read the whole answer as YAML; three rounds
  got errors about its prose. The flow itself is the best gpt-oss wrote:
  its own rater (no tools, `think: false`), ratings joined with their
  pages by a script, a table, `keep` pre-filled with the useful ones and
  read by the last loop; one mistake left (`on_error` on the tool step,
  which the check names). *Build a flow* now repairs such a frontmatter.
  Writing 44 tokens/s, twice qwen3.8's pace; 13,000–15,000 tokens a round.
- **Again, both requests** (10:15, with the repair): *reminders* right at
  the first draft in 6.4 minutes: one script groups per customer, the
  review shows the list with *proceed* and *cancel* and a condition reads
  the click, one letter per customer with all its invoices, a new task;
  only the letters are English (the task names no language). *sources*
  failed another way: in two of three rounds its thinking filled the
  whole context (12,700 in + 20,000 out of 32,768) and the answer was
  empty; the check said "steps: Field required" and now says the answer
  is empty and why. With `think: "high"` give it room: `--num-ctx 65536`.
- **With 64k context** (13:39): no empty answer, at most 63 % of the
  context, but neither flow right. *sources* (26 minutes, `1 → 1 → 0`):
  its first draft had no `steps:` key at all (repaired now), and the last
  one reads `scraped['text']` from `scrape_website`, which gives text: each
  page fails, the rating loop gets nothing; the trial said so, as a
  warning. *reminders* (10.7 minutes, `2 → 1 → 1`): three rounds named an
  agent `reminder_writer` it never wrote ("Did you mean 'letter_writer'?";
  the check now says to write a new one). **gpt-oss is no builder yet**:
  one right flow in four builds with `high`, where qwen3.8 has four of
  four; it thinks 10,000–27,000 tokens a round, so its speed does not
  make it faster.
- **`qwen3.8:27b` once more, both requests** (14:18): both right at the
  first draft, 8.5 and 5.8 minutes, 0 errors. *sources* with its own
  rater (`think: false`) and a list of the dropped pages with the reason
  in the review; *reminders* in German, buttons and a condition, one
  draft per customer. Six of six.
- **`gemma4:31b-cloud`** (14:41, Ollama's cloud): both requests in
  seconds (5 to 6 s a round, about 1,500 tokens out, no long thinking),
  `2 → 1 → 0` and `1 → 0`, both usable, with the same small flaws as
  `gemma4:31b` here: *sources* shows the raw ratings in the review (no
  URL column) and makes `keep` a textarea it splits itself; *reminders*
  right (buttons, a condition, a draft per customer with all its
  invoices), its letters in English. The quick way to a draft on a small
  computer, if the request may go to the cloud.

### The minutes challenge

`vaf bench-build … --task minutes`: a made-up team meeting (775 words,
four people) and a request that names the goal, not the steps. A right
flow:

- splits the transcript (`split_text`) and finds the tasks part by part
  (a loop, an agent with a JSON answer: who, what, until when);
- merges them: the offer to Krume is said three times (by Anna, "geht
  über mich raus", in Clara's summary), the stand booking twice; in other
  words each time, so a model has to see that they are one (a script that
  compares the text finds none);
- resolves "bis nächsten Freitag" with today's date (`get_current_datetime`);
- shows the list in a review the person can edit, and the steps after it
  read the edited list (the check warns when they do not);
- groups by person: Anna (offer, ask for the till system access,
  reference list, flyer texts), Ben (look at the till system's interface,
  estimate by Thursday, staging by Wednesday, backup test by 20 November,
  propose the move date), David
  (stand booking by the end of the month, flyer draft), Clara (budget by
  15 November, mail to the three customers once the date is set);
- keeps the tasks nobody took on apart, without a mail: the privacy
  policy, catering at the stand;
- leaves out what is no task: the SSL certificate (done), a new post
  (nothing decided);
- drafts one mail per person in a loop, sends nothing, and ends with an
  overview as the flow's `output`.

First run (2026-11-06, Ollama 0.40.13):

| Model | Minutes | Errors per check | The flow |
|---|---|---|---|
| **`qwen3.8:27b`** | 10.4 | 0 | right at the first draft: parts of up to 1,500 words by script (whole turns stay together), an agent per part, a second agent merges the duplicates, the review as an editable list with *freigeben* / *abbrechen* and a condition, an agent reads the edited list back into data, a script groups by person and keeps the open ones apart, a draft per person, an overview as `output`; four new tasks, German |
| `gemma4:26b` | 4.8 | 3 → 0 | the shape is right (review read on, open ones without a mail, a draft per person), the parts are not: `split_text` by paragraph gives one part per turn (about 50 agent calls), and "Ben: Mache ich" alone says nothing; duplicates are merged only where the words are the same |

Neither resolved "bis nächsten Freitag" with today's date: the request
did not ask, and the date stays as said.

#### The long meeting

A flow built for the minutes request is the same
for a long meeting, only its input grows, so this is not a build task but
a file to run the flow (and a chat) on:
`src/visual_agent_forge/backend/services/bench_data/besprechung_lang.txt`.
Five people, about 3,900 words, the traps spread over all of it, and
more. 29 tasks:

- Anna: offer to Krume (by next Friday; said three times), ask for the
  till access (tomorrow morning), fix the first meeting with Grün (by the
  end of the week), offer a maintenance contract to Studio Licht (by the
  end of November), reference list (by the fair), flyer texts (after the
  offer);
- Ben: the till system's interface, estimate for Krume (by Tuesday),
  staging (by Wednesday), backup test (**27 November**: corrected from
  the 20th, which Clara's summary says again and Ben corrects), propose
  the move date, read Emil's estimate (Monday), the security updates on
  six customer sites (this week), write access to the tickets for Emil
  (right after the meeting);
- David: book the stand (by the end of the month), send Clara its cost,
  flyer draft, the social media post when the pre-order is live, the blog
  article on Krume (by mid-December): **two tasks**, not one;
- Clara: budget (by 15 November), mail to the three customers (once the
  date is set), the lawyer checks the contract for Grün (after the first
  meeting);
- Emil: the estimate for Grün's shop (by Tuesday; **first Ben's**, handed
  to Emil), close the old tickets (by the end of the month), the Christmas
  party (**open first**, Emil takes it on near the end);
- everyone: holidays into the team calendar by Friday;
- open: the privacy policy, catering at the stand, accessibility of the
  own site.

Clara's summary leaves out six of them (the maintenance offer, the
security updates, write access, the post, the blog article, the old
tickets): a flow that takes the summary for the list misses them. No
tasks: the SSL certificate and the references to Grün (done), the photos
(settled), the coffee machine (ordered), a new post (undecided), time
tracking and a plugin list (next meeting), a chatbot and a customer survey
(ideas, not now).

First run on it (2026-11-06, gemma4:12b, `think: false`, the flow after
the change request):

| | Flow (3 parts) | One chat message |
|---|---|---|
| Time | 2 min 22 s | 25 s |
| Found | **26 of 29** | 23 of 29 |
| Missed | the move date, write access for Emil, the stand's cost | the maintenance offer, the social media post, holidays for everyone, Ben reading the estimate, write access, the stand's cost |
| Not merged | the offer to Krume (twice), Ben's estimate for Anna (twice), Clara's mail (twice); Ben's estimate for Grün kept beside Emil's | – |
| Traps | 27 November ✔, the Christmas party Emil's ✔, post and blog article two ✔, the three open ones ✔ | 27 November ✔, the Christmas party Emil's ✔, the three open ones ✔ |

The parts find more (five of the six the summary leaves out); merging
across parts is the flow's weak step: what the review is for, four lines
to delete. The chat is quicker and tidier and misses more.

`gemma4:e2b` in one chat (thinking on, 30 s) found surprisingly much, about
25 of 29 with the 27th and the Christmas party right, and added as much
that is wrong: Clara's thoughts about time tracking, her summary and the
SSL certificate (done) as tasks, Emil's chatbot idea, David's question to
Mrs Krume given to Clara, Ben's screenshots to David, the privacy policy
both open and Clara's; and mails each person writes to everyone
("Hallo zusammen … Meine Aufgaben"). A list to clean up line by line.

The flow with `gemma4:e2b` (1 min 25 s) did no better here: its three
parts were found well enough, but the merging step (one agent call over
about 45 found tasks) failed: 42 lines, Clara's summary added as a
second set of tasks (the backup test with the 20th and the 27th, the
budget and the customers' mail given to David), the security updates for
Emil and Ben, no open task left. **Merging is the step a small model
cannot do**, extracting it can. A flow can give each step its own agent:
extraction on `gemma4:e2b`, the merging on `gemma4:12b` or bigger, is the
next thing to try.

Tried (1 min 46 s, agent `data_merger` on gemma4:12b for merging and
reading back, the rest on e2b): hardly better. The mistakes come from the
extraction, and no merging repairs a wrong person: in Clara's summary
("Ich kläre das Budget … schreibe die Mail …") e2b gave her tasks to
David, the last name before them; the summary's tasks stayed beside the
earlier ones (the backup test with the 20th and the 27th). With e2b
extracting, the parts are what has to change: smaller parts, and a rule
that "ich" is whoever is speaking. Until then: gemma4:12b for every step
(2 min 22 s, 26 of 29).

Smaller parts did not help e2b either (four runs, `max_words` 500, 750
twice, 1,000; 4 to 8 parts, 1 to 2.5 min): in every run the backup test
kept the 20th (the correction is in another part than the date), Ben's
first estimate for Grün stayed beside Emil's, and the privacy policy went
to Clara instead of the open list; the budget went to David in one of
the two runs with 750. What crosses parts (a correction, a hand-over,
"nobody") is beyond e2b; a long meeting wants gemma4:12b or bigger.

**A second pass** (2026-11-06, gemma4:12b): after merging, an agent per
part compares the part with the numbered list and reports changes (number
and old text) and new tasks; a script applies a change only when number
and old text match and a value really changes, a new task only when no
similar one is listed. 3 min 19 s, 27 of 29 (the move date found), but
worse: Clara's summary in the last part read as corrections (Ben's
estimate for Anna became Anna's, Ben's reading moved from Monday to
Tuesday), and four restated tasks came in as new ("Backup-Test" beside
"Test mit den Backups …": words do not tell a paraphrase). The script
caught the copies; a wrong change with the right number it cannot see.

**One chat message with thinking** (2026-11-06, `think: true`; the whole
transcript is about 6,000 tokens, a quarter of 32k):

| | Time | Found | Wrong | Mails |
|---|---|---|---|---|
| `gemma4:e2b` | 23 s | about 24 of 29 | 5 (the Christmas party, privacy and accessibility also Clara's, screenshots to David, holidays only Anna's) | each to the whole team, with everyone's tasks |
| `gemma4:12b` (`think: false`: 25 s, 23) | 1 min 5 s | 26 of 29 (not: write access, the stand's cost, holidays for everyone) | 0 | one per person |
| `gemma4:31b` | 2 min 41 s | **28 of 29** (not: the stand's cost) | 0 | one per person, holidays in each |

e2b missed the offer to Krume, said three times: what is missing a review
does not show. The stand's cost ("Die genaue Zahl schicke ich dir", a
side remark) only the e2b flow with small parts found.

**So:** while a transcript fits the context, one call with thinking beats
parts: the model sees the summary and the turns it corrects at once, which
no merging gives back, and the quality follows the model's size. A flow
earns its place with the review, the mails after it and nothing sent, not
with parts: one part (`max_words` above the transcript's length) and an
agent with `think: true`; parts only for what does not fit.

**The flow in one part** (2026-11-07; built by `qwen3.8:27b` from a
person's request, the transcript as one part; times without the person's
review; the mails two at a time with `OLLAMA_NUM_PARALLEL=2` and a loop
`concurrency: 2`, which works on Vulkan now):

| Extraction | The rest | Time | Found (of 29) | Wrong |
|---|---|---|---|---|
| `gemma4:12b`, no thinking | 12b, mails with thinking | about 3 min 40 s | 22 | 1 |
| `gemma4:12b`, thinking | 12b, all with thinking | about 6 min 30 s | 26 | 2, 1 duplicate |
| `gemma4:31b`, thinking | 31b reads the list back, mails `gemma4:e4b` | about 5 min 50 s | 27 | 1 |
| `gemma4:31b`, thinking | **`gemma4:e4b` for everything else** | **2 min 48 s** | 27 | 0, 1 near duplicate |
| `gemma4:26b`, thinking | `gemma4:e4b` for everything else | **about 2 min** | 25 | 0 |

Thinking and the big model belong to the one step that judges: reading
the edited list back into data with 31b and thinking took 2 min 13 s,
with e4b 8 s; six mails with e4b two at a time 7 s, with 12b thinking
2 min 20 s. So set up, the flow is as fast and as good as the best chat
(31b, 2 min 41 s, 28) and adds the review, mails only for what was
released, nothing sent and the same form each time. The misses vary from
run to run (`temperature` 1.0 with thinking); twice the offer to Krume
was missing, said as "Ich würde das Angebot … rausschicken" and clear
only in the summary, which the request said brings no new tasks.

`gemma4:26b` in one chat message (`think: false`, 32 s, 7,000 tokens of
context) did best of all: **27 of 29**, nothing wrong, no duplicate, no
task that is none, every trap right (the 27th, the estimate handed to
Emil, the Christmas party Emil's, post and blog article two, holidays for
everyone, three open ones), proper mails; only the maintenance offer and
the stand's cost missing. A model that holds the whole meeting needs no
parts: the minutes flow does the same with `max_words` above the
transcript's length (one part), and keeps what a chat lacks, the review
the mails follow. Tried (`max_words: 5000`, 2 min 21 s): **25 of 29**,
nothing wrong, no duplicate, every trap right; missing the maintenance
offer, the stand's cost, the move date and the social media post. As
clean as the chat, two fewer (one run each; we saw runs differ more).

**A series of three meetings**: the long meeting is the first; two
weekly *Jour fixe* meetings follow (`serie_2.txt`, about 1,000 words,
and `serie_3.txt`, about 900, in `bench_data/`). They go through last
week's list: tasks done, dates moved, a task dropped, open tasks someone
takes on, new ones. A flow that keeps a list over weeks gets last week's
list and the new transcript; the state it should reach:

After meeting 2 (open tasks):

- Anna: fix the kick-off with Krume (by Wednesday; new), hold the first
  meeting with Grün (Tuesday; was "fix the date"), the maintenance offer
  (by the end of November; not mentioned, still open), reference list
  (by the fair), flyer texts (after the offer);
- Ben: backup test (**4 December**, moved again), propose the move date,
  the update for Studio Licht (by Monday; five of six sites done), read
  Emil's privacy policy draft, a reminder for the till system's key
  (new);
- David: flyer draft, blog article (by mid-December);
- Clara: budget (**22 November**, moved), mail to the three customers
  (after the move date), the contract for Grün to the lawyer;
- Emil: old tickets (by the end of the month), the Christmas party
  (reserve the restaurant by Friday), the privacy policy draft (by the
  end of next week; **was open**);
- open: catering at the stand, accessibility.
- Done: the offer to Krume, the till access, the interface, the
  estimate, staging, five of six updates, write access, the estimate for
  Grün and its reading, the stand (booked, provisionally) and its cost,
  holidays. **Dropped**: the social media post (Mrs Krume declined). No
  task: a screen at the stand (an idea, waits for the budget).

After meeting 3 (open tasks):

- Anna: offer to Grün (by 5 December; new), flyer texts (**by 4
  December**), reference list (by the fair), Studio Licht's question about
  the hours (by phone);
- Ben: offers for the accessibility check (by the end of the month;
  **was open**), read the privacy policy (by Monday), build Krume's
  pre-order (by mid-December; new), the move (night of 9 to 10 December),
  the four tickets Emil passed on (next week);
- David: catering (by mid-December; **was open**), book the stand for
  good (today), blog article (**by the end of January**);
- Clara: mail to the customers (by Friday), the contract for Grün to the
  lawyer (this week);
- Emil: invitations to the Christmas party (by Friday);
- open: none.
- Done: budget, kick-off, first meeting with Grün, maintenance offer,
  backup test, update for Studio Licht, the key's reminder, flyer draft,
  old tickets, the privacy policy draft, the restaurant. **Dropped**: the
  screen at the stand. No task: a new post (not in the budget).

**Running qwen3.8's flow** (2026-11-06, the same transcript, every agent
step on one model, `think: false`): the list the review showed, against
the 13 tasks of the meeting (11 with a person, 2 nobody took on).

| Model | Time | Tasks found | Mistakes |
|---|---|---|---|
| **`gemma4:12b`** (bvassie's QAT with draft head) | 51 s | 12 of 13, both open ones as *offen* | one wrong person (Ben asks for the till access; Anna does); "propose the move date" missing |
| `gemma4:26b` | 1 min 33 s | 10 of 13 | **both open ones dropped**; the move date missing |
| `gemma4:e2b` | 20 s | 10 of 13 | both open ones dropped; the offer without its date (it took the later mention) |
| `gpt-oss:20b` | 8 min 29 s, once restarted | 13 of 13, but | the open ones given to Clara (who chaired), a duplicate not merged, the wrong person for the till access, the offer without its date, "a new post" as a task; it thinks whatever `think: false` says (4,000 tokens for one part) and ran into a loop once |

The open tasks are the hardest trap: only gemma4:12b kept them apart.

**After one change request** (two sentences in the task
`extract_meeting_tasks`, built by qwen3.8:27b in one round: a task nobody
takes on has no `who`; chairing or summing up does not make one
responsible): `gemma4:26b` now keeps **both** open tasks apart (before:
none), `gemma4:12b` still both, `gemma4:e2b` one (it gave the privacy
policy to Ben; with thinking on it did worse), `gemma4:e4b` one. Still
wrong in 12b and 26b: the till access goes to Ben, who needs it, not to
Anna, who said she would ask; and the review shows "bis bis Donnerstag"
(the task's date and the list's pattern both say "bis"). `gpt-oss:20b`
with `think: "low"` ran into a loop again and was stopped.

**The same in one chat message** (gemma4:12b, `think: false`, the request
and the transcript pasted, no tools): 29 s, 2,015 tokens of context, **12
of 13**, every person right, both open ones as *offen*, the duplicates
merged, no task that is none; only "propose the move date" missing, as in
the flow. For a transcript this short a chat does as well as the flow,
here better (the flow gave the till access to the wrong person). What the
flow adds is not in this test: a review whose corrections the mails
follow, the same form every time, a long transcript in parts, and the
next meeting with one click.

**With a small model the flow pays off already here.** `gemma4:e2b` in
the same chat (12 s): the agenda, "Clara summarises", the SSL certificate
(done) and "Anna asks Ben for an estimate" as tasks; the open tasks given
to people and listed as open too; Ben's backup test as open; Anna's
question about photos given to David; and mails written by each person
("hier sind meine Aufgaben"), Clara's being the meeting's summary. In the
flow the same model found 10 of 13 with every person right: one small
job per step (find the tasks, merge them, read the list back, write one
mail) is what a small model can do; the whole job at once is not. With
thinking on (and `temperature` 1.0, 17 s) the chat got better (no done
or past things as tasks, the move date found) and still not right: the
open tasks given to Clara, Clara's mail to the customers also on Ben's
list, "the new post" as an open task, and the same mails each person
writes to themselves.
`gemma4:e2b` writes 160–225 tokens/s here, short prompts in a fresh
context each step.

### ROCm against Vulkan (2026-11-06)

The same four models with Ollama on ROCm (Ollama 0.40.13): all right
both times, prefill about as fast, **writing slower**: `gemma4:26b`
50–53.5 tokens/s (Vulkan 53–60), `gemma4:12b` 31.7–32.4 (41–46),
`qwen3.8:27b` 14.8–16.2 (23–24), `gemma4:31b` 13.9–14.4 (18–20). Every
model fit (100 % on the GPU, one at a time), so ROCm's smaller view of the
memory (32 GB against Vulkan's 47 GB) is not the reason here; whether the
draft head or the backend's kernels are, a run with
`--option draft_num_predict=0` on both would tell. It counts when two big
models stay loaded (*Large*: builder and agents, about 33 GB together).
On this machine: Vulkan.

#### A meeting of another kind

So the flow is not fitted to one text: a transcript written by Gemini in
another form (`[Name] (12:18):` with times, roles, a moderator handing
out tasks, a person joining late, passages left out):
`src/visual_agent_forge/backend/services/bench_data/strategie_meeting.txt`,
about 1,100 words. 7 tasks:

- Michael: the SSL certificates and the firewall today (at 10); the
  production migration **next Tuesday** (moved up for his conference);
  product photos in the hall on Wednesday, in the shared folder by 2 pm
  (hesitant, then yes);
- Sarah: the discount matrix by **Monday morning** (first "tomorrow
  afternoon", corrected for a workshop); reading the landing page texts on
  **Wednesday morning** (not "this afternoon");
- David: check and adapt the data processing agreements, the draft in the
  portal by Friday noon (**Michael declines**, David takes it);
- Lisa: the landing page's final release by the end of the week.

Two small follow-ups count only for a strict reading: Michael sends
Thomas a note after the fix ("Mach ich."), Lisa fetches the raw photos.
Unlike the long meeting, the moderator's summary names all seven with the
corrections in: this text tests corrections and hand-overs, the long one
also tasks no summary names.

The meeting flow of the builder (one part, `gemma4:12b` extracting with
thinking, `gemma4:e4b` for the rest; 2026-11-07, 1 min 21 s): **7 of 7**,
both small follow-ups missing, nothing wrong.

A shorter one in the same form, also by Gemini (`crm_meeting.txt`, about
700 words, four people). 10 tasks:

- Michael: a short technical plan for the CRM webhook and whether the
  HubSpot API limits suffice, by next Wednesday; agree on the mandatory
  fields with Sarah this afternoon; mail the three freelancers today with
  a deadline on the 15th; the steps in the internal wiki by Friday;
- Sarah: the mandatory fields as a table; **plan B for the vector
  graphics**: her working student Anna (not in the meeting) does them if
  the agency has not delivered by tomorrow morning, Sarah passes them on;
- Lisa: call the agency right after the meeting; forward the raw files to
  Sarah at once; the shift plan to everyone tonight;
- everyone: answers and changes to the shift plan into the calendar by
  Friday.

"Wer bis dahin nicht umgestellt ist, wird temporär gesperrt" is a
consequence, not a task. The summary leaves out four (the call, the raw
files, the freelancers' mail, the calendar for everyone) and names plan B.

The same flow (`gemma4:26b` extracting, 1 min 16 s): **9 of 10**, nothing
wrong; plan B was missing, a task that depends on a condition and goes to
someone who was not there, though the summary names it.

#### The builder's meeting flow on all three (2026-11-07)

Built by `qwen3.8:27b` from the person's request with deadlines (one
part, a script for the review list and reading it back, a mail per
person, two at a time); the extraction on **`gemma4:12b` with thinking**:

| Transcript | Extraction | Found | Wrong | Deadlines |
|---|---|---|---|---|
| `strategie_meeting.txt` | 1 min 04 s | **7 of 7** | 0 | all as dates and right, from the date in the text |
| `crm_meeting.txt` | 2 min 04 s | 7 of 10 (plan B found; the agreement this afternoon, the call to the agency, the raw files missing) | 0 | wording only (no meeting date) |
| `besprechung_lang.txt` | 2 min 49 s | **26 of 29** (Ben's interface, write access, the question to Mrs Krume, the stand's cost missing) | 0 | wording only (no meeting date) |

A good result for 12b: nothing wrong on any of the three, as many as a
12b chat with thinking, and a flow around it that a chat does not give.

### Two calls at once: `OLLAMA_NUM_PARALLEL=2` (2026-11-07)

On Vulkan it works now (earlier tries did not): Ollama loads the chat
models with two slots (`n_slots = 2` in its log), and a flow loop with
`concurrency: 2` runs two agent calls at once. Six short mails with
`gemma4:12b`: 22.6 s of calls in 12.4 s, a factor of 1.8; with
`gemma4:e4b` under 7 s. It pays where a flow makes many short,
independent calls of one model (a sentence, a mail, a source, a
recipient each); a single long step gains nothing. Each slot gets its
own context (`n_ctx_slot = 32768`), but for gemma4 that costs little
memory (below); `ollama ps` shows whether a model still runs 100 % on the
GPU.

**Long prompts gain little** (2026-11-10, *Collect sources*, the same 76
scraped pages rated three times with `gemma4:12b`, `num_ctx` 32768, and
once with `gemma4:e4b`):

| Rating loop | Time | Per call | Ratings |
|---|---|---|---|
| `gemma4:12b`, one at a time | 7 min 48 s | writes 33 tok/s, reads 700–1,560 tok/s | 34 useful |
| `gemma4:12b`, `OLLAMA_NUM_PARALLEL=2` | 6 min 45 s | writes 10–14, reads 200–550 | the same 76 |
| `gemma4:12b`, `OLLAMA_NUM_PARALLEL=3` | 7 min 00 s | writes 6–12, reads 230–570 | the same 76 |
| `gemma4:e4b`, one at a time | 3 min 17 s | writes 105 tok/s | 41 useful: 69 of 76 as 12b |

A page is about 2,000 tokens to read and 70 to write. Reading is the
GPU's work, and two or three slots share it: while one slot reads, the
other writes at a third of its speed. Short prompts (the mails above)
gain a factor of 1.8, pages of 2,000 tokens 1.15 with two slots and
nothing more with three. `gemma4:12b` gave exactly the same ratings in all
three runs. `gemma4:e4b` was 2.4 times as fast, but all seven pages it
judged differently it took as useful where 12b did not (the legal
"Berufung" of a business lexicon, three pages on work-life balance), and
12 of its 76 reasons were in English although the topic was German. For a
rating that someone reviews anyway e4b will do; 12b needs nothing taken
out.

**Memory per slot** (VRAM while the flow ran, `num_ctx` 32768, measured by
the user): `gemma4:12b` 10,611 MB with two slots, 11,395 MB with three
(GTT 1,616 and 1,625 MB); `gemma4:26b` 19,709 and 20,301 MB. A slot more
costs 0.6–0.8 GB, not another full 32k cache: most of gemma4's layers use
a sliding window, whose cache does not grow with `num_ctx`. Other model
families may need much more per slot; measure with `ollama ps`.

**Embeddings models get one slot anyway**: Ollama loaded the embeddings
model with `n_seq_max = 1`, `n_slots = 1` while `OLLAMA_NUM_PARALLEL=2`
was set, and its log shows the texts of one request one after another
(32 chunks in about 1.25 s). Sending two batches at once from VAF would
only queue them. What runs side by side is indexing next to a chat or a
flow: another model, its own slot (`OLLAMA_MAX_LOADED_MODELS=3`).

### Reranking the knowledge search (2026-11-16)

`vaf knowledge eval --reranker` on the *Raumfahrt* set (`tests/data/`: 7
articles, 68 questions, German, English and across both),
`qwen3-embedding:4b`, chunks of 260 tokens, 10 candidates a question,
`VAF_RERANKER_MODEL` set to each model in turn (measured by the user):

| Reranker | Place 1 | Top 5 | MRR | Seconds a question |
|---|---|---|---|---|
| none (the hybrid search) | 38 | 58 | 0.69 | – |
| `B-A-M-N/Qwen3-Reranker-4B` | **49** | **65** | **0.83** | 2.4 |
| `gemma4:e2b` (four runs) | 46–47 | 64 | 0.78–0.79 | 1.5 cold, 0.5 warm |
| `B-A-M-N/qwen3-reranker-0.6b-fp16` | 45 | 65 | 0.79 | 0.6 |
| `phi4-mini:3.8b` | 44 | 65 | 0.78 | 2.1 |
| `lfm3:1.7b` | 41 | 61 | 0.73 | 1.0 |
| `llama3.2:3b` | 38 | 63 | 0.71 | 1.4 |
| `saihantaki/bge-reranker-v2-gemma:q4_k_m` | 37 | 56 | 0.67 | 1.0 |
| `gemma4:31b-cloud` | (38 of 67) | (57) | (0.69) | 1.5 |

- **`gemma4:e2b` is the one to take on most computers**: as good as the
  small Qwen3-Reranker, as fast once loaded, and a model many have pulled
  anyway (the default model's small sibling); no reranker from a community
  account on ollama.com. A chat model answers the yes-or-no question
  through its own template (thinking off), and its "yes" separates the
  candidates well enough.
- **Qwen3-Reranker 4B** put the most on place 1, at four times the time;
  with an agent searching several times per answer that is seconds each
  time.
- **`llama3.2:3b`** moved hardly anything to place 1; `phi4-mini:3.8b`
  helped, but slower than e2b.
- **The bge-reranker result says nothing about the model**: its name holds
  "reranker", so VAF sent it Qwen3-Reranker's prompt format, which it was
  not trained on; it made the order worse than the search alone.
- **A cloud model does not rerank**: `gemma4:31b-cloud` left almost every
  question at the search's place. Ollama's cloud returns no token
  log-probabilities, so no candidate gets a score and the order stays as
  it was, without a message (one question failed with a 503 on top);
  since 2026-11-16 the reranking fails with that reason instead.
  Take a local model for `VAF_RERANKER_MODEL`.
- **`lfm3:1.7b`** helped a little (41 on place 1), less than e2b at twice
  its time.
**With a System One model** (`vaf knowledge eval --rerank-decision`, the
same set and index, `VAF_DECISION_MODEL` set to each model in turn; the
model answers "does this passage answer the question?" for all ten
candidates in one call):

| Decision model | Place 1 | Top 5 | MRR | Seconds a question |
|---|---|---|---|---|
| `d3:4b` | **54** | **66** | **0.88** | 2.2 |
| `tev1:4b` | **54** | 65 | 0.86 | 2.0 |
| `nimble` | 53 | 65 | 0.86 | 4.7 |
| `d3:2b` | 51 | 65 | 0.85 | 0.9 |
| `tev1:0.8b` | 42 | 63 | 0.75 | 0.5 |

- **Every decision model but the smallest beat every dedicated
  reranker** above (Qwen3-Reranker 4B: 49). The earlier finding with
  `nimble` (2026-10-03: slower than *Rerank: model*, the same top hit) is
  out of date: on this set it is one of the best, only slow.
- **`d3:4b`** put the most on place 1 at less than half of nimble's time;
  **`d3:2b`** beats Qwen3-Reranker 4B at a third of its time. For a
  computer that keeps a decision model for flows anyway, `decision` is the
  reranking to take.
- **In decision steps it turns round** (*Arbeitszeugnis – Testsatz
  messen*, 201 graded sentences, `score` on six grades, measured by the
  user the same evening):

  | Decision model | Exact | Within one grade | Confidence 0.9 or more | Run |
  |---|---|---|---|---|
  | `nimble-v3:9b` | **63 %** | 92 % | **79 sentences, 94 % right** | 121 s |
  | `nimble` | **63 %** | 92 % | **70 sentences, 86 % right** | 117 s |
  | `d3:9b` | 57 % | 96 % | none (5 above 0.7) | 90 s |
  | `clef-flash:9b` | 53 % | 92 % | none; 0.7–0.9: 48 sentences, 92 % right | 114 s |
  | `d3:4b` | 55 % | **97 %** | none (4 above 0.7) | 64 s |
  | `d3:2b` | 48 % | 92 % | 1 | 36 s |
  | `tev1:4b` | 45 % | 81 % | 34 sentences, 94 % right | 72 s |

  The d3 models rarely miss by more than a grade, but they are almost
  never sure: three quarters of their answers have a confidence below
  0.5, so a threshold ("go on alone when sure") sends nearly everything
  to the agent. `nimble` is right less often within one grade, but its
  confidence means something: at 0.9 or more it hit 86 %, below 0.7 under
  half. `nimble-v3:9b` hits as often and separates more sharply: 94 % at
  0.9 or more (none more than a grade off), 20 % below 0.5, so a threshold
  of 0.9 lets 79 of 201 sentences go on alone. `clef-flash:9b` is never
  that sure, but right in 92 % at 0.7 to 0.9 (a threshold of 0.7 works);
  it grades too well more often (69). `tev1:4b` grades too well (102 of
  201 too good). **For decision steps `nimble` stays the default**;
  `nimble-v3:9b`, the further development of `nimble` (trained to be
  sharper), suits a higher threshold, but is licensed CC BY-NC 4.0:
  non-commercial use only, unlike `nimble`. None of the smaller or faster ones (d3, tev1) has a
  confidence a threshold can rely on: they are rerankers.

- Two questions stayed out of the 10 candidates for all of them (the
  water vapour of Enceladus' plumes, the ISS's solar arrays): what the
  search does not bring, no reranker finds.
- The earlier runs (2026-10-03, search alone 36/68) found 44/68 for the
  0.6B and 48/68 for the 4B: the same order, on a slightly older index.

### The NPU: FastFlowLM through Lemonade (2026-11-21)

The Ryzen AI Max has an NPU (XDNA 2) beside the iGPU. On Linux it runs
language models through FastFlowLM, here served by AMD's Lemonade
(`lemonade backends install flm:npu`; kernel 7.0 with the `amdxdna`
driver). Lemonade also speaks Ollama's API, so `vaf bench` measured it
with `OLLAMA_HOST=http://localhost:13305`. That it ran on the NPU:
`amdgpu_top` showed the iGPU idle (0 %, 147 MiB VRAM, 26 W for the chip),
the CPU stayed idle (`flm-real` at 6.6 %).

| `gemma4-it-12b-FLM` (NPU) against `gemma4:12b` (iGPU) | NPU | iGPU |
|---|---|---|
| `vaf bench`, `vaf_default`, cold / warm | 120.3 / 120.6 s, right | 43–49 / 48–58 s, right |
| Reading 1,400–1,500 / 6,315 / 15,415 tokens | 307–334 / 317 / 289 tok/s, plus about 1.7 s per call | about 1,000–1,500 tok/s |
| Writing (FastFlowLM's own figures, `decoding_speed_tps`, `eval_duration`) | 5.4–6.4 tok/s | 41–46 tok/s |

- **Its own figures:** FastFlowLM's OpenAI endpoint (`/v1/chat/completions`)
  reports prefill and decoding: 5.8 tok/s writing, 1.7 s before the first
  token even for 62 tokens. Lemonade's `/api/v1/stats` once said 1,034
  tok/s reading (3,698 tokens) and 56 tok/s writing, which no other
  measure matched; take FastFlowLM's.
- **The cache:** Lemonade's statistics show `cache_tokens: 0`, but
  FastFlowLM keeps a prefix cache of its own on its OpenAI endpoint
  (`flm_prefix_cache`: up to 8 snapshots in 4 GB). It serves a prompt that
  extends a saved one, as a tool round does (a question, its tool call and
  result: 62 of 102 tokens from the cache), not the same prompt again
  ("the prompt is not longer than a saved one"). The 1.7 s before the
  first token stayed: a fixed cost of each call on the NPU, whatever its
  length. An agent with tools
  (6,500+ tokens of system prompt and tools) still took two and a half
  times the iGPU's time.
- **Tools only through Lemonade:** FastFlowLM's own Ollama endpoint
  (`/api/chat`) leaves the tools out of the prompt (16 prompt tokens for a
  question with a tool; `ollama show`: no "tools"); its OpenAI endpoint
  returns proper `tool_calls`. Lemonade takes VAF's Ollama requests and
  passes them on there.
- **No streaming with tools:** Lemonade calls FastFlowLM without
  streaming when tools are offered ("Streaming requested with tools;
  using non-streaming backend call"), so the answer comes at once and
  without timings (the bench shows "no timings"). Its backend call ends
  after 10 minutes: one run stopped there ("CURL error: Timeout was
  reached"), the next went through in 120 s.
- **Memory:** the NPU's models sit in the system memory (here 31 GB, the
  other 32 GB given to the iGPU), not in the iGPU's share: a 12B on the
  NPU and `qwen3.8:27b` on the iGPU fit side by side.
- **For VAF:** interactive work belongs on the iGPU: the NPU writes a
  seventh as fast and reads a third to a fifth. What it offers is a second
  engine beside the iGPU at little power: a flow at night, a trigger's
  short steps, while the iGPU serves the chat. That needs a model host per
  agent or step (on the roadmap with `VAF_EMBEDDINGS_HOST`).
- **Embeddings are only reading,** where the NPU's slow writing does not
  count. FastFlowLM's only embedding model, `embed-gemma-300m-FLM`, answers
  Lemonade's Ollama `/api/embed` as VAF asks it (768 numbers each,
  `prompt_eval_count` 0): 32 different passages of about 300 tokens (a
  batch as VAF indexes them) in 7.8 s, twice the same, against 9.5 s for
  `qwen3-embedding:4b` on the iGPU (warm), with the iGPU free; one
  question in 0.3 s. But its vectors do not find: `vaf knowledge eval` on
  the space set (68 questions) put the right chunk on place 1 with the
  meaning side 0 times (42 not among the first 200; `qwen3-embedding:4b`:
  38 with the whole search). Every text lies close to every other (cosine
  0.73–0.82 between a Moon landing, an apple cake and the Webb telescope;
  with EmbeddingGemma's prompts 0.84–0.89), and the question about the
  Moon lies closest to the telescope. Batches and single texts give the
  same vectors, so the batch is not the fault. Ollama's `embeddinggemma`
  (the same model, on the iGPU) with the same texts and prompts: 0.22–0.29
  between the passages, the question 0.44 to the Moon landing, 0.02 to the
  cake, 0.09 to the telescope. FastFlowLM is at fault (v1.0.11 in
  Lemonade, 2026-11-21): a known regression since v0.9.45
  (ROCm/FastFlowLM issues #661, #732), the same weights giving vectors
  uncorrelated with those of v0.9.42; the NPU kernel files (xclbins) of
  `embed-gemma` from v0.9.42 put into a newer install give right
  embeddings again. Measure again after an update of the FastFlowLM
  backend.

### inkling-2-mini, new in Ollama (2026-11-26)

`inkling-2-mini` (Ollama: architecture `inkling2_loop`, 26.1B, IQ4_NL;
tools, vision, thinking with the levels `false`, `true`, `none`,
`minimal`, `low`, `medium`, `high`, `xhigh`, `max`, default `high`;
context up to 1M) runs on Linux since Ollama 0.40.18. A MoE with 5.4B
of its parameters active per token, and **looping**: 12 of its 24 layers
run three times per token ("more computation on each token instead of
writing more tokens", its Ollama page). Trained in NVFP4; on this AMD
computer Ollama runs it as IQ4_NL. Its model file brings no sampling
values (`ollama show` lists no parameters), so a VAF agent without its
own gets Ollama's defaults; Unsloth recommends `temperature 1.0`,
`top_p 1.0`, `top_k 0`.

Measured on the computer above (Ryzen AI Max 385, 64 GB, Vulkan) the day
support came, as `vaf_default`, against the two models of its size we use:

```
vaf bench inkling-2-mini gemma4:26b qwen3.8:27b --agent vaf_slim,vaf_default,vaf_max
vaf bench inkling-2-mini --agent vaf_default --option think=low      # and think=false
vaf bench inkling-2-mini --agent vaf_default --option think=minimal \
  --option temperature=1.0 --option top_p=1.0 --option top_k=0
vaf bench qwen3.8:27b --agent vaf_default --option think=false
```

| vaf_default, prompt 1 · prompt 2 | Total | Generated tokens | Model calls | Failed tool calls |
|---|---|---|---|---|
| inkling-2-mini, `think` high (its default) | 141 s · 69 s | 2,771 · 971 | 4 · 3 | 6 · 0 |
| inkling-2-mini, `think=low` (two runs) | 105 s · 69 s; 79 s · 40 s | 1,584 · 1,000; 1,121 · 293 | 3–4 · 2–3 | 2 · 0; 1 · 0 |
| inkling-2-mini, `think=minimal`, Unsloth's sampling | 83 s · 53 s | 1,051 · 475 | 4 · 3 | 2 · 0 |
| inkling-2-mini, `think=false` | **57 s · 35 s** | 544 · 496 | 2 · 2 | 0 · 0 |
| qwen3.8:27b, `think=false` | 89 s · 50 s | 877 · 713 | 3 · 2 | 0 · 0 |
| qwen3.8:27b, its default thinking | 70 s · 63 s | 566 · 556 | 2 · 2 | 0 · 0 |
| gemma4:26b, its default | 24 s · 23 s | 725 · 768 | 2 · 2 | 0 · 0 |

- **Right every time:** all cities looked up, Munich named, in all
  prompts and settings. Its answers are the most detailed (wind, rain in
  mm, a table, a summary).
- **Thinking costs a detour:** with any level of thinking it checked the
  numbers with `calculator` (and `get_current_datetime`), an extra round
  or two; without thinking it called only the weather, in two calls like
  the others, and wrote less than qwen3.8:27b. `minimal` came between
  `low` and `false`.
- **Without thinking, faster than qwen3.8:27b without thinking** (57 s
  against 89 s, 35 s against 50 s): fewer tokens and rounds, not a faster
  pace. Single runs; two runs of the same setting differed by up to 25 s.
- **The pace is set by the looping:** reading 340–430 tokens a second
  (qwen3.8:27b 300–320), writing 25–28 (qwen 20–27, gemma4:26b 63–78).
  5.4B active weights with half the layers run three times are read about
  twice per token, some 11B: from gemma4:26b's 3.8B at about 70 tokens a
  second that gives about 24, as measured. It is the design (more
  computation per token), so a newer Ollama is unlikely to change it much.
- **Memory:** `ollama ps` (what the bench reports) said 24.9 GB, 6.5 GB
  more than qwen3.8:27b at the same context and more than its weights
  suggest (17–18 GB at 4 bit by Unsloth's table). That is Ollama's own
  figure, not what the graphics card holds: see the builder runs below,
  where `amdgpu_top` showed the opposite.
- **The failed calls** were `calculator` calls: the one the log shows
  (`vaf -v bench`) had several calculations in one expression
  (`a - b, c - d`), and the calculator answered "use '.' for decimals",
  which sent the model looking for a mistake it had not made. Its next try
  was a list (`[a - b, c - d]`), answered with "does not produce a number".
  Both now say what to do: one expression per call, or combine them
  (`max(a, b)`).
- Weekdays: once "Tue 27 Nov" for a Friday (`think` high, both prompts);
  qwen3.8:27b wrote "Thu" twice. The bench does not check this.

So, for now: as an agent, right and with `think=false` faster than
qwen3.8:27b, but more than twice as slow as gemma4:26b and with more
memory than both: no reason to change the agents' model on this computer.
As a flow builder it is the first local alternative to qwen3.8:27b (below);
measure again after an Ollama update that lowers its memory.

**After the model's update (2026-11-29, Ollama 0.40.19)**, `think=medium`
with Unsloth's sampling, as `vaf_default`: 105.5 s · 39.1 s, both cities,
Munich, with the `calculator` detour of a thinking level. It wrote 38 tokens
a second (25–28 before) and read at the same pace (410 a second cold).
`ollama ps` said 8.3 GB, less than its weights: not what the card holds.
The update is Ollama's inkling2 change for short histories and draft
proposals (PR 19881): its attention kernels for short histories are
Metal's only, its 1.2–1.26× were measured there; what reaches Vulkan is
the cheaper draft proposals of its speculative decoding (outputs
unchanged).

In the builder's drafts the gain mostly did not show: 27.6–29.3 tokens a
second over 10,500–12,500 tokens (26.5–27.1 before), the short correction
36. That fits speculative decoding: short, predictable output (tool calls,
a short answer) takes many of the drafter's tokens at once, long thinking
and code few. *sources* right after one round (the first answer had no flow block),
*reminders* right, *minutes* the shape right with duplicates merged by
text; 7.2–9.6 minutes a build, 25 for all three (21–29 before). qwen3.8:27b
reviewed with `think: low`, about two minutes each: one concern per flow,
each a loop without `on_error: collect`, right every time. No doubled
backslash this run.

#### As a flow builder (2026-11-26)

`vaf bench-build` with the three requests, inkling-2-mini with Unsloth's
sampling (`--option temperature=1.0 --option top_p=1.0 --option top_k=0`)
at three thinking levels, and qwen3.8:27b again as the reference with the
current VAF (builder skills and `include_thinking_history: auto` changed
since 2026-11-02). One build each; every flow read by hand.

| Builder | sources | reminders | minutes | All three |
|---|---|---|---|---|
| inkling-2-mini, `think` high | 35.6 min · `1 → 1 → 0` · right | 12.9 · `0` · right | 73.3 · `1 → 1 → 0` · the shape right, duplicates merged only by text | 122 min |
| inkling-2-mini, `think=medium` | **5.9** · `0` · right | **7.3** · `0` · right | **12.7** · `1 → 0` · the shape right, duplicates merged only by text | **26 min** |
| the same again, Ollama 0.40.19-rc0 (2026-11-27) | **7.4** · `0` · right | **4.5** · `0` · right | **9.1** · `0` · **right** | **21 min** |
| and a third time, with the fixed web and the trial fix | 7.7 · `0` · right | 4.4 · `0` · right | 14.7 · `1 → 0` · the shape right, duplicates merged only by text | 27 min |
| inkling-2-mini, `think=low` | 4.0 · `0` · **broken** | 4.9 · `1 → 0` · right | 3.7 · `0` · weak | 13 min |
| qwen3.8:27b | 16.7 · `1 → 1 → 1` · **not finished** | 8.4 · `0` · right | 13.0 · `0` · right | 38 min |
| qwen3.8:27b again, fixed web and trial fix (2026-11-27) | 7.1 · `0` · right | 4.8 · `0` · right | 38.8 · `0` · right | 51 min |
| qwen3.8:27b as `vaf_flow_writer` (2026-11-27) | 6.5 · `0` · **broken** | 9.7 · `0` · right | 33.9 · `0` · the shape right, duplicates merged only by text | 50 min |
| inkling-2-mini, `medium`, as `vaf_flow_writer` | 6.2 · `0` · right | 4.3 · `0` · works, a review per customer | 21.8 · `1 → 1 → 1` · not finished (a trial error, fixed since) | 32 min |
| `inkling-2-small:cloud` (594B MoE, 17B active), all trial fixes | **0.6** · `0` · right | **0.7** · `0` · right | **1.5** · `0` · **right** | **3 min** |
| qwen3.8:27b, all trial fixes (2026-11-27, 12:14) | 15.6 · `0` · right | 11.0 · `0` · right (also saves the drafts to a file) | 11.2 · `0` · **right** | 38 min |
| inkling-2-mini, `medium`, all trial fixes (12:54) | 6.6 · `0` · right | 5.5 · `0` · right | 14.2 · `5 → 0` · **right** | 26 min |
| inkling-2-mini, `medium`, all trial fixes (14:31) | 9.6 · `0` · right | 10.4 · `0` · works, a second review per customer | 9.3 · `0` · weak: a part per turn, duplicates by text | 29 min |
| qwen3.8:27b, all trial fixes (15:17) | 8.3 · `3 → 0` · **broken** | 12.6 · `0` · right | 35.0 · `1 → 0` · right | 56 min |

Tokens written per draft: inkling high 18,000–48,600 (minutes filled the
64K context), medium 7,600–10,400, low 3,200–4,800; qwen 10,500–16,200.

- **sources**: inkling high and medium pair the pages with their hits by
  position (the loop's `on_error: collect` keeps the place of a failed
  page) and add what the review kept; medium's table shows only the useful
  sources, not all rated ones. With `low` the rating loop's answers carry
  no URL, so the review's `keep` is always empty (the field a script reads
  that is not there; the check cannot see into a script). qwen3.8:27b ran
  into the same loss of the URL in its second correction, which the check
  caught in the review's message, and ended with that error; before it a
  trial error (below) and an empty answer.
- **reminders**: right at every level and for qwen: one script filters
  and groups per customer, the review shows the list with a working
  cancel, one draft per customer, nothing sent.
- **minutes**: qwen3.8:27b's extraction task asks for every task exactly
  once, and an agent merges the parts' lists when there are several: the
  reference again. inkling's flows have the right shape (parts, a review
  with an editable list read back, open tasks apart without a mail, a
  draft per person, an overview as `output`), but merge duplicates only
  where the words are the same and do not ask the extraction for each task
  once. With `low` the transcript is cut by `split_text` by paragraph: a
  part per turn, where "Ben: Mache ich" alone says nothing (gemma4:26b's
  mistake of 2026-11-06).
- **Correction rounds**: in the `high` run (before the task text fix of
  the same day) a correction answered with the missing agent alone, no
  flow: "the flow stays as it is" was meant for a changed flow. The
  correction tasks now say so only when a flow is changed.

Two things of the trial run showed: in the `medium` and `low` runs (20:17
and 20:43) all five pages of the trial failed to load, so the rating loop
got nothing and `low`'s missing URL stayed unseen (the high run at 17:36
and qwen's at 19:38 loaded them; the record does not keep why). And the
trial runs a loop on its first items only: qwen's script that compared
five page texts with all 24 URLs failed there although a real run would
not have.

The second `medium` run (2026-11-27, Ollama 0.40.19-rc0, still live web
and the trial before its fix) built all three right without a single
error: *sources* with a table of every rated source, *minutes* with an
agent that merges the parts' tasks ("the same person and the same or a
very similar task only once"), the edited list read back by a script, the
open tasks apart, a mail per person and an overview. Builds of the same
model and level differ: one run is a sample.

The third run, on the bench's fixed web (a paywall and a short page among
the hits), met real data in the trial's rating loop and built *sources*
and *reminders* right again; *minutes* merged duplicates by text again.

qwen3.8:27b on the same terms built all three right without a correction.
Its *sources* checks strictly that ratings and sources match in number;
in the trial, which rated two of three sources, that raised, and the
trial fix made it a hint instead of a round (the day before the same kind
of check cost it the build). Its *minutes* took 38.8 minutes in a single
draft: it called `check_flow_draft` three times and `flow_building_blocks`
once itself, although the draft task says not to (the next step checks),
and ended at 97 % of its 64K context with 128,000 tokens read. Its agent
`vaf_builder` told it to do both in its own prompt; *Build a flow* now
writes with `vaf_flow_writer`, which has neither tool.

With `vaf_flow_writer` (no more self-checks: one model call per draft)
qwen3.8:27b's *minutes* still took 33.9 minutes: 46,700 tokens of
thinking in a single call, 93 % of its context. Its *sources* read the
pages as records with a field `text`, while `scrape_website` gives the
text itself: the filter kept nothing, nothing was rated, the review's
list stays empty. The fixed web showed it ("loop 'rate' had nothing to
go over"), but as a hint, so no round corrected it. inkling-2-mini's
*reminders* asks per customer (*send* / *skip*, nothing is sent) instead
of one review of the whole list; its *minutes* failed on an error of the
trial itself: a review prefilled from the step before
(`default: "{{ steps.format }}"`) answered the trial with that text, and
the script reading the answer back could not parse it. The trial renders
the defaults as the real step does since. The same had hidden a gap in
qwen's *minutes*: its tolerant script read nothing from that text, and
the mail loop was never tried.

`inkling-2-small:cloud`, the large model of the same family, as the upper
bound with every trial fix: all three right at the first draft in under
three minutes, for about 7 cents (87,000 tokens in, 45,000 out). Its
*minutes* is the one the challenge describes: the extraction leaves out
discussion and what is done, an agent merges the parts' tasks "even when
they are worded differently; one entry per task", the edited list is read
back by a script, open tasks apart, a mail per person, an overview. So
the request, the builder's skills and the check carry a model that can
do it; what the local models miss is theirs.

The first runs of both local models with every fix in place (the fixed
web, the trial's cut loops and rendered reviews, `vaf_flow_writer`) built
all three right: both *minutes* merge the parts' tasks with an agent
(inkling-2-mini's task says "the same person and the same task, also in
other words"), read the edited list back by a script, keep the open
tasks apart and draft a mail per person. inkling-2-mini's first draft
left out `script:` in five script steps, which the check found and one
round fixed. In both *sources* the trial's add loop got nothing: its
sample ratings say `useful: false`, so the prefilled list was empty, the
flow's part was right.

The second runs on the same terms: qwen3.8:27b's *sources* names each
deduplicated hit `url` in the reading loop and passes the whole record as
the URL (`url: "{{ url }}"` for `{url, title, snippet}`), so every page
fails; the trial showed it (all three pages kept as error entries, then
a rating loop with nothing to go over), as hints. inkling-2-mini's
*minutes* splits the transcript with `split_text` by paragraph (a part
per turn) and merges duplicates by text; its *reminders* asks again per
customer after the review of the list.

With every fix, two runs each: qwen3.8:27b five of six builds right
(38 and 56 minutes), inkling-2-mini four of six right and one more
working (26 and 29 minutes). Each model has a build the trial's hints
pointed at and no round corrected.

So: **`think=medium` is the level for building** (more thinking did not
make the flows better, only five times as slow; less broke one): *sources*
and *reminders* right in all three runs, *minutes* in one of three (the
other two have the right shape but would list a task said in other words
twice); 4.4 to 14.7 minutes a build (21 to 27 minutes for all three),
about twice as fast as qwen3.8:27b (38 to 51 minutes). Neither is
reliable at merging what a meeting says twice in other words (qwen3.8:27b
merged by meaning in two of three builds, inkling-2-mini in one of four),
and qwen3.8:27b broke *sources* in one of three builds as well: with a
trial that now meets real pages and rendered reviews, both models'
weak spots show, and the next runs count more than the earlier ones. With 0.40.19-rc0 it took 21.5 GB of graphics memory and
0.8 GB GTT while building (`amdgpu_top`), about 4 GB less than with
0.40.18; the speed did not change (27–28 tokens a second). As builders,
with the builder's 64K context and `OLLAMA_NUM_PARALLEL=2`, inkling-2-mini
then took less memory than qwen3.8:27b: 21.5 GB graphics memory and
0.3–0.8 GB GTT against 22.2 GB and 1.3 GB. A long context costs a dense
model far more (qwen's context cache), while inkling's grows little.
`ollama ps` said the reverse at the same time (qwen3.8:27b 17 GB, inkling
24 GB): its figure is what Ollama plans for, and for these two models it
is off by several GB in opposite directions. What a model really takes
on this computer, `amdgpu_top` (or the system's GPU monitor) tells; the
bench's "loaded" figure comes from `ollama ps`.

#### qwen3.8:27b as the design reviewer (2026-11-27)

inkling-2-mini (`think=medium`) built, qwen3.8:27b answered the design
review's nine questions, first without thinking (the agent's `think:
false` then), then with `low`. All three builds passed the check; every flow read by hand and
its scripts run on sample data.

| Request | Minutes | Errors per check | Concerns | The flow |
|---|---|---|---|---|
| sources | 7.0 | `0` | 5 | the review's table is one line with a literal `\n` |
| reminders | 15.0 | `1 → 0` | 0 | right |
| minutes | 11.4 | `0` | 3 | an agent merges the parts' tasks; the edited list is read back wrong |

- **sources**: the flow is right but for one thing: `build_review` joins
  the table's lines with `"\\n"`, a backslash and an n, so the review
  shows the table as one line. None of qwen's five concerns names it.
  Three are wrong (`item_var: query` against the input `queries`, a list
  input "one query per line", `show:` as "model-like" output), two are
  matters of taste (a larger model for the rating, 8,000 characters for
  the rating agent).
- **minutes**: the shape is the one the challenge describes (parts of
  1,800 words, an agent merges the parts' tasks "dieselbe Aufgabe nur
  einmal", a review with the list, a mail per person). Two of qwen's
  concerns name the merging agent, but advise a script "for determinism",
  which can only merge by text: the weak spot of earlier builds. The
  third asks for `on_error: collect` in both loops. The real fault is
  unnamed: `parse_tasks` strips the line numbers with
  `r'^\\s*\\d+…'`, a raw string with doubled backslashes that matches
  nothing, so the person of `1. Anna | …` is "1. Anna", the mail begins
  "Hallo 1. Anna," and "(offen)" never goes to the open tasks; the
  overview is one line with literal `\n` as well.
- **reminders**: nine times "ok", and the flow is right.

So the design review asks about the design and answers about it: 8
concerns, 2 of them on a real weak spot, with advice that leads to another
one, and 3 wrong. The two faults of this run are in the scripts' code
(the same doubled backslash, as in a JSON string), which neither the
review nor the trial sees: the trial runs the scripts, but "1. Anna" and
a line with `\n` in it are data it cannot tell from right ones. One run;
a review concern does not start a correction round, and on these answers
it should not.

The same again with `--reviewer-option think=low` (17:23): a review took
1:42 to 2:23 minutes instead of about 45 seconds.

| Request | Minutes | Errors per check | Concerns | The flow |
|---|---|---|---|---|
| sources | 10.2 | `0` | 1 | the table one line with a literal `\n` again |
| reminders | 7.8 | `0` | 2 | right, with the two gaps qwen named |
| minutes | 16.9 | `1 → 1 → 1` | 0 | not finished (an error of the trial, fixed since); duplicates by text |

- **reminders**: both concerns are right, and neither the trial nor a
  reading by hand had seen them: a failed draft ends up as `subject: null,
  body: null` without a word of the error, and `analyze_tabular_file`
  reads at most 100 rows without `rows`, so a longer list makes `read`
  fail.
- **sources**: one concern, right and small (no `on_error: collect` in the
  search and the add loop); the table's `"\\n"` stays unseen.
- **minutes**: nine times "ok", although `merge_tasks` merges by the first
  60 characters of the normalised text, and the extraction's "the same
  task only once" sees one part at a time. The build failed on the trial:
  the review prefilled a textarea with the merge's JSON text, which the
  template reads as a list; the form shows it as JSON, the trial wrote one
  Python repr per line, and the script reading the JSON failed in the
  draft and both corrections. The trial answers with the form's text
  since.

With `low` qwen3.8:27b's review is worth its two minutes: 3 concerns, all
right, 2 of them gaps nothing else found, none wrong (with `false` 8, 3
wrong). What it does not see: code that reads plausibly (the doubled
backslash) and merging by text, which it took for the right use of a
script. `vaf_flow_reviewer` thinks with `low` since.

A second run with `low` (18:24, the trial fix in place): *sources* right,
one concern (again no `on_error` in the add loop); *reminders* works, but
its script for the saved drafts joins with `"\\n"`, and qwen named
exactly that ("a literal backslash-n … one long line"); *minutes* has the
right shape and merges by text again (unnamed), and its first draft's
`r"^\\d+[.)\\-:]"` failed in the trial ("bad character range"), which
one round fixed; qwen's one concern there: the extraction is the judging
step and runs without thinking. Two runs with `low`: 6 concerns, none
wrong. The doubled backslash came in each of inkling-2-mini's last three
runs (five places), qwen3.8:27b's flows did not have it. The flow check
reports it as an error since, so a correction round fixes it (all five
places of those runs are found, `replace("\\n", " ")` is not).

### qwen4, new in Ollama (2026-12-04)

`qwen4` (Ollama 0.40.21: architecture `qwen4exp`, 56.4B, Q4_K_M; tools,
vision, thinking with the levels `false`, `low`, `medium`, `high`, `xhigh`,
`max`, default `high`; context up to 1M; Apache 2.0). Its model file
brings its sampling (`temperature 1`, `top_k 20`, `top_p 0.95`) and
`draft_num_predict 4`: speculative decoding with a draft of 4 tokens, part
of its pace. Those are Qwen's settings for thinking (Unsloth's page for
Qwen4-35B-A3B: `temperature 1.0`, `top_p 0.95`, `top_k 20`, no presence
penalty); without thinking Qwen recommends `temperature 0.7`, `top_p 0.8`,
`presence_penalty 1.5`, which an agent with `think: false` sets itself. A
35B model with 3B active parameters plus the n-gram table would fit both
its size and its pace; Ollama's page does not say which variant it is.
Qwen keeps the thinking of earlier turns ("preserve thinking"), as VAF's
`auto` does for this family. As `vaf_default` with those defaults (`vaf bench qwen4`, so
thinking `high`), on the computer above:

| vaf_default | Total | Generation | Reading (cold) | Cities | Warmest |
|---|---|---|---|---|---|
| prompt 1 (cold) | 47.4 s | 1,340 tokens at 53.8 tok/s | 828 tok/s, new tokens 911 | ✔ (+calculator) | – |
| prompt 2 (warm) | 25.5 s | 972 tokens at 53.3 tok/s | new tokens 828 | ✔ (+calculator) | ✔ Munich |
| `think=low`, prompt 1 | 30.9 s | 726 tokens at 53.0 tok/s | 945 tok/s, new tokens 918 | ✔ (+calculator) | – |
| `think=low`, prompt 2 | **18.9 s** | 725 tokens at 52.1 tok/s | new tokens 822 | ✔ (+calculator, get_current_datetime) | ✔ Munich |
| `draft_num_predict=2` (thinking `high`), prompt 1 | 36.1 s | 1,273 tokens at **67.1 tok/s** | 945 tok/s, new tokens 918 | ✔ (+calculator) | – |
| `draft_num_predict=2`, prompt 2 | 18.6 s | 923 tokens at **67.5 tok/s** | new tokens 819 | ✔ (+calculator) | ✔ Munich |
| `draft_num_predict=3`, prompt 1 | 35.3 s | 1,161 tokens at 63.3 tok/s | 952 tok/s, new tokens 921 | ✔ (+calculator) | – |
| `draft_num_predict=3`, prompt 2 | 24.7 s | 1,085 tokens at 61.2 tok/s | new tokens 833 | ✔ (+calculator) | ✔ Munich |
| `think=low`, `draft_num_predict=2`, prompt 1 | 27.8 s | 712 tokens at 65.5 tok/s | 946 tok/s, new tokens 913 | ✔ | – |
| `think=low`, `draft_num_predict=2`, prompt 2 | **16.2 s** | 600 tokens at 63.9 tok/s | new tokens 839 | ✔ | ✔ Munich |

- **Fast for its size:** writing 53–54 tokens a second, about as fast as
  gemma4:26b (54–62) and twice qwen3.8:27b (20–27); reading new tokens
  at 830–910 a second, close to gemma4:26b (900–1,100), four times
  qwen3.8:27b. That pace with 56B weights means few of them are active
  per token (a MoE); how many, `ollama show` does not say.
- **Right**, both cities, Munich, with one `calculator` check per prompt
  (its default thinking). The cache worked: each later call read only
  its new tokens.
- **Memory:** `ollama ps` said 22.3 GB, less than 56.4B at 4 bit
  (about 33 GB): Ollama's figure again, not what the card holds. While
  building (`vaf bench-build`, 64K context) `amdgpu_top` showed 24,272 MiB
  of graphics memory (about 25.5 GB) and GTT next to nothing, against
  21.5 GB for inkling-2-mini and 22.2 GB for qwen3.8:27b in the same role
  (their GTT 0.3–1.3 GB on top). Part of qwen4's 56.4B is an n-gram table
  it reads from disk or the computer's RAM, not from graphics memory: the
  GPU holds the rest, so more model for little more graphics memory than
  the two (the table's RAM comes on top, outside the graphics figures).
- **With `think=low`** it wrote half as many tokens at the same pace:
  30.9 s cold, 18.9 s warm, right again. Warm that is faster than
  gemma4:26b (23–24 s), cold a little slower (24 s): a model more than
  twice gemma4:26b's size as fast as it, a candidate for the agents and
  Trico once measured in flows and long chats.
- **`draft_num_predict=2` writes a quarter faster** than its own 4: 67
  tokens a second instead of 53, the same answers at the same length
  (36.1 s and 18.6 s with `high`); 3 lies between (61–63). Both together,
  `think=low` and a draft of 2: 27.8 s cold, **16.2 s warm**, right, two
  model calls a prompt without the `calculator` check. The agents VAF
  ships carry these lines as comments (`vaf_default`, `vaf_max`, Trico),
  and the builders those of inkling-2-mini and qwen4's draft. As with nemotron-3.5-lightning, a
  shorter draft is accepted more often; for qwen4 an agent of its own
  with `draft_num_predict: 2`.
- Single runs. As a builder and in the flows not measured yet.

#### qwen4 as a flow builder (2026-12-04)

`vaf bench-build qwen4 --reviewer qwen3.8:27b --option think=medium
--option draft_num_predict=2`, the day it came; every flow read by hand.

| Request | Build | Errors per check | The flow | Review (qwen3.8:27b, `low`) |
|---|---|---|---|---|
| sources | 4.5 min | `4 → 0` | right; pages and hits joined by URL; the rating loop has `on_error: continue` while the review joins ratings by position | 1 concern: exactly that gap, with the fix |
| reminders | 3.1 min | `0` | right; the digest numbers the drafts without customer and address | 1 concern: 100 rows at most in `analyze_tabular_file` |
| minutes | 5.3 min | `1 → 0` | the shape right, but parts of 8,000 words by default ("holds a usual transcript as one part"), so the bench's 775 words go in one call; across parts duplicates only by text | 2 concerns: thinking off for the extraction; a failed part stops the run (by design: an error, not a silent gap) |

- **Fast without slowing down in long drafts:** 61.8–66.8 tokens a second
  over 7,000–14,000 tokens (inkling-2-mini 28–29 there), 74.6 in a short
  correction; 13 minutes for all three builds, the reviews took longer
  (2–3 minutes each). qwen3.8:27b took 38 to 56 minutes for the three.
- **The first drafts had form slips the check caught:** *sources* named
  four scripts without writing the Python block, *minutes* put the flow in
  a block of six backticks; one round fixed each.
- **The code is careful:** explicit errors for unexpected shapes, ISO
  dates checked, no doubled backslashes. Its weak spots are of the design:
  `on_error: continue` where a list is joined by position, and a part size
  that sidesteps what *minutes* asks for.

The same with `--option think=high` (18:09, before the `on_error` rule):

| Request | Build | Errors per check | The flow | Review |
|---|---|---|---|---|
| sources | 4.4 min | `0` (1 hint: the trial's cut rating loop) | right; each page paired with its URL inside the reading loop, duplicate URLs also without `#`/`?`, the review script checks one rating per source | 1 concern, half right: no `on_error` on the rating loop (a failed rating stops the run); "with collect the join would crash" is wrong |
| reminders | 4.1 min | `1 → 1 → 0` (no flow block, then `output` a nested step) | right; the drafts loop has `on_error: continue` | 1 concern: that `continue` |
| minutes | 10.3 min | `1 → 3 → 0` (YAML, then fences that did not close, `output` nested) | right: parts of 2,500 words at paragraphs or sentences, duplicates merged per person when most of a task's words match (not only the same words), two lists in the review (assigned, open) and *release* / *cancel* | 1 concern: thinking for the extraction |

- **Better designs, more slips of form:** with `high` qwen4 joined by
  URL instead of position, took the parts as asked and merged duplicates
  by word overlap, a step towards "the same task in other words"; but
  wrapped or fenced its answers wrongly more often, and three of six
  rounds went to that. 18.8 minutes for the three builds (13 with
  `medium`), still half of qwen3.8:27b's time.
- **Writing pace held:** 62–71 tokens a second, also over the 21,500
  tokens of *minutes*' draft.

`think=high` with `temperature=0.8` (18:56, after the `on_error` rule;
Qwen recommends 1.0 for thinking): 4.7, 4.9 and 9.8 minutes with the
reviews, `3 → 0`, `0`, `1 → 0` (four scripts without their Python block,
a syntax error). Two rounds of form instead of three, within what single
runs vary; no faster (63–70 tokens a second). Every loop now has
`on_error: collect`. *sources* and *reminders* right (*reminders* also
saves the drafts to a file); *minutes* weaker than at 1.0: parts of 4,000
words by default (the bench's transcript in one call again), duplicates
only by the same words and across people, and the mails written by a
script from a template instead of a model. Nothing for 0.8; qwen4 stays
at its own 1.0. The trial of *sources* stopped at the reading join (6
hits, 5 pages read: its loop cut short, reported as a hint), so the
rating loop and the review went untried.

A second run with `think=high` and a draft of 2 (20:02, the `on_error`
rule in place): 6.4, 5.0 and 9.4 minutes with the reviews, `5 → 0`,
`1 → 0`, `4 → 0`, and **no concern** from the review in any of the
three. All three right; every loop `on_error: collect`; *minutes* in
parts of 4,000 words by default again (one call for the bench's
transcript), duplicates merged per person by word overlap (70 %). The
rounds were all form: a task declaring inputs its prompt does not use
(one cause, five errors), an answer whose last block was not closed by its
own fence (the check called it "cut off, most likely because the context
was full" at 33 % of it: misleading; since then the message names the
fence the block opened with and puts the mismatch first), and the Python
block left out again.

Two more runs with `high` (20:51 and 21:10, the new fence message in
place):

| Run | sources | reminders | minutes |
|---|---|---|---|
| 20:51 | 4.5 min · `0` · right | 5.7 · `1 → 0` · right | 8.9 · `6 → 0` · right (parts of 1,500 words, duplicates per person by `difflib` ≥ 0.85) |
| 21:10 | 6.3 · `4 → 1 → 1` · **not finished** | 5.0 · `1 → 0` · right (`on_error: continue` on the drafts) | 8.6 · `1 → 0` · right (parts of 6,000 words) |

*sources* at 21:10 failed on form alone: the first draft left out the
Python block, the first correction left out the new task, and the last
answer opened its flow with `----` (four dashes), which is no
frontmatter, so the check found "no flow file". The trial caught a real
slip in *minutes* (a constant used but not defined). Again `output` on a
step inside a condition (third time) and a task declaring an input its
prompt does not use.

**qwen4 with `high`, four runs:** 11 of 12 builds right, 4–10 minutes
each (with the review), one lost to form. At least one round of form in
nine of twelve; the Python block left out in five of the 16 qwen4 drafts
so far. The designs vary from run to run (parts of 1,500 to 6,000 words,
duplicates by word overlap or `difflib`), the flows hold. qwen3.8:27b
took 38–56 minutes for the three and built five of six right.

A fifth run (2026-12-05, 12:55): 5.7, 5.9 and 7.7 minutes, `3 → 0`,
`1 → 0`, `0`, no concern; *sources* and *reminders* right. Read again
for how *minutes* merges duplicates, the five `high` runs: by word
overlap (60 % and 70 %), by `difflib` (0.85), and twice only by the same
words (per person, lower case, without punctuation). The shape is right
every time, the merging never by meaning, the challenge's point; that
counts as "the shape right, duplicates by text" as for inkling-2-mini, so
of the 15 builds: *sources* 4 of 5 right, *reminders* 5 of 5, *minutes*
3 of 5 with a merging that catches other wordings in part, 2 by text.

qwen3.8:27b on the same day as the comparison (`think` its own, the same
reviewer): 18.5, 8.8 and 25.2 minutes, 52.5 for the three, all without a
round, all right; its *minutes* has an agent merge the parts' tasks ("a
task named more than once comes exactly once"). Five concerns of seven
from the review.

**The three builders side by side** (2026-12-05, 17:49 to 19:00, each with
its settings above, qwen3.8:27b reviewing):

| Builder | sources | reminders | minutes | All three |
|---|---|---|---|---|
| qwen4, `high`, draft 2 | 5.5 min · `1 → 0` · **broken**: its filter drops every page that is not a dict, and `scrape_website` gives text, so the rating loop gets nothing (a hint: "loop 'judge' had nothing to go over") | 7.2 · `1 → 0` · right (a customer picked by substring) | 9.4 · `4 → 0` · the shape right, duplicates only by the same words | 22 min |
| qwen3.8:27b, its own | 9.9 · `0` · right | 21.3 · `0` · right | 17.6 · `0` · right, an agent merges by meaning; but an agent also reads the reviewed list back (the review asks a script for that) | 49 min |
| inkling-2-mini, `medium` | 8.7 · `1 → 0` · right | 6.8 · `0` · right (a loop without `on_error` before a pairing: stops loud) | 13.0 · `1 → 1 → 0` · right, duplicates by word overlap (≥ 45 %); the check's doubled-backslash rule caught `r"\\s"` and one round fixed it | 28.5 min |

The same comparison again (2026-12-06, 10:37 to 11:50):

| Builder | sources | reminders | minutes | All three |
|---|---|---|---|---|
| qwen4 | 6.2 · `3 → 0` · right | 6.4 · `1 → 0` · right | 6.5 · `0` · the shape right, duplicates only by the same words | 19 min |
| qwen3.8:27b | 7.2 · `0` · right | 15.3 · `0` · right | 31.9 · `0` · right, an agent merges by meaning | 54 min |
| inkling-2-mini | 8.7 · `1 → 0` · right | 6.9 · `0` · **weak**: its review's button is read by no step, so *cancel* drafts all the same | 17.5 · `3 → 0` · right, an agent merges by meaning | 33 min |

The rule on doubled backslashes caught inkling-2-mini twice more
(`"\\n"` in *sources*, `r"\\d"` in *minutes*), each fixed in the round.
Over both comparisons: qwen3.8:27b six of six right without a round,
inkling-2-mini five of six, qwen4 three of six (one broken, two *minutes*
by text), in about 50, 30 and 20 minutes.

qwen4's broken *sources* is qwen3.8:27b's mistake of 2026-11-27 again:
the hint that a loop got nothing was there, as a hint, and no round
followed. With the five runs before, qwen4 built *sources* right in 4 of
6, *reminders* 6 of 6, and merged *minutes*' duplicates by meaning in none.

### Thinking of earlier turns: kept or left out (2026-11-26)

`include_thinking_history: auto` leaves the thinking of earlier turns out
for gemma4 and keeps it for other models. Whether that is right shows in
the second prompt's first model call: the tokens Ollama read after its
chat template rendered the history, and whether they came from the cache.

```
vaf bench gemma4:26b qwen3.8:27b inkling-2-mini --agent vaf_default --thinking-history
vaf bench gemma4:26b qwen3.8:27b inkling-2-mini --agent vaf_default --no-thinking-history
```

| Prompt 2, first call | kept | left out | Prompt 2 in all, kept · left out |
|---|---|---|---|
| gemma4:26b | 12,419 tokens · 5.8 s | 12,435 tokens · 5.5 s | 33 s · 29 s |
| qwen3.8:27b | 13,207 tokens · **0.5 s** (cache) | 13,037 tokens · 21.0 s (read again) | 49 s · 65 s |
| inkling-2-mini | 15,385 tokens · **0.3 s** (cache) | 13,367 tokens · 15.2 s (read again) | 57 s · 111 s |

- **gemma4** removes the earlier thinking in its own template: the same
  tokens either way. Leaving it out only saves sending it.
- **qwen3.8** and **inkling-2-mini** keep it in the prompt: kept, the
  history is what the model saw in the last turn and Ollama takes it from
  the cache; left out, the history differs from it and is read again (15
  to 21 s here, more in longer sessions). Inkling's thinking adds some
  2,000 tokens of context, qwen's about 170.
- So `auto` is right for all three. Whatever the family, sending the
  thinking does no harm where a template drops it itself.


| Role | Model |
|---|---|
| Small computers (8–16 GB) | `gemma4:e4b` or `gemma4:e2b` (in *Synthesize documents* fast, but with a small model's slips) |
| Reranking the knowledge search | a System One model (`decision`): `d3:2b` fast, `d3:4b` the most on place 1; without one `gemma4:e2b` (`VAF_RERANKER_MODEL`) |
| Decision steps (`VAF_DECISION_MODEL`) | `nimble` (the default): a confidence that makes a threshold work; `nimble-v3:9b`, its sharper successor, 94 % right at 0.9 or more, but non-commercial only (CC BY-NC 4.0); nothing smaller or faster was as reliable (d3, tev1, clef-flash measured 2026-11-16) |
| Agents, chat, flows | `gemma4:26b` (with 32 GB or more); `gemma4:12b` otherwise, the default; `gpt-oss:20b` as fast and right with less memory (13 GB), not yet tried in flows |
| Drafting flows (*Build a flow*) | `qwen3.8:27b` (right every time); in the cloud `glm-5.3-flash:cloud` or `beam:cloud`; `gemma4:26b` if it must be, then read the review step (`gemma4:31b` broke *Collect sources* on 2026-11-10); not `qwen3.6:35b`, `gpt-oss:20b`, `devstral-small-2:24b` or `granite4.2:30b` (flows that pass the check and do not do the job), not `nemotron-3.5-lightning` or `qwen3-coder` (no flow, or one that does not do its job) |
| Not as agents | `deepseek-r1:32b` (no tools in its template), `qwen2.5-coder:32b` and `phi4-mini:3.8b` (no tool calls), `mistral-small3.2:24b` (slow, no cache, an answer that ran on) |
| Slow but right | `gemma4:31b`: three times as long as `gemma4:26b` for the same answers here |
