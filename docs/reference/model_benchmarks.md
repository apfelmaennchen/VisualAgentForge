# Which models work: measured

**What local models really do as VAF agents and flow builders, measured
on real hardware: speed, tool calls, the right answer, and why a model is
fast or slow.** Much is written about models; this page keeps what we
measured. Add your own runs: the command, the hardware, the result.

How the bench works (two prompts as a chat would send them, a weather
stand-in, the agent's tools and options): [the vaf command](cli.md#measuring-models).
Builders are measured with `vaf bench-build`:
[measuring builders](cli.md#measuring-builders); a model in a flow (one
step that judges, many short ones) with `vaf bench-flow`:
[measuring models in a flow](cli.md#measuring-models-in-a-flow). Single runs unless a
range is given; two runs of the same setting differ by up to 15 %, a
build by more (the design can change from run to run).

**How we measure, and what this page is not.** One computer (a Ryzen AI
Max with 64 GB), the models with their defaults or the few options
named, and real tasks as a user would give them, mostly in German; the
result read the way a user would read it. That answers "what runs well
with VAF on such hardware without frustration", not "which model is
the cleverest": general leaderboards measure other tasks (English code
and maths, much thinking, full precision) and help little with that.
So this is no ranking; a model weak in one of our German tasks may do
well in English or elsewhere.

## In short: which model for what

What the runs below measured, as a choice (December 2026):

| Role | Take | Why |
|---|---|---|
| **Building flows** (`vaf_flow_writer`, *Build a flow*) | `qwen3.8:27b` with its default thinking; about 22 GB of graphics memory at 64K, about 2.4 GB more at the builder's 96K (a 24 GB card is tight) | the most reliable: in the comparisons of 2026-12-05/06 six of six right without a correction, its *minutes* merging duplicates with an agent, by meaning; about 50 minutes for the three requests: [qwen3.8:27b](#qwen3827b-and-qwen36) |
| Building flows, faster, with 64 GB or more | `mistral-5-nano` with `think: low`; 51 GB loaded, so a 64 GB computer runs nothing else beside it (with shared memory, as here; on a graphics card it must fit the card) | six of six right at the first draft in two runs, in about 20 minutes for the three requests, half of `qwen3.8:27b`'s time; merges *minutes* by meaning with an agent; made in Europe (Mistral AI), under the *Mistral 5 Ecosystem Open-Weight License* (a preview; read its terms before commercial use): [other models](#other-models) |
| Building flows, faster | `inkling-2-mini` with `think: medium`; about 21.5 GB | five of six right in the same comparisons, in about 30 minutes; writes doubled backslashes now and then, which the check catches: [inkling-2-mini](#inkling-2-mini) |
| Building flows in the cloud, when the request may leave the computer | `inkling-2-small:cloud`, `glm-5.3-flash:cloud` or `beam:cloud` (a project copy of `vaf_flow_writer`, `ALLOW_CLOUD_MODELS=true`) | all three requests right in 3 to 7 minutes for a few cents; the request, the project's names and descriptions and the trial's messages go to the cloud, the flow then runs locally: [cloud models](#cloud-models) |
| Running flows, agents, chat | `gemma4:26b` (32 GB or more), else `gemma4:12b` (the default) | fast, right in the bench, the best dossier in *Synthesize documents*, the best one-message minutes: [gemma4](#gemma4) |
| Agents and chat, the candidate | `qwen4` with `think: low` and `draft_num_predict: 2`; about 25.5 GB, its n-gram table in RAM on top | as fast as `gemma4:26b` in the bench (27.8 / 16.2 s against 24 / 23 s) with a model twice its size; in the meeting flow as good as `gemma4:26b` at the same thinking level (88 % both), better only with its default `high` (93 %); but its German is sloppy (English not measured), so German texts and Trico stay with `gemma4:26b`. As a builder fast (about 20 minutes for three) but three of six right: [qwen4](#qwen4) |
| Small computers (8–16 GB) | `gemma4:e4b`, `gemma4:e2b` | the small ones that call tools and compare right; extracting yes, merging across a long text no |
| Reranking the knowledge search | with a System One model pulled anyway: `VAF_KNOWLEDGE_RERANK=decision` with `d3:2b` (0.9 s) or `d3:4b` (2.2 s); else `VAF_RERANKER_MODEL=gemma4:e2b` | a decision model put more on place 1 than any dedicated reranker; e2b is as good as Qwen3-Reranker 0.6B: [Reranking](#reranking-the-knowledge-search-2026-11-16) |
| Decision steps (`VAF_DECISION_MODEL`) | `nimble` (the default) | a confidence that makes a threshold work; `nimble-v3:9b` sharper, but non-commercial only (CC BY-NC 4.0) |
| Not as agents | `deepseek-r1:32b`, `qwen2.5-coder:32b`, `phi4-mini:3.8b`, `mistral-small3.2:24b` | no tool calls, or slow without a cache: [others](#other-models) |

The first start offers these as sizes (*Small*, *Standard*, *Large*),
which only fill in `VAF_DEFAULT_MODEL` and `VAF_BUILDER_MODEL`. A flow
built on a big computer runs on a small one: the builder is needed once,
the flow every day. Read a built flow before you trust it: the check and
the trial catch the form, not every mistake of meaning
([builders compared](#flow-builders-compared)).

What did not make local building better: more thinking (`qwen3.8:27b`
with `xhigh`: twice the time, the same structure), a bigger dense model
(`ripple-preview`, 65B: right, four times as long), smaller or faster
models (flows that pass the check and do not do the job).

## The computer and the bench table (2026-11-02)

Ryzen AI Max 385, 64 GB unified memory (about 256 GB/s), Linux, Vulkan,
Ollama 0.40.11; agent `vaf_default` (`num_ctx` 32768, `num_gpu` 99,
`draft_num_predict` 4). Prompt 1 after unloading the model (cold), prompt
2 in the same session. *Cities*: all four looked up; *warmest*: the last
line names the warmest city. *Reading* is the prompt tokens over the
prefill seconds: with the cache it counts tokens not read again, so it
compares, it is no pace. *Memory* is `ollama ps`, which is often wrong
([memory](#memory-what-ollama-ps-says-and-what-the-card-holds)). Ollama
runs with `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0`: the
context's cache takes half the memory of Ollama's default (f16), so with
the default the figures grow by that much more with `num_ctx`.

| Model | Total cold / warm | Writing | Reading | Cities | Warmest | Memory |
|---|---|---|---|---|---|---|
| `gemma4:26b` | 34.2 / 30.6 s | 53–60 tok/s | 1,400–2,000 | ✔ | ✔ | ~19 GB |
| `qwen3.6:35b` | 34.5 / 30.7 s | 62–64 tok/s | 1,300–1,900 | ✔ | ✔ | 22.2 GB |
| `gpt-oss:20b` | 31.0 / 22.1 s | 47–48 tok/s | 2,400–3,350 | ✔ | ✔ | 13.2 GB |
| `bvassie/gemma4:26b-a4b-it-qat-mtp` | 31.2 / 22.5 s | 57–65 tok/s | 1,500–2,750 | ✔ | ✔ | ~19 GB |
| `gemma4:12b` | 42.9–49.2 / 47.6–57.8 s | 41–46 tok/s | 700–1,560 | ✔ | ✔ | ~8 GB |
| `bvassie/gemma4:12b-it-qat-mtp` | 38.4–44.1 / 44.2–47.3 s | 45–51 tok/s | 780–2,160 | ✔ | ✔ | ~8 GB |
| `gemma4:12b-it-qat` | 57.6 / 72.1 s | 23 tok/s | 810–1,170 | ✔ | ✔ | 8.7 GB |
| `gemma4:e4b` | 24.5 / 32.1 s | 64–67 tok/s | 1,800–2,500 | ✔ | ✔ | small |
| `gemma4:e2b` | 17.0 / 21.4 s | 96–105 tok/s | 2,800–3,800 | ✔ | ✔ | small |
| `qwen3.5:4b` | 30.6 / 32.1 s | 48–51 tok/s | 1,600–2,400 | ✔ | ✘ | 3.7 GB |
| `nemotron-3-nano:4b` | 12.2 / 37.2 s | 61–65 tok/s | 2,450–5,570 | ✘ 1/2, then ✔ | ✔ | 3.2 GB |
| `llama3.2:3b` | 15.2 / 8.7 s | 63–72 tok/s | 2,000–3,100 | ✔ | ✘ | 6.4 GB |
| `granite4.2:8b`, `think=false` | 45.9 / 34.2 s | 27–30 tok/s | 1,370–3,500 | ✔ | ✔ | 11.4 GB |
| `granite4.2:8b` | 71.7 / 78.0 s | 27–31 tok/s | 1,350–3,170 | ✔ | ✔ | 11.4 GB |
| `qwen3.5:9b` | 42.4 / 45.0 s | 32–33 tok/s | 1,200–1,780 | ✔ | ✘ | 6.2 GB |
| `devstral-small-2:24b` (11-03) | 110.9 / 78.2 s | 12.5–12.7 tok/s | 350–460 | ✔ | ✔ | 20.0 GB |
| `mistral-small3.2:24b` | 449.9 / 173.8 s | 13–14 tok/s | 280–1,050 | ✔ | ✔ | 20.0 GB |
| `mistral-nemo:12b-instruct-2407-q5_K_M` | 64.4 / 75.2 s | 21–23 tok/s | 520–780 | ✔ | ✘ | 14.3 GB |
| `granite4.2:30b`, `think=false` | 120.1 / 89.7 s | 10–10.5 tok/s | 300–900 | ✔ | ✔ | 26.9 GB |
| `granite4.2:30b` | 261.3 / 314.0 s | 10–11 tok/s | 465–1,230 | ✔ | ✔ | 26.9 GB |
| `qwen3.8:27b` | 107.9 / 80.8 s | 23–24 tok/s | 350–540 | ✔ | ✔ | 17.4 GB |
| `qwen3.6:27b` | 82.5 / 84.0 s | 22–25 tok/s | 350–530 | ✔ | ✔ | 17.5 GB |
| `gemma4:31b` | 111.3–113.6 / 106.2–125.7 s | 18–20 tok/s | 270–400 | ✔ | ✔ | ~19 GB |
| `bvassie/gemma4:31b-it-qat-mtp` | 107.5 / 105.4 s | 21–22 tok/s | 300–435 | ✔ | ✔ | ~18 GB |
| `deepseek-r1:32b` | 51.4 / 56.6 s | 11 tok/s | – | ✘ none | – | 28.8 GB |
| `qwen2.5-coder:32b` | 40.4 / 8.0 s | 10.5 tok/s | – | ✘ none | – | 28.8 GB |
| `phi4-mini:3.8b` | 7.3 / 1.1 s | 57–60 tok/s | – | ✘ none | – | 7.5 GB |
| `llama3.3:70b` (dense, Q4_K_M, 12-10, more memory for the GPU) | 185.9 / 85.0 s | 5.1 tok/s | 114–120 | ✔ | ✔ | 53.6 GB |
| `glm-4.7-flash` (11-10) | 93.0 / 119.3 s | 21–27 tok/s | 320–324, no cache | ✔ | ✔ | 20.8 GB |
| `ripple-preview` (65B dense, 11-10; again 12-10) | 481.0 / 311.3 s; 302.4 / 279.4 s | 5.4–5.6 tok/s | 110–335 | ✔ | ✔ | 39.3 GB |
| `nemotron-3.5-lightning` (11-19, its draft 2) | 49.3–59.9 / 35.0–55.7 s | 65.0–74.4 tok/s | new tokens 900–1,000 | ✔ | ✔ | 25.7 GB |
| `flint` (39.8B, NVFP4, 11-10) | 53.9 / 33.4 s | 50–51 tok/s | 1,650–2,540 | ✔ | ✔ | 22.4 GB |
| `inkling-2-mini`, `think=false` (11-26) | 57 / 35 s | 25–28 tok/s | 340–430 | ✔ | ✔ | 24.9 GB |
| `qwen4`, `think=low`, draft 2 (12-04, Ollama 0.40.21) | 27.8 / 16.2 s | 64–66 tok/s | new tokens 830–950 | ✔ | ✔ | 22.3 GB |
| `flint-1.1`, `think=false` (Q4_K_M, 12-10) | 18.5 / 15.0 s | 72–74 tok/s | new tokens 1,080–1,260 | ✔ | ✔ | 24.2 GB |

**With `vaf_default`'s shorter prompt** (2026-12-18, Ollama 0.40.23, the
same bench): `gemma4:12b` 35.4 / 37.6 s, `gemma4:26b` 33.9 / 29.0 s,
`qwen4` with `think=low` 35.6 / 19.5 s (cold start with 10.5 s loading),
with its default thinking 46.3 / 26.6 s; every model found all cities and
named the warmest. The first call is about 6,000 tokens either way: most
of it is the tools' descriptions, the prompt was a few hundred tokens of
it. qwen4 with its default thinking called `calculator` to compare the
temperatures after the prompt said "compute with `calculator`"; the
sentence now says comparing numbers needs none. The times are not a fair
comparison with the table (another Ollama version).

Later re-runs (2026-11-10 to 11-19, newer Ollama, a few more tools in
`vaf_default`) gave the same speeds within the spread of single runs:
`gemma4:26b` 35.7–40.7 / 23.8–38.8 s, `qwen3.8:27b` 104.6–121.5 /
60.1–87.5 s. Each later call in the bench brings about 5,700 new tokens
(a tool result), so its seconds show the pace of reading new tokens:
`qwen3.8:27b` about 200–230 a second (26.8 s for 5,681),
`gemma4:26b` and `nemotron-3.5-lightning` 900–1,100 (6.4 and 6.7 s).

What the table shows across models:

- **Speed is memory bandwidth.** Every written token reads all active
  weights once: a dense 27B (17 GB) writes 23–24 tokens a second here,
  a dense 65B (39 GB) 5.4. A mixture of experts (MoE) reads only its
  active part: `gemma4:26b` (4B of 25B active) beat `gemma4:12b` in every
  row, but needs memory for all of it. More memory at the same bandwidth
  fits bigger models, it does not make them faster.
- **Long inputs are bound by reading** (prefill: 250–330 tokens a second
  for the dense 27–31B models, about 900–1,100 for gemma4:26b): short,
  stable system prompts (the prompt cache), documents in parts and
  `think: false` for simple tasks help most.
- **Multi-token prediction doubles the writing.** A small draft head
  guesses several tokens, the model checks them at once, the answers stay
  the same: `gemma4:12b-it-qat` without one writes 23 tokens a second,
  `gemma4:12b` with one 41–46. Community QAT builds with a draft head
  are a few percent faster: not worth a model you cannot pull again.
- **Finding the data is not reasoning on it.** Every model with working
  tools looked up all four cities; `qwen3.5:4b`, `qwen3.5:9b`,
  `llama3.2:3b` and `mistral-nemo` then named the wrong city.

## Models

### gemma4

The default family: tools, images, a draft head in Ollama's own tags,
thinking optional. `include_thinking_history: auto` leaves earlier
thinking out, which its template drops anyway.

- **`gemma4:26b`** (MoE, ~19 GB, 19.8 GB on the card at 32k): the agent
  and flow model with 32 GB or more. Fast and right in the bench; the
  best dossier in *Synthesize documents* (3:46, the only one naming a
  real contradiction); in one chat message the best minutes of the long
  meeting (27 of 29, nothing wrong, 32 s). It stays Trico's model.
  As a builder it is not reliable: a review without the list (11-02),
  4 hits and 4,000 characters instead of the asked 8 and 8,000 (11-11),
  *minutes* split a part per turn (11-06).
- **`gemma4:12b`** (dense, ~8 GB): the default. Right in the bench at
  41–46 tokens a second. In the minutes flow it was the only one to keep
  the open tasks apart before the task named that; in a long meeting 26
  of 29 as a flow, a good extractor with thinking (7 of 7, 26 of 29 on
  other transcripts). It gave the same 76 source ratings in three runs.
- **`gemma4:e4b`** and **`gemma4:e2b`** (about 4B and 2B effective, with a
  draft head): the only models under 8B that also named the warmest
  city; e2b writes 96–105 tokens a second (160–225 in short flow steps).
  e2b reranks well ([below](#reranking-the-knowledge-search-2026-11-16)).
  In *Synthesize documents* e2b took 1:15 with every citation right but
  English and German mixed; e4b mostly English. e4b rated sources 2.4
  times as fast as 12b, 69 of 76 alike (the others all too kindly), 12
  reasons in English. As cheap steps beside a big model they shine:
  reading a list back or writing six mails in seconds.
  Small models extract, they do not merge: a correction, a hand-over or
  "nobody" across a long text is beyond e2b.
- **`gemma4:31b`** (dense): right, but 18–20 tokens a second, three times
  `gemma4:26b`'s time for the same answers. In one chat message with
  thinking the best extraction of the long meeting (28 of 29, 2:41). As
  a builder second on 11-02, broke *sources* on 11-11 (a loop's result
  read as `{'web_search': …}`).

### qwen3.8:27b and qwen3.6

**`qwen3.8:27b`** (dense, 17.4 GB by `ollama show`; on the card 21.0 GB
at 32k, 23.4 GB at 64k, 22.2 GB + 1.3 GB GTT as builder) is the builder.
Slow: 20–24 tokens a second writing, about 220 new tokens a second
reading (a 10,000-token tool result costs it about 45 s), so not for
chat. In a flow build it is the most reliable model we have:

- 2026-11-02 and 11-03: every flow right at the first draft (six of six),
  the reference for *reminders*; its thinking varies more from run to run
  (4,400 to 12,900 tokens for one request) than between `low` and
  `medium`. `xhigh`: more care in details (`concurrency`, `on_error`, a
  language input), twice the time, the same structure.
- 2026-11-26/27, with the trial meeting real pages: five of six right in
  two runs (38 and 56 minutes). Its *sources* broke now and then: page
  text read as a record, a whole record passed as the URL; the trial
  showed it as a hint that started no round (now an error where a script
  empties a list of texts). Once 38.8 minutes for one draft,
  97 % of its 64K context: it checked itself three times, which
  `vaf_flow_writer` (no check tools) no longer allows.
- 2026-12-05/06, two comparisons: six of six right without a round,
  its *minutes* merging the parts' tasks with an agent, by meaning; 49
  and 54 minutes for the three.
- 2026-12-06, a larger request (a planner, an editable plan, workers per
  kind of task, a verifier, a report): the draft read nine sections of the
  docs and thought about 45,000 tokens, which filled its 64K context
  before it answered (37 minutes); the correction built the flow without
  errors (29 minutes), with three faults of meaning (the verifier read the
  plan before the review, deleting a task broke the dependencies, a
  dependent task got descriptions instead of results). The writer now
  reads at most two sections, and its skill has a rule for dependent tasks
  (waves). A request of that size is better built in two parts. Built
  again with both (17:00): one call, no doc read, about 52,000 of 64K
  tokens, 41 minutes with two corrections; waves by the planner's ids, the
  plan from the review: the three faults gone. Left: the third wave did
  not get the first wave's results, and lines of the review it could not
  read were dropped without a word (one of them after a correction round
  loosened a check the trial's samples could not meet: now a hint).
  inkling-2-mini (`think: low`) reviewed it in 1.5 minutes: eight times
  ok, nothing wrong, none of the faults seen.

As the **design reviewer** (`vaf_flow_reviewer`) with `think: low`: about
two minutes a review, 6 concerns in two runs, none wrong, two gaps
nothing else had found (a failed draft ending as `null` without a word,
100 rows at most read). Without thinking 8 concerns, 3 wrong. It does not
see code that reads plausibly (a doubled backslash) and took merging by
text for the right use of a script. Since 2026-11-27 the reviewer thinks
with `low`.

**`qwen3.6:27b`** reads and writes at the same pace (same architecture):
pick between the versions by what they write. **`qwen3.6:35b`** is the
MoE (about 3B active): the fastest writer of 11-02 (62–64 tokens a
second), right in the bench, but it invented a file name in *Synthesize
documents* (a wrong citation reads right; the check caught it) and wrote
flows that pass the check and do not do the job (11-02; working on
11-11).

### qwen4

`qwen4` (Ollama 0.40.21: architecture `qwen4exp`, 56.4B including an
n-gram table, Q4_K_M; tools, images, thinking `false`, `low`, `medium`,
`high`, `xhigh`, `max`, default `high`; Apache 2.0). Its model file sets
`temperature 1`, `top_k 20`, `top_p 0.95` (Qwen's values for thinking;
without thinking Qwen recommends `temperature 0.7`, `top_p 0.8`,
`presence_penalty 1.5`) and `draft_num_predict 4`. The pace points to a
MoE with about 3B active; Ollama does not say. Gufo serves the same
model as Qwen4 35B-A3B (22 GB loaded fits 35B in Q4_K_M, not 56B; the
rest of the count is the n-gram table):
[Gufo against Ollama](#gufo-against-ollama-2026-12-30). `auto` keeps its earlier
thinking, as Qwen's "preserve thinking" wants.

| `vaf_default` (2026-12-04) | Prompt 1 (cold) | Prompt 2 (warm) | Writing |
|---|---|---|---|
| defaults (`high`, draft 4) | 47.4 s | 25.5 s | 53–54 tok/s |
| `think=low` | 30.9 s | 18.9 s | 52–53 tok/s |
| `draft_num_predict=2` | 36.1 s | 18.6 s | **67 tok/s** |
| `draft_num_predict=3` | 35.3 s | 24.7 s | 61–63 tok/s |
| `think=low`, draft 2 | **27.8 s** | **16.2 s** | 64–66 tok/s |

- **As fast as `gemma4:26b`** (24 / 23 s) with a model twice its size:
  writing like it, reading new tokens at 830–950 a second (four times
  qwen3.8:27b). Right every time; with thinking it checks with
  `calculator` once, with `low` and a draft of 2 it does not.
- **A draft of 2 writes a quarter faster** than its own 4, the same
  answers: a shorter draft is accepted more often (as for
  nemotron-3.5-lightning). The agents VAF ships carry these settings as
  comments.
- **Memory:** `ollama ps` 22.3 GB; on the card while building (64K)
  24,272 MiB (about 25.5 GB) and next to no GTT. The n-gram table lives
  in the computer's RAM, not in graphics memory, so 32 GB of graphics
  memory (or 64 GB shared) suit it.
- **In a flow** (`vaf bench-flow`, 2026-12-07, [below](#measured-with-vaf-bench-flow-2026-12-07))
  it extracts meeting tasks as well as `gemma4:26b` when both think
  (`think=low`: 107 and 107 of 122, in the same time); with its default
  `high` it found more (226 of 244 against 212) and lists some of the
  tasks nobody took on (gemma4:26b left them out every time). In a planner flow and a chat it wrote
  sloppy German and once an empty JSON answer, so it suits the steps that
  judge or extract, not the ones that write German for people (English
  not measured; most tests here are German).
- **German in a chat** (2026-12-08, tried by hand): clearly weak, no
  match for `qwen3.8:27b` or `gemma4:26b`. English not tried.
- **As Trico** (2026-12-30, a project copy used for real, `think: low`,
  draft 2, 64K): unfit. It thinks on and on and chases things nobody
  asked for, in a conversation with 24 tools and 9 skills. Trico stays
  with `gemma4:26b`.

**As a builder** fast, slips of form, and weaker in meaning than the two
above. Builds take 3–10 minutes with the review (13–22 minutes for the
three requests), writing 62–71 tokens a second even over 21,500-token
drafts (inkling-2-mini 28–29 there).

- `think=medium` (12-04): 13 minutes for three, all of the right shape;
  `on_error: continue` where a list is joined by position (the review
  named it, and the check does now), *minutes* in parts of 8,000 words,
  so the bench's transcript went in one call.
- `think=high`, five runs (12-04/05): better designs (pages joined by
  URL, duplicates merged by word overlap or `difflib`), and more slips of
  form: the Python block left out in five of 16 drafts, fences not
  closed, a flow opened with `----`; one build lost to that alone.
  *sources* 4 of 5 right, *reminders* 5 of 5, *minutes* always in the
  right shape but never merged by meaning. `temperature=0.8` gave
  nothing; it stays at 1.0.
- The comparisons (12-05/06): three of six right; one *sources* broken
  (a filter dropped every page that was not a record, while
  `scrape_website` gives text), both *minutes* merging only identical
  words.

The code it writes is careful (explicit errors, ISO dates checked, no
doubled backslashes); its weak spots are of the design.

### inkling-2-mini

`inkling-2-mini` (Ollama 0.40.18 and later: architecture
`inkling2_loop`, 26.1B, a MoE with 5.4B active, IQ4_NL on this AMD
computer; tools, images, thinking from `false` to `max`, default `high`;
context up to 1M). **Looping**: 12 of its 24 layers run three times per
token, so it reads about 11B weights per token: writing 25–28 tokens a
second, 38 after its update (2026-11-29, Ollama 0.40.19, cheaper draft
proposals) in short answers, still 28–29 in long drafts. Its model file
brings no sampling values; Unsloth recommends `temperature 1.0`,
`top_p 1.0`, `top_k 0`.

| `vaf_default`, prompt 1 · 2 (2026-11-26) | Total | Generated tokens |
|---|---|---|
| `think` high (default) | 141 · 69 s | 2,771 · 971 |
| `think=low` (two runs) | 79–105 · 40–69 s | 1,121–1,584 · 293–1,000 |
| `think=false` | **57 · 35 s** | 544 · 496 |
| qwen3.8:27b, `think=false` | 89 · 50 s | 877 · 713 |
| gemma4:26b | 24 · 23 s | 725 · 768 |

- **Right every time**, the most detailed answers; with any thinking it
  checks its numbers with `calculator`, a round or two more. Its failed
  `calculator` calls (several expressions in one) now get a message that
  says what to do.
- **As an agent** twice as slow as gemma4:26b; as Trico (`think: low`)
  it used the tools very well and kept a very matter-of-fact tone, but
  wrote 18–28 tokens a second: too slow for a conversation partner.
- **Memory:** `ollama ps` said 24.9 GB, later 8.3 GB; on the card while
  building 21.5 GB and 0.3–0.8 GB GTT, less than qwen3.8:27b, since its
  context cache grows little.

**As a builder** the second choice, at about twice qwen3.8:27b's pace:

| Builder setting | All three | Result |
|---|---|---|
| `think` high | 122 min | right, *minutes* duplicates by text; 18,000–48,600 tokens a draft |
| `think=medium`, three runs (11-26/27) | 21–27 min | *sources* and *reminders* right every time, *minutes* right in one of three |
| `think=low` | 13 min | *sources* broken (no URL in the ratings), *minutes* a part per turn |
| `medium`, every trial fix, two runs (11-27) | 26, 29 min | four of six right, one more working |
| `medium`, the comparisons (12-05/06) | 28.5, 33 min | five of six right; one *reminders* whose review button no step read |

`think=medium` is its level for building. It writes doubled backslashes
(`"\\n".join`, `r"\\d"`): a backslash and an n, not a line break, which
runs without an error. It did in most of its runs; the check reports
them as errors since 2026-11-27, and a round fixes them. Sometimes it
asks per customer in *reminders* instead of reviewing the whole list.

### gpt-oss:20b

A MoE (about 3.6B active, MXFP4), 13 GB: in the bench as fast as
`gemma4:26b` (31 / 22 s) with less memory, the cache works, its template
writes the tools compactly. It always thinks (`think: false` does
nothing); with `low` it is as fast as gemma4:26b in *Synthesize
documents* but drops half the sources, with `medium` it keeps most at
twice the time. In the minutes flow it gave the open tasks to the chair
and ran into a loop. **No builder**: on 11-02 flows that pass the check
and do not do the job, with `high` one right of four builds (it thinks
10,000–27,000 tokens a round, so its speed does not make it faster), on
11-11 one working *sources*.

### nemotron-3.5-lightning

A hybrid of Mamba and attention layers with experts (`nemotron_h_moe`,
32.9B; 24.9 GB on the card at 32k, only 0.35 GB more at 64k: the Mamba
layers keep a state of fixed size). In the bench as fast as `gemma4:26b`
in writing (65–74 tokens a second with its own draft of 2, not 4),
slower overall because it thinks longer (1,500–3,100 tokens an answer;
`medium` does not cut it). In the chat the only one of three without a
mistake (weekday, values, summary). **Builds nothing**: it loaded the
builder's skills again and again (25 calls in one build) until the
context ran out, and sent the check a sentence instead of a flow
(11-10, 11-11).

### Other models

- **`flint`** (39.8B, NVFP4, 100 % on the GPU even on AMD): as fast as
  gemma4:26b warm, reads fastest; as a builder it lost the URLs (11-11).
- **`flint-1.1`** (Recursive's coding model, 39.8B MoE with about 2.5B
  active, Q4_K_M, 24.2 GB, 256K context; tools and thinking, no images,
  no draft head; thinking only on or off, no levels). Its model file
  brings Recursive's sampling (`temperature 1`, `top_k 20`, `top_p
  0.95`); Recursive means thinking to be always on. In the bench
  (2026-12-10, `vaf_default`, one run each) every setting was right, the
  warmest city too:

  | Setting | Prompt 1 / 2 | Tokens written |
  |---|---|---|
  | as shipped (thinking) | 131.8 / 124.9 s | 7,500 / 7,700 |
  | `think=low` (means on) | 57.2 / 81.2 s | 3,350 / 5,360 |
  | **`think=false`** | **18.5 / 15.0 s** | 490 / 490 |
  | `think=false`, Qwen's sampling without thinking | 17.4 / 12.2 s | 380 / 300 |

  It writes 70–74 tokens a second (faster than `flint`, without a draft),
  so the time is all in how much it writes: thinking, it ended both
  prompts with an answer of 3,000–4,400 tokens where others need a few
  hundred, and after two prompts the context was at 30K of 32K. Without
  thinking it is faster than `gemma4:26b` and `qwen4`; the sampling
  changed nothing worth a setting, so its own stays. `think: false`
  stands as a comment in `vaf_default` and `vaf_max`.

  **As a builder** (`vaf bench-build`, 2026-12-10, writer `num_ctx`
  65,536) 2 of 6, the job it is made for notwithstanding:

  - without thinking (44 minutes): *reminders* right, though one agent
    call drafts all customers' letters; *sources* lost, its last round
    described the fix in words and wrote no flow; *minutes* merges only
    identical text, and its parser of the review fails on every line
    with an empty person or date (`"a – b – "` stripped loses the last
    separator);
  - thinking (69 minutes): *sources* right (pages joined by position
    with `collect`, the review's table and `keep` list as asked);
    *reminders* lost, all three rounds filled the 64K context with
    thinking; *minutes* in agents throughout: one merging only identical
    lines, one parsing the reviewed list and one grouping it, where
    scripts give the same answer every time.

  Its code is tidy; like qwen4 it does not merge by meaning, and it
  writes and thinks so much that the draft round alone took 9–12 minutes
  at 82–100 % of the context.
- **`glm-4.7-flash`**: no prompt cache in the bench (each tool round read
  again), but in the chat; slow for a MoE (21–35 tokens a second). As a
  builder no flow (11-11).
- **`granite4.2:8b`** with `think=false` matches `gemma4:12b` (46 / 34 s),
  no images. **`granite4.2:30b`** is right but writes 10 tokens a second
  and thinks long (4–5 minutes a prompt; `think=false` 120 / 90 s); as a
  builder it wrote script names without any Python, now an error.
- **`devstral-small-2:24b`**: right and as fast as qwen3.8:27b, but a new
  message reads the whole prompt again (a full prefill each chat turn);
  as a builder an error two corrections did not fix.
- **`qwen3-coder`** (30.5B MoE, no thinking): fast, no usable flow in
  three requests. **`lfm2.5:24b`**: does not write VAF's flow format.
  **`muse-glimmer`**: two of three right, *minutes* broken (loop results
  read keyed by step id). **`ornith-1.5:35b`**: *sources* broken.
  **`ripple-preview`** (65B dense): right, the same way as qwen3.8:27b,
  four times as long (5.4 tokens a second). Again in the bench on
  2026-12-10 (Ollama 0.40.21): right, 302 / 279 s instead of 481 / 311,
  as it thought less (930–1,070 tokens a prompt); reading 110–120 new
  tokens a second, about as `llama3.3:70b`.
- **Small ones**: `qwen3.5:4b`, `qwen3.5:9b`, `llama3.2:3b` find the data
  and get the comparison wrong; `nemotron-3-nano:4b` stopped after one
  city in its first prompt.
- **Not as agents**: `deepseek-r1:32b` lists tools, but its template
  leaves them out of the prompt (1,225 tokens where 5,850 were sent);
  `qwen2.5-coder:32b` had them and called none; `phi4-mini:3.8b` named
  the tool and did not call it; `mistral-small3.2:24b` wrote 5,508
  tokens as one answer and, like `mistral-nemo`, reads the whole prompt
  again each tool round (its template puts the tools before the last
  message). The bench names each of these cases by itself now.
  `llama3.3:70b` did not fit with a 32k context in 64 GB on 11-02; with
  the graphics card given more of the memory (2026-12-10: 53.6 GB loaded,
  100 % on the GPU) it was right in both prompts, the warmest city too,
  in 186 / 85 s: a dense 70B writes 5 tokens a second and reads 115–120,
  a tenth of a MoE's pace, and the second model call of each prompt read
  its whole prompt again (shorter than the first call's; cause not
  found). Right, but too slow for an agent; short answers (140–250
  tokens) are all that keeps it near two minutes.

- **`mistral-5-nano`** (Mistral 5 Nano Preview, `NemoChonk-Nano-95B-A7B-Preview`:
  despite the name 98.5B, a MoE with about 7B active, Q4_K_M, 51.2 GB
  loaded, 1M context; no images in Ollama (the GGUF has no image encoder; Ollama 0.40.25 answers "nemochonk: image input is not supported yet", so with it as the default model set `VAF_DEFAULT_VISION_MODEL`); tools and thinking `low`, `true`, `high`, `max`,
  default `high`; a hybrid of SSM layers and sparse attention (every fourth or fifth layer), 512 experts with 10 used; a draft head (`nextn`, one layer) in 4 bits like the rest, and `draft_num_predict=4` slows it: 29.4 tokens a second instead of 41, 1.7 GB more loaded (12-20, 113 / 62 s). The tag `95b-a7b-gguf-bf16` (58.6 GB loaded, the dense parts and the draft head in BF16, `draft_num_predict 4` by default) is slower still with `think=low`: 288 / 130 s, writing 19–20 tokens a second and reading 295–315 cold, with 2,300–4,300 tokens a prompt and a `calculator` call again; on shared memory the BF16 parts cost more than the draft saves. Its model file sets `temperature 1`,
  `top_p 1`, `min_p 0.005`; *Mistral 5 Ecosystem Open-Weight License*,
  with limits on commercial use by what sources say, not read here). In the bench
  (2026-12-20, `vaf_default`) right in both prompts, the warmest city
  too. As shipped it thinks long: 115.6 / 69.0 s with about 2,500 tokens
  a prompt (and a `calculator` and a date it did not need, with the
  prompt before 12-18); with **`think=low`** 65–68 / 27 s, 700–880
  tokens. Writes 41 tokens a second, reads 516–545 cold, and the second
  prompt starts from the cache (0.2 s). **As a builder** (`vaf
  bench-build`, `think=low`, two runs on 12-20): all three requests right
  at the first draft both times, no correction round, 19.5 and 20
  minutes for three (drafts of 11,000–19,000 tokens at 41 a second).
  *minutes* in parts as the request asks, merged by an agent, by meaning;
  one draft marks a conflict between parts as "PRÜFEN:" for the review
  instead of guessing. *reminders* filters the dates in a script, one
  letter per customer. *sources* had no `on_error` on its search and
  rating loops in the first run, on all three in the second. Run on
  `besprechung_lang.txt` (gemma4:12b extracting, four parts and a
  merge): 27 of 29 by the key (28 read by hand), the Grün estimate left
  with Ben as well as Emil, four duplicates, 9.5 minutes. Its first
  build (before 15273e5) failed on two mistakes of the check, not its
  own.
- **`muse-glimmer-1.5`** (27.9B, Q4_K_S, 1M context; tools, thinking,
  images). Until 12-20 every tool round failed with 500 "tool message has
  no name or call ID": VAF sent the tool's name as `name`, Ollama reads
  `tool_name`. With that fixed, `think=low`: right in both prompts,
  63.9 / 50.6 s; writes 35–36 tokens a second, reads only 300–320 (half
  of `mistral-5-nano`'s pace). The second prompt's first call takes 16 s
  for 11,583 tokens: only the start (system prompt and tools, about
  6,600 tokens) came from the cache, the first turn was read again,
  probably because its template shows earlier turns differently from how
  it showed them during the turn. Not the earlier turns' thinking
  (12-26, Ollama 0.40.26, `think=medium`): with `--no-thinking-history`
  the second prompt's first call took 16.4 s for 11,674 tokens, with its
  thinking kept 17.1 s for 11,915; both times only the system prompt and
  tools (about 6,700 tokens) came from the cache and the first turn
  (about 5,000) was read again at about 300 a second. Whole prompts
  65.7 / 50.4 s kept, 75.4 / 50.1 s left out (the cold one with 12.7 s
  loading): no gain. It has no template to read: `--template` shows only
  `{{ .Prompt }}`, the model file names `RENDERER glimmer-1.5` and
  `PARSER glimmer`, so Ollama formats the turns in its own code. The
  re-reading most likely comes from there (earlier turns rendered
  differently from the running one), not from what VAF sends; a matter
  for Ollama. So does its thinking in a flow starting with a copy of the
  instruction (12-26, *code bench*). `ollama ps` says 2.8–3.3 GB, far below
  its weights; `amdgpu_top` shows 19,849 MiB (about 20.8 GB) in graphics
  memory with it loaded (12-26), so plan for about 21 GB.
  Its thinking levels (12-22, Ollama 0.40.25, right in every run): as
  shipped (`xhigh`) 89.9 / 69.2 s with 1,350–1,420 tokens a prompt and a
  `calculator` call it did not need; `medium` 57.1 / 50.3 s, 630–730
  tokens; `low` 56.2 / 45.9 s, 600–610 tokens. `medium` costs next to
  nothing over `low` here; the second prompt reads its first turn again
  at every level.
  **As a builder** (`vaf bench-build`, `think=medium`, one run, 12-22):
  11 minutes for the three requests, the fastest local builder so far
  (drafts of 3,200–4,400 tokens at 28–31 a second). *sources* and
  *reminders* right at the first draft: `on_error: collect` on every
  loop over outside data, dates compared in a script, one letter per
  customer, the buttons read by a condition. *minutes*: parts of 4,000
  words (the meeting whole in one), but the merging is a script that
  compares exact words, so a task said twice in other words stays twice
  (like qwen4); and a failed part stops the run although its loop
  collects errors. Its first draft left out `script:` on four script
  steps, one correction added them.
  A second run with `think=high` (21 minutes): *sources* and *reminders*
  right again (*reminders* after two corrections for code blocks not
  closed), *minutes* again in parts of 3,000 words merged by a script
  comparing the task's words, and again `script:` left out on five
  steps. More thinking gave nothing here but time.

### Cloud models

Ollama's cloud models, as reference for the builder (prices of
2026-11-11 and 11-27):

| Model | Three requests | Cost | Notes |
|---|---|---|---|
| `inkling-2-small:cloud` (594B MoE, 17B active) | all right, 3 min | about 7 cents | its *minutes* merges by meaning: the challenge as meant |
| `beam:cloud` | all right, about 5 min | about 2 cents | as right as qwen3.8:27b, ten times as fast |
| `glm-5.3-flash:cloud` | all right, 7 min | about 6 cents | the most thorough flows (dates as dates, `on_error: collect`) |
| `glm-5.3:cloud` | *sources*, *minutes* right | about 25 cents each | filled 99 % of 64K in one draft |
| `gemma4:31b-cloud` | two usable, seconds a round | – | the same small flaws as `gemma4:31b` |

A cloud model does not rerank: Ollama's cloud returns no token
log-probabilities, so VAF refuses it as `VAF_RERANKER_MODEL`.

## Flow builders compared

`vaf bench-build` runs *Build a flow* on three requests, and each flow is
read by hand:

- *sources*: search, read the pages, rate them, a review with a table
  and the useful ones, add those to the knowledge base;
- *reminders*: overdue invoices from a table, grouped per customer, a
  review with *create* / *cancel*, one German letter draft per customer;
- *minutes*: [the minutes challenge](#the-minutes-challenge).

| Builder | Right | Time for three | Where it fails |
|---|---|---|---|
| `qwen3.8:27b` | 6/6 at the first draft (11-02/03); 5/6 with every trial fix (11-27); 6/6 without a round (12-05/06) | 38–56 min | *sources* now and then (the shape of a tool's result) |
| `mistral-5-nano`, `think=low` | 6/6 at the first draft, two runs (12-20), no correction round | 19.5–20 min | 51 GB loaded; a loop without `on_error` in one *sources* |
| `inkling-2-mini`, `medium` | 4/6 and one working (11-27); 5/6 (12-05/06) | 21–33 min | *minutes* duplicates by text; doubled backslashes (caught) |
| `muse-glimmer-1.5`, `medium` / `high` | 4/6 (12-22, one run each): *sources* and *reminders* right both times | 11 min (`medium`), 21 min (`high`) | *minutes* merges by text both times (a script, exact words); drafts leave out `script:` on script steps, fences not closed (caught) |
| `qwen4`, `high`, draft 2 | 3/6 (12-05/06); *sources* 4 of 5 before | 13–22 min | *minutes* never by meaning; slips of form (caught) |
| `flint-1.1`, with and without thinking | 2/6 (12-10) | 44 min without, 69 with | *minutes* by text; without thinking a last round with no flow, with it a full context |
| `gemma4:26b`, `gemma4:31b` | about half | 12–14 min for two (11-02) | review steps without the list, deviations from the request |
| cloud (above) | all | 3–7 min | – |
| `gpt-oss:20b`, `qwen3.6:35b`, `devstral-small-2`, `granite4.2:30b`, `nemotron-3.5-lightning`, `qwen3-coder`, `lfm2.5:24b`, `glm-4.7-flash` | rarely or never | | flows that pass the check and do not do the job, or no flow |

What the builds taught:

- **0 errors does not mean right.** Many broken flows passed the check
  and the trial: a field a script reads that is not there, a review whose
  answer no step uses, text taken for a record. Each such case the
  trial could see became an error or a warning (a loop a script emptied,
  a review answer nobody reads, a cut loop); what reads plausibly and
  runs (merging by text) only a reader sees.
- **A hint starts no round.** Twice a trial said "loop … had nothing to go
  over" and the build ended broken; such cases are errors now where the
  cause is certain.
- **More thinking is not better.** For inkling-2-mini `medium` beats
  `high` (five times as fast, as good) and `low` breaks; qwen3.8:27b's
  levels vary less than its runs.
- **Builds of one model differ.** One run is a sample; a design (part
  size, how duplicates merge) can change from run to run.

### The minutes challenge

`vaf bench-build … --task minutes`: a made-up team meeting
(`besprechung.txt`, 775 words, four people) and a request that names the
goal, not the steps. A right flow:

- finds the tasks (who, what, until when) with an agent, in parts only if
  the transcript needs them;
- merges them: the offer to Krume is said three times, the stand booking
  twice, each time in other words, so a model has to see that they are
  one (a script that compares the text finds none);
- shows the list in a review the person can edit, and the steps after it
  read the edited list;
- groups by person and keeps the tasks nobody took on apart, without a
  mail (the privacy policy, catering at the stand); leaves out what is no
  task (the SSL certificate, done; a new post, undecided);
- drafts one mail per person, sends nothing, and ends with an overview.

The point is the merging by meaning: `qwen3.8:27b` and the cloud models
do it with an agent; inkling-2-mini sometimes, qwen4 never (word overlap
at best). The tasks the meeting holds: [meeting transcripts](bench_meetings.md).

## Meetings: chat or flow

Since 2026-12-06 `vaf bench-flow` runs a fixed flow of this kind (one
part, an extraction with every task, a review, a mail per person) with
each model on the four transcripts and counts the list against a key:
[measuring models in a flow](cli.md#measuring-models-in-a-flow). The
runs after the next section were made by hand, with flows the builder
wrote.

### Measured with `vaf bench-flow` (2026-12-07)

**Read these runs with care**: every model ran with its own default
thinking, in the extraction and in the mails (gemma4:12b and 26b thought
about 2,000 tokens a mail, qwen4 and the small gemma4 400–650), so the
times and part of the differences measure the defaults; and the count
rewards finding a task more than its details. Since then the mail agent
runs without thinking, the report names each agent's options, and every
deadline the meetings name is checked (re-counted: 99 % right for qwen4,
gemma4:26b, 12b and e4b, 95 % gpt-oss:20b, 86 % gemma4:e2b). The runs
with one thinking level for all follow the next table.

`vaf bench-flow gemma4:26b qwen4 --runs 2`, run twice (2026-12-06 21:24
and 2026-12-07 00:39), so four runs per model and transcript; both with
their own options (qwen4 thinking `high`, draft 4), every agent step on
the model; the lists counted against the keys (after the count was
sharpened on these runs: merged lines, two names, text in brackets):

| Transcript (tasks) | gemma4:26b, found | qwen4, found | Extraction, gemma4:26b · qwen4 |
|---|---|---|---|
| `besprechung` (15) | 11, 11, 12, 11 | 13, 14, 14, 13 | 44–62 s · 42–57 s |
| `besprechung_lang` (29) | 26, 26, 25, 26 | 26, 29, 25, 25 | 72–185 s · 112–148 s |
| `strategie_meeting` (7) | 7, 7, 7, 7 | 7, 7, 7, 7 | 31–46 s · 32–40 s |
| `crm_meeting` (10) | 9, 9, 9, 9 | 10, 10, 9, 10 | 40–58 s · 43–56 s |
| **all four runs** | **212 of 244** | **226 of 244** | whole runs 2,641 s · 1,904 s |

- **The tasks nobody took on decide it**: `gemma4:26b` left them out in
  every run (0 of 20), although the task says to list them with an empty
  person; `qwen4` listed 8 of 20 (one of them with a person). Both missed
  the stand's cost to Clara in most runs of the long meeting, gemma4:26b
  the till interface of the short one.
- Wrong persons, wrong dates, duplicates: one in 32 runs. The corrected
  date (27 November), the hand-over to Emil, the post and the blog
  article as two: right in nearly every run.
- **Faster as well**: a quarter less time over all runs, the mails in
  about half the time; gemma4:26b's extraction of the long meeting
  varied from 72 to 185 s between the two nights.
Four more models (2026-12-07, two runs each), all six side by side:

| Model | Runs | Found | Nobody's tasks kept | Wrong | Time a run |
|---|---|---|---|---|---|
| `qwen4` | 4 | **226 of 244 (93 %)** | 7 of 20 | 1 | 119 s |
| `gemma4:26b` | 4 | 212 of 244 (87 %) | 0 of 20 | 0 | 165 s |
| `gemma4:12b` | 2 | 98 of 122 (80 %) | 1 of 10 | 0 | 277 s |
| `gemma4:e4b` | 2 | 94 of 122 (77 %) | 1 of 10 | 0 | **36 s** |
| `gemma4:e2b` | 2 | 92 of 122 (75 %) | 0 of 10 | 9 | 31 s |
| `gpt-oss:20b` | 2 | 89 of 122 (73 %) | 3 of 10 | 4 | 112 s |

- **`gemma4:e4b` is the bargain**: three points below `gemma4:12b` at an
  eighth of its time, nothing wrong. `gemma4:e2b` finds as much but gives
  tasks to the wrong people (nine mistakes, a third of them the tasks
  nobody took on given to someone).
- **`gemma4:12b` is slow here** mostly in its mails (161–256 s for four
  to six short drafts, `gemma4:26b` 37–148 s); its extraction of the long
  meeting took 115–128 s.
- **`gpt-oss:20b` is erratic**: 7 of 7 in both strategy meetings, but one
  CRM run listed two tasks of ten.
- The same misses for all: the stand's cost to Clara, the till interface
  and the move date of the short meeting, the tasks nobody took on.
- With `--option think=low --option draft_num_predict=2` qwen4 did
  *strategie_meeting* in 35 s instead of 65–68 s, 7 of 7 again.

**One thinking level for all** (2026-12-08, `--option think=low --option
draft_num_predict=2`, two runs; gemma4 knows only on and off and thought
with `low`; the mails without thinking since the day before):

| Model | Found | Dates right | Nobody's tasks kept | Wrong | Time a run | Day before (own defaults) |
|---|---|---|---|---|---|---|
| `qwen4` | **107 of 122 (88 %)** | 94 of 94 | 2 of 10 | 1 | 78 s | 93 %, 119 s |
| `gemma4:26b` | **107 of 122 (88 %)** | 95 of 95 | 0 of 10 | 0 | 78 s | 87 %, 165 s |
| `gemma4:12b` | 100 of 122 (82 %) | 84 of 90 | 1 of 10 | 6 | 98 s | 80 %, 277 s |
| `gemma4:e4b` | 88 of 122 (72 %) | 71 of 79 | 1 of 10 | 8 | 30 s | 77 %, 36 s |

- **qwen4's lead was its thinking level**: with `low` like the others it
  finds as much as `gemma4:26b`, no more, and keeps fewer of the tasks
  nobody took on (2 of 10 against 7 of 20 with `high`). gemma4:26b still
  leaves those out every time: a trait of the model, not of its setting.
- **The times halved**: the mails took 100–180 tokens instead of up to
  2,200 and 5–23 s instead of up to 256 s; `gemma4:12b` went from 277 to
  98 s a run. Single runs vary: qwen4 extracted the long meeting once in
  229 s at 20 tokens a second, once in 78 s.
- **The small ones write deadlines less exactly**: `gemma4:12b` and
  `gemma4:e4b` wrote "no date" or a vaguer one for 6 and 8 tasks that
  have one; the large two had every deadline right.

**And without thinking** (the same day, `--option think=false --option
draft_num_predict=2`, two runs), beside the two settings before:

| Model | `think=false` | `think=low` | own default | Nobody's tasks kept, `false` |
|---|---|---|---|---|
| `qwen4` | **88 %, 37 s** | 88 %, 78 s | 93 %, 119 s (`high`) | **10 of 10** |
| `gemma4:26b` | 83 %, 30 s | 88 %, 78 s | 87 %, 165 s | 0 of 10 |
| `gemma4:12b` | 77 %, 31 s | 82 %, 98 s | 80 %, 277 s | 0 of 10 |
| `gemma4:e4b` | 72 %, 17 s | 72 %, 30 s | 77 %, 36 s | 0 of 10 |

(found of the meeting tasks, time a run; the defaults with the mails
still thinking.)

- **Thinking costs time and brings little here**: without it every run
  took a third to a half of the time; gemma4:26b and 12b lost five
  points, qwen4 and e4b none. The deadlines stayed right (96–99 %).
- **qwen4 without thinking found the long meeting's tasks best of all
  runs** (29 and 27 of 29) and every task nobody took on, but once broke
  off: its answer for the strategy meeting ended after three tasks in
  tags of its own (`Produ>Foto</what>`), 3 of 7. Its model file brings
  the sampling for thinking (`temperature 1`, `top_p 0.95`); without
  thinking Qwen recommends 0.7 and 0.8 with `presence_penalty 1.5`, which
  an agent sets itself.
- **With Qwen's sampling without thinking** (2026-12-08, `--option
  think=false --option temperature=0.7 --option top_p=0.8 --option
  presence_penalty=1.5 --option draft_num_predict=2`, two runs): 105 of
  122 (86 %), deadlines 92 of 93, 33 s a run, no answer broke off and
  nothing unreadable; but **0 of 10 tasks nobody took on** (10 of 10 with
  the sampling for thinking). The steadier sampling cost what the other
  one found beyond the obvious: two runs each are too few to say which
  is better, the break-off is the surer loss.
- `gemma4:26b` never lists the tasks nobody took on, at any setting.
- **So for the step that extracts**: `qwen4` without thinking (86–88 %,
  half a minute a run; with Qwen's non-thinking sampling it did not break
  off but left out the tasks nobody took on) or `gemma4:26b` with
  thinking (88 %); `gemma4:e4b` without thinking for a small computer, at 17 s a run
  and 72 %, deadlines as right as the large ones'.

The minutes flow and a chat message on longer transcripts
(`besprechung_lang.txt`: 3,900 words, 29 tasks; two transcripts in
another form; the keys in [meeting transcripts](bench_meetings.md)):

| Setup | Time | Found |
|---|---|---|
| one chat message, `gemma4:26b`, `think: false` | 32 s | **27 of 29**, nothing wrong, every trap right |
| one chat message, `gemma4:31b`, thinking | 2:41 | **28 of 29**, nothing wrong |
| one chat message, `gemma4:12b`, thinking | 1:05 | 26 of 29, nothing wrong |
| one chat message, `gemma4:e2b`, thinking | 23 s | about 24 of 29, 5 wrong, mails to the whole team |
| flow in 3 parts, `gemma4:12b` | 2:22 | 26 of 29, duplicates across parts not merged |
| flow in one part, `gemma4:31b` extracting with thinking, `gemma4:e4b` the rest | 2:48 | 27 of 29, nothing wrong |
| flow in one part, `gemma4:26b` extracting, `gemma4:e4b` the rest | about 2 min | 25 of 29, nothing wrong |
| flow in one part, `gemma4:12b` extracting with thinking | 1:04–2:49 | 7 of 7, 7 of 10 and 26 of 29 on the three transcripts, nothing wrong |

- **While a transcript fits the context, one call beats parts:** the
  model sees the summary and the turns it corrects at once, which no
  merging across parts gives back, and the quality follows the model's
  size. A second pass comparing parts with the list made it worse.
- **A flow earns its place** with the review, the mails after it, nothing
  sent and the same form each time, not with parts: one part
  (`max_words` above the transcript's length), thinking and the big model
  for the one step that judges, a small model (`gemma4:e4b`) for reading
  the list back and the mails (8 s instead of 2 minutes).
- **A small model does better in a flow:** e2b in a chat took the agenda
  and done things for tasks and wrote each person's mail to everyone; in
  the flow (one small job a step) it found 10 of 13 of the short meeting
  with every person right. What crosses parts (a correction, a hand-over,
  "nobody") it cannot do, smaller parts or not.
- **Open tasks are the hardest trap:** only gemma4:12b kept them apart
  until two sentences in the extraction task said that a task nobody takes
  on has no person and chairing makes nobody responsible.

### A planner flow against one chat message (2026-12-06)

The *Hermes Kanban* flow (built by `inkling-2-small:cloud`: a planner,
the plan in a review, workers per kind of task in waves, a verifier, a
report) against the same goal as one message to `vaf_default`: a
two-hour workshop with a schedule, three exercises, open-access
literature, costs (420 € to compute) and an invitation draft.

| | One chat message (qwen4, `think: low`, draft 2) | The flow (planner and verifier qwen3.8:27b, workers qwen4) |
|---|---|---|
| Complete | all five parts | the invitation empty (`{"result": ""}`), the verifier's assessment empty |
| Costs, 120 minutes | right, right | right, right (summed up by the step) |
| Sources | real ones from OpenAlex, PDFs among them; one venue wrong | from memory, marked unchecked (the test cut the research off); one invented domain |
| Consistent | the invitation names the schedule's modules | the schedule takes the exercises' durations |
| Mistakes shown | hardly; one assumption unmarked | many open points marked, notes on the plan |
| German | many slips (merged words, English ones) | English words in the exercises |
| Time | **91 s**, 4 model calls, 14,700 tokens of context | **19.5 minutes** (5 of them the person's review), the research alone 33 calls and 148,000 tokens in |

- **While the job fits one context, one call of a strong model wins**:
  it sees exercises, times and invitation at once and keeps them
  consistent, and has no hand-overs to lose something in. The same as
  the meetings above.
- **The flow's own failure modes**: answers that are empty but valid
  JSON, passed on as results (the builder's skill has a rule since), and
  hand-overs.
- **Where a flow should win**: much material (thirty sources to read
  rather than four), small models, a review with consequences (before
  sending or buying), the same job every week. To measure again with the
  research as a real prerequisite and `gemma4:26b` writing.
- `qwen4` wrote sloppy German in both, an argument against it for texts
  (and for Trico); `gemma4:26b` writes German better.

The rematch (23:46, researcher and writer `gemma4:26b`, the plan as
proposed, the research a real prerequisite): all five parts in 13
minutes, real sources from OpenAlex, clean German, the invitation naming
the schedule's modules; as complete as the chat, eight times slower.
The researcher did the whole job in its step (schedule, costs, a mail)
and the later steps took it over; the verifier (`qwen3.8:27b` under a
JSON schema) wrote a list of its own field names. A verifier whose
answer only a person reads is text since (the builder's skill).

**With a small model the flow wins** (2026-12-07, every agent
`gemma4:12b` against `vaf_default` on `gemma4:12b`):

| | Chat | Chat with the method in the prompt | Flow |
|---|---|---|---|
| Time | 56 s | four messages, about 2.5 minutes of model time | 12.7 minutes |
| Research | none: the calculator only | **none, though it says "I searched the knowledge base and the internet"**: no tool call at all | web search and OpenAlex, 6 calls |
| Literature | search tips instead of sources | three made-up or useless links (a DOI it calls "an example link", a search page) | five real, freely readable sources (two open-access PDFs) |
| 120 minutes, 420 € | right (two exercises in one block), right | right, right (computed in its head) | right, with a break; right |
| Its own check | – | "✅ 3 freely accessible sources with URLs" | the verifier missed a mismatch of durations |

The method in the prompt (a plan, waiting for an OK, the parts one by
one, research first, a check at the end) was followed in form, not in
substance: the small model wrote the phases and a check table and called
no tool, then confirmed its invented sources. In the flow the research
is a step of its own, with an agent that has only research tools and
nothing else to do, so it searched. The gain is in the enforcement, not
in the method: a strong model follows a method in a chat (qwen4 above),
a small one needs the structure.

Earlier builds of the same request: `qwen3.8:27b` first filled its 64K
context reading the docs, then built it in 41 minutes with two faults of
meaning; `inkling-2-small:cloud` built it right in one call (55 s);
`gpt-oss:120b-cloud` in under four minutes, but with one agent for
every kind of task and no results passed on.

## Ollama and the hardware

### Memory: what `ollama ps` says and what the card holds

`ollama ps` (the bench's "loaded" figure) is what Ollama plans for, not
what the graphics card holds: it said 1.3 GB for a gemma4:26b that took
19.8 GB, 24.9 GB for inkling-2-mini against 21.5 GB on the card, 17 GB
for qwen3.8:27b against 22.2 GB. Measure with `amdgpu_top` (or the
system's GPU monitor). A model needs its weights plus the context's
cache: a dense model's cache grows with `num_ctx` (qwen3.8:27b +2.4 GB
from 32k to 64k), gemma4's sliding window and nemotron's Mamba layers
hardly. Too little memory shows as "radv/amdgpu: Not enough memory"; the
bench then says what to try.

**Splitting the shared memory** (a Ryzen AI Max with 64 GB): the BIOS
reserves a part for the graphics card (VRAM), the driver can lend it more
on demand (GTT). AMD's ROCm guide for these chips advises a small
reservation (0.5 GB) and a large GTT limit set in the kernel (`amd-ttm`
from amd-debug-tools, or `ttm.pages_limit`, counted in 4 KB pages; a
reboot, kernel 6.18.4 or newer). Measured here:

- Vulkan uses both parts: `llama3.3:70b` (53.6 GB at 32k, the cache in
  q8_0) ran with 32 GB VRAM and 24 GB GTT (2026-12-10); with the split
  of November it did not start. At 64k its cache would need about 5 GB
  more, beyond the 56 GB.
- ROCm saw 32 GB where Vulkan saw 47 (11-06,
  [below](#rocm-against-vulkan-2026-11-06)): it needs the GTT limit
  raised, the split AMD advises. Not measured with that split yet.
- 0.5 GB VRAM and 57 GB GTT (12-30, `amdgpu.gttsize` and
  `ttm.pages_limit` for `MemTotal` less 4 GiB): Vulkan writes as fast as
  with 32 + 24 GB (`qwen4` with `think=low` 55–56 tok/s, as that morning),
  but only with `num_gpu 99`: without it Ollama guesses the layers for the
  GPU from the VRAM and wrote at 23–33 tok/s, part of it on the CPU. The
  agents VAF ships set `num_gpu: 99`; an agent of your own should too.
  The first cold prompt after the change read at 173 tok/s once (6,548
  tokens in 37.8 s), the later ones at 930–1,040.
- Tools then show "512 MB VRAM"; what the card holds `amdgpu_top` shows
  (VRAM and GTT together).

**Two models side by side: Ollama unloads by its estimate, not by what
the models take** (2026-12-30, Ollama 0.40.26, Vulkan, 57 GB GTT;
`OLLAMA_NUM_PARALLEL=2`, `OLLAMA_KV_CACHE_TYPE=q8_0`,
`OLLAMA_NUM_BATCH=2048`). `qwen4` in *Synthesize documents*
(`text_summarizer`, `num_ctx` 32768) and `qwen3.8:27b` as Trico (65536)
were loaded in turn, each evicting the other, though together they took
about 39 GB (`ollama ps`: 22 + 17 GB). Ollama's log has two figures for
the same load:

| Metric | `qwen4`, 32768 | `qwen3.8:27b`, 65536 |
|---|---|---|
| llama.cpp, before loading (`projected to use`) | 21.6 GiB | – |
| `ollama ps` | 22 GB | 17 GB |
| Ollama's scheduler (`predicted`, evicting) | 36.2 GiB | 42.7 GiB |
| … for a context of (`predicted_num_ctx`) | 65,536 | 131,072 |

- The scheduler counts each agent's `num_ctx` once per parallel slot
  (`OLLAMA_NUM_PARALLEL=2`: twice), and its estimate stays well above
  what llama.cpp allocates: probably without the q8_0 cache and the
  attention layers whose cache does not grow with the context (qwen4's
  linear ones, gemma4's sliding window); not checked.
- So 79 GiB "needed" against 57 available, and a model switch on every
  hand-over between the flow and Trico (qwen4 loads in about 6 s).
- What lowers the estimate: `OLLAMA_NUM_PARALLEL=1` (then one request
  per model at a time: a flow loop's `concurrency` on one model waits)
  and a smaller `num_ctx` where it is enough (Trico's conversation filled
  27 % of 64K). The line `predicted=` in `journalctl -u ollama` shows
  what Ollama reckons after a change. Not measured yet.

### The prompt cache

Each tool round sends the whole conversation again; Ollama reads only the
new part when the start is unchanged. gemma4, qwen, inkling, nemotron and
gpt-oss use it. A template that puts the tools before the last message
(`mistral-nemo`, `mistral-small3.2`) changes the start every round and
reads everything again; `devstral-small-2` reads all again with each new
message. The bench notes such calls. More checkpoints for hybrid models
(`LLAMA_ARG_CHECKPOINT_MIN_SPACING_NT=0`) changed nothing: the cache
worked already, the slow reading was the model's pace.

### `draft_num_predict`

Use the model's own value (`ollama show`): gemma4 brings 3, nemotron 2,
qwen4 4. For gemma4:12b 3 and 4 wrote equally fast; nemotron and qwen4
write faster with 2 (a shorter draft is accepted more often). The agents
VAF ships do not set it; the values we measured are comments in them.

### Gufo against Ollama (2026-12-30)

[Gufo](https://gufo.blog) is an inference engine for Ryzen AI machines
(own kernels for RDNA 3.5, an OpenAI-compatible API, a few chosen models,
in a container). `scripts/backend_compare.py` sent both the same agent
turn: a system prompt with tools and a question (7,156 tokens), a tool
result of about 5,200 tokens, a follow-up; `think=low` in both, 32K
context, 0.5 GB VRAM and 57 GB GTT, Ollama 0.40.26 with `num_gpu 99`.

| Metric | Gufo, Qwen4 35B-A3B (UD-Q4_K_XL, DFlash2 draft) | Ollama `qwen4` (Q4_K_M), draft 2 | Ollama `qwen4`, draft 4 (its default) |
|---|---|---|---|
| Prefill (read, not cached) | 3,118–3,202 tok/s | 976–1,005 | 981–1,009 |
| Writing, the long answer (365–462 tokens) | 164 tok/s | 64 | 50 |
| First token after the tool result | 1.7 s | 5.4 s | 5.3 s |
| From the cache (per call) | 0 / 58 / 100 % | the same | the same |
| Three calls, without loading | 9.0 s | 21.8 s | 27.4 s |

The same turn with NemoChonk Nano 95B-A7B (Ollama: `mistral-5-nano`,
family `nemochonk`; Gufo: `nemochonk-nano-95b-a7b-q4`, UD-Q4_K_XL, with
`--stream-experts`), `think=low`, three runs on Gufo, two on Ollama:

| Metric | Gufo, NemoChonk (runs 2 and 3) | Ollama `mistral-5-nano` (Q4_K_M) |
|---|---|---|
| Prefill (read, not cached) | 1,781–1,827 tok/s (the first run 1,395–1,686) | 536–552 |
| Writing, the long answer (270–473 tokens) | 59–60 tok/s | 42 |
| First token after the tool result | 2.8–2.9 s | 9.3 s |
| From the cache (per call) | 0 / 57 / 100 % | the same |
| Three calls, without loading | 14.0–15.4 s | 36.8–42.2 s (load 42.6–43.2 s) |

- With qwen4 reading about three times as fast and writing about two and
  a half times; with NemoChonk reading about 3.3 times, writing 1.4
  times (Gufo's draft accepted about half its tokens, with qwen4 two
  thirds and more). The caches work alike.
- NemoChonk (60.3 GB) does not fit Gufo's GPU memory whole: with
  `--stream-experts` it held 14.7 GB of GTT after the first run and 47.9 GB
  after the third, the experts it used moved over; RAM was full beside
  it (1.9 GB free), so nothing else of size runs at the same time.
  Ollama loads its 51 GB each time from the SSD, as the file does not fit
  the page cache beside it.
- qwen4: one run each; Gufo had its model loaded (7.2 s at its start),
  Ollama loaded in 6.2 s. Gufo takes 29 GB of GPU memory for the model, its draft model and the
  image projector, and up to 16.5 GB of RAM for its prompt cache, against
  22 GB for Ollama; at its start it takes the model's whole context
  (1M tokens, 31 GB of cache) unless `--context` says less.
- Tool calls work (a tool call with `reasoning_content` apart, the
  arguments by grammar); the answer reports the times and the cache.
- VAF talks to Ollama's API; Gufo speaks only the OpenAI API, serves one
  model per class chosen at its start, and sets the context there, not
  per agent. A backend for it would be a change of VAF's model layer, not
  a setting. Since 2027-01-01 the [VAF Router](router.md) does it in front
  of VAF (next section).

### Gufo behind the VAF Router, against Lemonade and Ollama (2027-01-01)

The same Gufo model (Qwen4 35B-A3B, UD-Q4_K_XL, its DFlash2 draft, 32K
context), reached from VAF two ways: through Lemonade (which speaks
Ollama's API and runs Gufo as a backend of its own) and through the
[VAF Router](router.md). Then `vaf bench qwen4-gufo gemma4:26b --warm`
through the router, Ollama 0.40.26, the Ryzen AI Max 385 (64 GB).

| Trico (`vaf_default`), Gufo's Qwen4 | through Lemonade | through the VAF Router |
|---|---|---|
| Which weekday? (one tool call), the whole turn | 16.6 s | **2.9 s** |
| First piece of the answer after the tool result | 0.496 of 0.498 s (all at the end) | **0.135** of 0.447 s (streamed) |
| Prompt tokens reported, first and second call | 6,427, then 112 | 6,442, then **6,557** (the whole prompt) |
| Reading | about 400 tok/s | **2,835 tok/s** |
| Writing (Lemonade's own figure; the bench below) | 64.8 tok/s | **141–151 tok/s** |
| Times in the telemetry | partly negative | plausible; the router's own share 2–4 ms a call |

`vaf bench --warm` through the router (Gufo keeps its model loaded from
its start, so a cold start does not exist for it):

| Metric | Gufo `qwen4-gufo` (router) | Ollama `gemma4:26b` |
|---|---|---|
| Reading, new tokens per call | 3,000–3,170 tok/s | 1,010–1,370 tok/s |
| Writing | 141–151 tok/s | 70–73 tok/s |
| Prompt 2 (loaded, cached) | **8.2 s** | 17.8 s |
| Prompt 1 | 13.1 s | 42.7 s (23.4 s of it loading) |
| Tool calls and answers | ✔ 2/2, ✔ warmest city | ✔ 2/2, ✔ warmest city |

The same model on both servers, `think=low` for both (`vaf bench
qwen4-gufo --warm --option think=low` and `vaf bench qwen4 --option
think=low --option draft_num_predict=2`):

| Metric | Gufo, Qwen4 (router, its own draft) | Ollama `qwen4`, draft 2 |
|---|---|---|
| Reading, new tokens per call | 2,828–3,083 tok/s | 831–950 tok/s |
| Writing | 125–129 tok/s | 68–72 tok/s |
| Prompt 2 (loaded, cached) | **6.4 s** | 9.2 s |
| Prompt 1 | 9.9 s | 51.2 s (22.3 s of it loading) |
| Tool calls and answers | ✔ 2/2, ✔ warmest city | ✔ 2/2, ✔ warmest city |

Close to the measurement of 2026-12-30 without VAF (reading about three
times, writing about twice as fast): the router costs nothing measurable.
A draft length given with `--option draft_num_predict` does not reach
Gufo (the router leaves Ollama's loading options out; Gufo sets its draft
at its start).

Two more models, the local Gufo started by the router (its load time the
container's start) against the same model on Ollama, `vaf bench` with
cold starts:

| Metric | Inkling 2 Mini: Gufo (UD-Q4_K_XL) | Ollama (IQ4_NL) | Qwen3.8 27B: Gufo (UD-Q4_K_XL) | Ollama (Q4_K_M) |
|---|---|---|---|---|
| Reading, new tokens per call | 1,766–2,377 tok/s | 668–744 tok/s | 418–467 tok/s | 265–300 tok/s |
| Writing | 71–76 tok/s | 44–48 tok/s | 35 tok/s | 25–28 tok/s |
| Prompt 1 (cold) | **42.9 s** (7.3 s loading) | 120.4 s (12.8 s) | **79.4 s** (8.4 s) | 112.7 s (11.3 s) |
| Prompt 2 | **24.8 s** | 30.2 s | **55.5 s** | 93.9 s |
| Tool calls and answers | ✔ 2/2, ✔ warmest city | ✔ 2/2, ✔ warmest city | ✔ 2/2, ✔ warmest city | ✔ 2/2, ✔ warmest city |

- Gufo gains most with a mixture of experts (Qwen4 35B-A3B: reading about
  three times, writing about twice as fast); with the dense Qwen3.8 27B
  about 1.5 and 1.3 times: each token goes through all weights, and the
  memory bandwidth bounds both servers.
- Inkling thinks much (2,142 tokens written in prompt 1), so writing sets
  its time and prompt 2 gains little.
- `qwen3.8:27b` on Ollama read prompt 2's start again (14,034 tokens in
  26.3 s, Gufo 0.5 s from its cache), unlike `qwen4` with the same rule for
  earlier thinking; why is open.
- Not quite the same files: Gufo's quantizations differ from Ollama's (in
  the header). Both models downloaded in about 3 minutes at first (18.6 and
  19.7 GB); since then `vaf router --pull` does that.

NemoChonk Nano 95B-A7B (2027-01-02, `think=low`), more than the memory
holds: Gufo loads part of its experts from the SSD as needed. Against
Ollama's `mistral-5-nano:95b-a7b-gguf-bf16` (58.7 GB by `ollama ps`):

| NemoChonk 95B-A7B | Local Gufo | Ollama |
|---|---|---|
| Reading, new tokens per call | 1,514–1,686 tok/s | 286–297 tok/s |
| Writing | **56–65 tok/s** | 25–28 tok/s |
| Prompt 1 (cold) | 117.0 s (97.4 s loading) | 146.8 s (53.1 s) |
| Prompt 2 | **12.3 s** | 67.8 s |
| Tool calls and answers | ✔ 2/2, ✔ warmest city | ✔ 2/2 (+ calculator), ✔ warmest city |

- A 95B model writing faster than the dense Qwen3.8 27B on Gufo (35
  tok/s): only 7B are active per token, and loading experts from the SSD
  hardly slowed it once loaded. The load takes long (97 s), once, as long
  as `idle_stop` does not stop it.
- Not the same work: Ollama wrote over twice the tokens (1,418 against 668
  in prompt 1) and called the calculator too; perhaps Gufo keeps `think=low`
  tighter for this model. Part of the gap in the totals comes from that;
  the pace per token does not.
- Not the same files: Ollama's tag says BF16 and reports BF16, but 58.7 GB
  does not fit BF16 weights of 98.5B; what it holds is not known here.
- Gufo reports neither `thinking` nor a family for it: set `family =
  "nemochonk"` and `capabilities = ["completion", "tools", "thinking"]` in
  the router's file.

- Through Lemonade a request with tools was not streamed (Lemonade runs
  it without streaming on the backend and sends two lines: the whole
  message, the end), and its Gufo wrote far below Gufo's own pace.
- The bench table's prefill column divides the whole prompt, cache
  included, by the time of the part read now (7,905 and 26,917 T/s for
  Gufo); the reading pace per call below the table ("new T/s") is the
  real one.
- `gemma4:26b` read its whole prompt again in prompt 2 (12,170 tokens in
  5.0 s, Gufo 0.1 s): its earlier thinking is left out (the gemma4 rule),
  so the start of the history changes and Ollama's cache misses.
- A long German answer (1,172 tokens) came at 81 tok/s, the draft helping
  less than in the bench's English answers. Qwen4 mixed languages as it
  does on Ollama (Russian and English words in German text); Gufo's
  sampling defaults are Ollama's (temperature 1, top_k 20, top_p 0.95).
- Both side by side: Gufo 28.8 GB, Ollama's `gemma4:26b` 16.3 GB of GTT;
  54.6 of 60.9 GiB RAM in use, about 6 GB left (the embeddings model on
  top gets tight).
- Reports: `~/VisualAgentForge/bench/2027-01-01_213927.md`, `…_214153.md`, `…_214256.md`, `…_225939.md`, `…_231416.md`, `…_235313.md`, `2027-01-02_003638.md`, `…_004125.md`, `…_004432.md`, `…_110611.md`, `…_113801.md`, `…_114257.md`, `…_114926.md`, `…_122932.md`, `…_123503.md`, `…_123914.md`, `…_124442.md`, `…_124827.md`, `…_125352.md`, `…_130033.md`, `…_131358.md`, `…_134858.md`, `…_135210.md`, `…_141802.md`, `…_142135.md`, `…_142459.md`, `…_142831.md` (not committed here; twelve of them in the blog's evidence, above).

### The NPU through the VAF Router: FastFlowLM (2027-01-01)

The NPU: Gemma 4 E4B on FastFlowLM (`kind = "flm"`, `flm serve` restarted
before for a cold start) against the same model on Ollama's GPU:

| Gemma 4 E4B | FastFlowLM, NPU (`gemma4-mtp:e4b`) | Ollama, GPU (`gemma4:e4b`, Q4_K_M) |
|---|---|---|
| Reading, new tokens per call | 885–1,242 tok/s | 2,046–2,565 tok/s |
| Writing | 10.1–10.6 tok/s | 94–108 tok/s |
| Prompt 1 (cold) | 45.4 s (3.3 s loading) | **13.3 s** (3.2 s) |
| Prompt 2 | 24.0 s | **14.2 s** |
| Tool calls and answers | ✔ 2/2, ✔ warmest city | ✔ 2/2, ✔ warmest city |

- The NPU reads at about half and writes at about a tenth of the GPU's
  pace: not for Trico or the builders, but for small work beside them (it
  computes apart from the GPU, at low power). Whether it slows a model on
  the GPU at the same time is not measured yet.
- Its cache works (later calls read only their new tokens). A first bench
  without restarting `flm serve` found the prompt's start still cached from
  a chat before (9,395 tok/s "all read") and then flagged the later calls
  as read again: a false alarm of the bench; the router cannot unload a
  FastFlowLM model it does not run.
- In a chat Gemma 4 E4B on the NPU called the calculator with "Friday" and
  checked the time twice: a turn of 14.5 s for the weekday.

Qwen4 35B-A3B on the NPU (2027-01-02): FastFlowLM's `qwen4-dflash2:35b-a3b`
(on the NPU by `vaf router --check`, context 131,072) against the local
Gufo's `qwen4-35b-a3b-q4` on the GPU:

| Qwen4 35B-A3B | FastFlowLM, NPU | Local Gufo, GPU |
|---|---|---|
| Reading, new tokens per call | 757–813 tok/s | 3,024–3,110 tok/s |
| Writing | 17–24 tok/s | **145 tok/s** |
| Prompt 1 (cold) | 82.8 s (10.5 s loading) | **21.4 s** (9.6 s) |
| Prompt 2 | 84.6 s | **11.5 s** |
| Tool calls and answers | ✔ 2/2, ✔ warmest city | ✔ 2/2, ✔ warmest city |

- On the NPU the 35B MoE writes about twice as fast as Gemma 4 E4B there
  (10 tok/s): 3B active per token, and DFlash's drafts. Against Gufo on the
  GPU it reads at a quarter and writes at a sixth to an eighth of the pace.
- FastFlowLM read the whole session again at the start of prompt 2 (13,153
  tokens in 8.2 s, Gufo 0.1 s): within a turn its cache worked, between
  turns not in this run. Measured again the next morning it did (12,902
  tokens in 1.1 s, below); why not the first time is not known (its docs
  name prefix slots).
- Set `family = "qwen35"` in the router's file, as for the Gufo one.

A small model on the NPU (2027-01-02): FastFlowLM's `qwen3.5-dflash2:9b` (on
the NPU, context 32,768) against Gemma 4 E4B on Ollama's GPU:

| Small models | Qwen3.5 9B, FastFlowLM, NPU | Gemma 4 E4B, Ollama, GPU |
|---|---|---|
| Reading, new tokens per call | **1,911–1,916 tok/s** | 2,015–2,358 tok/s |
| Writing | 8.7–12.6 tok/s | 93–102 tok/s |
| Prompt 1 (cold) | 55.3 s (6.5 s loading) | **17.9 s** (6.0 s) |
| Prompt 2 | 88.8 s | **19.5 s** |
| Tool calls and answers | ✔ 2/2, ✔ warmest city | ✔ 2/2, ✔ warmest city |

- On the NPU it reads nearly as fast as the GPU does Gemma E4B, twice what
  Gemma E4B reached on FastFlowLM; writing stays the bottleneck (714 tokens,
  mostly thinking, took 82 s in prompt 2).
- So it suits work that reads much and writes little, such as decision
  steps without thinking (20–30 tokens: about 2–3 s of writing), not Trico.
  Not tried yet as `VAF_DECISION_MODEL`.
- The first call of prompt 2 read 12,769 tokens in 2.8 s, about 6.7 s if all
  had been read: part of the session came from the cache, not all of it.
- Set `family = "qwen35"` in the router's file.

The same model on the NPU and the GPU (2027-01-02): FastFlowLM's
`gemma4-it:26b-a4b` (Q4_K with unsloth's importance matrix, FastFlowLM's
own quantization from BF16, 16.9 GB plus 1.3 GB vision; by its model card
96.0% the same first token as BF16) against Ollama's `gemma4:26b`
(Q4_K_M), the default model:

| Gemma 4 26B-A4B | FastFlowLM, NPU | Ollama, GPU |
|---|---|---|
| Reading, new tokens per call | 1,105–1,234 tok/s | 1,056–1,421 tok/s |
| Writing | 15.5–15.9 tok/s | **68–78 tok/s** |
| Prompt 1 (cold) | 44.4 s (14.2 s loading) | **33.5 s** (15.9 s) |
| Prompt 2 | **20.8 s** (246 tokens written) | 26.9 s (1,128 tokens, one tool call more) |
| Tool calls and answers | ✔ 2/2, ✔ warmest city | ✔ 2/2, ✔ warmest city |

- It reads as fast on the NPU as on the GPU and writes at a fifth of the
  pace: the 26B MoE with about 3.8B active per token writes faster on the
  NPU than Gemma 4 E4B there (10 tok/s). FastFlowLM's model card has
  14.3–17.6 tok/s writing and 1,242–1,631 tok/s reading (Ryzen AI Max+ 395,
  `flm bench`, 1k–32k context), the writing as measured here, the reading
  here about a fifth lower (new tokens of an agent's turn, not `flm bench`).
- Prompt 2 was faster on the NPU, but not the same work: Ollama's Gemma
  wrote four times as many tokens and called one tool more.
- FastFlowLM kept its cache between the turns here (12,331 tokens in
  0.6 s), unlike Qwen4 above.
- The model lies in the normal RAM, not in the GPU's GTT (FastFlowLM's own
  view: VRAM 0.5, GTT 0.5, RAM 24.7 GiB used; peak 19.8 GB by its model
  card). It is the same LPDDR5X as the GPU's: the NPU takes no compute from
  the GPU, but its memory bandwidth. Rough count for writing: about 2 GB of
  weights per token, about 36 GB/s on the NPU at 15.7 tok/s against
  180 GB/s on the GPU at 78 tok/s, of some 256 GB/s in theory. So the GPU
  would write somewhat slower beside it: measured with `--together`, below.
- So it suits agents that read much and write little, at the default
  model's quality, in the background or at night: `source_rater` (four short
  fields per page, about 9 s for a page of 5,000 tokens), perhaps
  `text_summarizer`. Not tried yet in a flow.

Qwen4 on the NPU with less memory (2027-01-02): FastFlowLM's
`qwen4-lowmem:35b-a3b` against `qwen4-dflash2:35b-a3b` (both context 32,768):

| Qwen4 35B-A3B, FastFlowLM, NPU | lowmem | DFlash2 |
|---|---|---|
| RAM (FastFlowLM's view) | **14.7 GiB** | 30.4 GiB |
| Loading | **3.3 s** | 12.2 s |
| Reading, new tokens per call | 263–279 tok/s | **746–791 tok/s** |
| Writing | 13.9–14.0 tok/s | **21.7–25.3 tok/s** |
| Prompt 1 (cold) | 115.5 s | **96.7 s** |
| Prompt 2 | 86.0 s | **31.7 s** |
| Tool calls and answers | ✔ 2/2, ✔ warmest city | ✔ 2/2, ✔ warmest city |

- What the low-memory variant is (FastFlowLM's notes on its new models):
  the routed experts run on the CPU, read from disk through the file
  cache, in IQ3_XXS (GSQ-RCO from ISTA-DASLab, about 3.25 bits per
  weight); everything else on the NPU, with the same weights as
  `qwen4:35b-a3b`. The NPU pins 4.0 GB instead of 22.2 GB; full speed
  with 16 GB free, slower with 10–12 GB. Its notes on a Ryzen AI MAX+
  PRO 395: writing 15.3 tok/s at 2k and 14.3 at 32k (about as
  `qwen4:35b-a3b`), reading 373 and 344 tok/s (about half). The experts
  use all CPU cores: that was the loud fans.
- Here the variant wrote as in those notes (14 tok/s); the comparison
  model wrote faster because of its DFlash2 drafter, not the memory.
  FastFlowLM's notes on `qwen4-dflash2:35b-a3b`: the same model with
  RadixArk's DFlash 2 draft (about 0.5B, on the CPU, 0.5 GB more memory),
  which guesses 7 tokens that the NPU checks in one pass; 1.6× in open
  chat, 1.9× for code, 3.0–3.7× for math (thinking on), and normal
  decoding where the draft does not help (`FLM_DFLASH_GUARD=0` turns
  that off, `FLM_DISABLE_SPECULATION=1` decodes without the draft). The
  tool turns here: 22–25 against 14 tok/s, 1.6–1.8×.
  It read at about three quarters of the notes' pace, probably because
  the Max 385 has 8 CPU cores and the 395 16 (not measured).
- So it suits a computer with little RAM, or a large model on the GPU
  beside it; with the memory, the normal variant.
- The normal one read and wrote as the night before (757–813 and
  17–24 tok/s), and this time its cache held between the turns.
- Both showed the route's name as family: set `family = "qwen35"` in the
  router's file.

### The NPU beside the GPU: two models at once (2027-01-02)

Both at once (2027-01-02, `vaf bench … --together`): two models, each in
its own session, given the same prompts at the same time, against each
alone. Writing: tokens per second over both prompts; reading: the first
call, which reads the whole prompt.

Loaded one after the other before the prompts started (as `--together`
does now), each run's change:

| Together against alone | First model writing | Second model writing | First reading | Second reading |
|---|---|---|---|---|
| `qwen4-gufo` (GPU) + `gemma4-26b-flm` (NPU), three runs | −12%, +4%, −21% (122–147 → 116–130 tok/s) | −5%, −8%, −7% | −8%, −8%, −16% | −22%, −21%, −22% |
| `qwen4:latest` (Ollama, GPU) + `gemma4-26b-flm` (NPU), two runs | +7%, −8% | −18%, −9% | −5%, −7% | −17%, −17% |
| `gemma4:26b` (Ollama, GPU) + `gemma4-26b-flm` (NPU), two runs | −9%, −9% (73 → 66–67 tok/s) | −13%, −7% | −4%, −4% | −21%, −18% |
| `qwen4-gufo` + `gemma4:26b` (Ollama), both on the GPU, two runs | −60%, −48% | −29%, −26% | −48%, −53% | −33%, −34% |
| `qwen4:latest` + `gemma4:26b`, both on Ollama's GPU, two runs | −43%, −53% | −42%, −37% | −44%, −44% | −32%, −34% |

Averaged over these runs:

| Together against alone | GPU model writing | Other model writing | GPU reading | Other reading |
|---|---|---|---|---|
| GPU + NPU (7 runs) | −7% (+7 to −21%) | NPU −10% (−5 to −18%) | −7% (−4 to −16%) | NPU −20% (−17 to −22%) |
| GPU + GPU (4 runs) | first −51%, second −34%: −42% | – | −40% (−32 to −53%) | – |

The same GPU model beside the NPU and beside a second GPU model: Gemma 4
26B on Ollama −9% (four runs, −9 to −10%, the two loaded at once below
counted) against −34%; Qwen4 on Gufo −10% against −54%; Qwen4 on Ollama
±0% (+7 and −8%) against −48%.

Loaded at the same moment (the runs before that change):

| Together against alone | GPU writing | NPU writing | GPU reading | NPU reading |
|---|---|---|---|---|
| `gemma4:26b` (GPU) + `gemma4-26b-flm` (NPU), two runs | −9%, −10% (72–75 → 66–68 tok/s) | −1%, −2% | −7%, −5% | −41%, −42% |
| `qwen4-gufo` (GPU) + `gemma4-26b-flm` (NPU) | −13% (143.6 → 124.9) | +1% | −6% | −34% |
| `qwen4-gufo` + `gemma4:12b`, both on the GPU | −65% (142.6 → 50.1), −22% (52.2 → 40.7) | – | −24%, −1% | – |
| `qwen4-gufo` + `gemma4:26b`, both on the GPU | −54% (141.4 → 65.6), −23% (73.6 → 57.0) | – | −55%, −36% | – |

- Beside the NPU the GPU model writes about 7% slower on average, the NPU
  model about 10%: they share the memory's bandwidth, not the compute.
  Qwen4's change spreads most (+7 to −21%): with a drafter its pace
  depends on the text, and it spreads alone as well (Gufo 122 to 147
  tok/s in seven runs of the day); Gemma 4 26B without a drafter lost
  9 to 10% in all four runs. The faster writer loses more (Qwen4 at
  143 tok/s needs more bandwidth than Gemma at 72), about as the rough
  count above says (36 and 180 GB/s near what the bus gives in practice).
- Two models on the GPU share its compute as well: 22 to 65% lost, 42%
  on average over the runs loaded one after the other. Qwen4
  on Gufo lost most every time; Gemma's long reading phases may have held
  the GPU while Qwen4 wrote in the gaps, not measured.
- The NPU's first reading: −34 to −42% while the GPU model loaded at the
  same moment, −17 to −22% with the models loaded one after the other.
  So part of it was the loading beside (copying weights weighs most on the
  memory), part is reading beside the GPU's work. In prompt 2 the NPU
  read about as alone.
- `*Beside the others*` in the reports tells how long each ran beside the
  other: a model that finished early left the other alone for the rest
  (Gemma beside Qwen4 on Gufo, −29% over 60% of its run; in prompt 1,
  all of it beside, 40.7 against 79.2 tok/s).
- The Gufo and Ollama rows are not a runtime comparison: the same Qwen4
  35B-A3B (Ollama shows 56.4B, probably counting the engram table Gufo
  keeps in a second file; 37 and 38 GB on disk), but different
  quantizations (Gufo UD-Q4_K_XL with an IQ4_NL table, Ollama Q4_K_M)
  and drafters (DFlash2, Ollama's draft_num_predict 4).
- Not comparable: the totals (the models wrote different amounts
  together) and Ollama's load times (the file often still in the page
  cache).
- Memory: `qwen4-gufo` with `gemma4-26b-flm` used 56.6 of 60.9 GiB RAM
  (29.0 GB GTT); with `gemma4:26b` 55.7 GiB (49.3 GB GTT); with
  `gemma4:12b` 50.4 GiB (40.0 GB GTT). A run with Qwen4 on both FastFlowLM
  (30 GiB) and the local Gufo (29 GB) froze the desktop: too much for 64
  GB, and the GPU's memory cannot be swapped out; `earlyoom` at 5% ends
  the largest process before that.
- So an agent on the NPU in the background (a rater, a summarizer) costs
  the chat on the GPU about a tenth of its writing pace and runs at its
  own; a second model on the GPU costs a quarter to two thirds.
- The reports of all runs loaded one after the other, and of Gemma alone
  on NPU and GPU, are in the blog's evidence:
  [benchmarks/strix-halo-npu](https://github.com/apfelmaennchen/vaf-blog/tree/main/benchmarks/strix-halo-npu).

### ROCm against Vulkan (2026-11-06)

The same four models on ROCm (Ollama 0.40.13): right, prefill about as
fast, **writing slower**: `gemma4:26b` 50–53.5 tokens a second (Vulkan
53–60), `gemma4:12b` 31.7–32.4 (41–46), `qwen3.8:27b` 14.8–16.2 (23–24),
`gemma4:31b` 13.9–14.4 (18–20). ROCm also sees less of the shared memory
(32 GB against 47 GB). On this computer: Vulkan.

### Two calls at once: `OLLAMA_NUM_PARALLEL=2` (2026-11-07)

Ollama then loads chat models with two slots, and a loop with
`concurrency: 2` runs two agent calls at once (on Vulkan too, since
November). Short prompts gain a factor of 1.8 (six mails with
`gemma4:12b`: 22.6 s of calls in 12.4 s); pages of 2,000 tokens only 1.15,
and three slots nothing more: reading is the GPU's work and the slots
share it. A slot more costs gemma4 0.6–0.8 GB (its sliding window), other
families more. Embeddings models get one slot anyway; what runs side by
side is another model (`OLLAMA_MAX_LOADED_MODELS`).

### Thinking of earlier turns: kept or left out (2026-11-26)

`include_thinking_history: auto` leaves the thinking of earlier turns out
for gemma4 and keeps it for other models. The second prompt's first call
shows whether that is right:

| Prompt 2, first call | kept | left out |
|---|---|---|
| gemma4:26b | 12,419 tokens · 5.8 s | 12,435 tokens · 5.5 s |
| qwen3.8:27b | 13,207 tokens · **0.5 s** (cache) | 13,037 tokens · 21.0 s (read again) |
| inkling-2-mini | 15,385 tokens · **0.3 s** (cache) | 13,367 tokens · 15.2 s (read again) |

gemma4's template removes the earlier thinking itself; qwen and inkling
keep it, so leaving it out changes the history and it is read again. So
`auto` is right for all three; sending it does no harm where a template
drops it.

### The NPU: FastFlowLM through Lemonade (2026-11-21)

The Ryzen AI Max's NPU (XDNA 2) runs language models through FastFlowLM,
served by AMD's Lemonade (`lemonade backends install flm:npu`, kernel 7.0
with `amdxdna`), which speaks Ollama's API
(`OLLAMA_HOST=http://localhost:13305`).

| `gemma4-it-12b-FLM` (NPU) against `gemma4:12b` (iGPU) | NPU | iGPU |
|---|---|---|
| `vaf bench`, cold / warm | 120.3 / 120.6 s, right | 43–49 / 48–58 s, right |
| Reading | 290–330 tok/s, plus about 1.7 s per call | 1,000–1,500 tok/s |
| Writing | 5.4–6.4 tok/s | 41–46 tok/s |

- Tools work only through Lemonade (FastFlowLM's own Ollama endpoint
  drops them), and without streaming; Lemonade's backend call ends after
  10 minutes. FastFlowLM keeps a prefix cache of its own; Lemonade's
  statistics are unreliable, FastFlowLM's figures are not.
- The NPU's models sit in system memory, beside the iGPU's share: a 12B
  on the NPU and qwen3.8:27b on the iGPU fit side by side.
- For VAF: interactive work belongs on the iGPU. The NPU is a second,
  frugal engine for flows at night or a trigger's short steps, which
  needs a model host per agent or step (on the roadmap).
- Embeddings (`embed-gemma-300m-FLM`) are fast (32 passages in 7.8 s,
  against 9.5 s for `qwen3-embedding:4b` on the iGPU) but useless in
  FastFlowLM v1.0.11: every text lies close to every other, and the
  meaning side put 0 of 68 questions' chunks on place 1. A known regression since v0.9.45 (ROCm/FastFlowLM #661, #732);
  measure again after an update.

## Embeddings models compared (2026-12-10)

`vaf knowledge eval` on the *Raumfahrt* set (7 articles, 575 chunks of
about 260 tokens, 68 questions in German and English, many across the
two), each model with a full rebuild (`reindex --force`), no reranking.
*Meaning* is the vector side alone, the part that depends on the model;
*search* the hybrid search of the Knowledge view.

| Embeddings model | Meaning top 1 | Meaning top 5 | Search top 1 | Search top 5 | MRR |
|---|---|---|---|---|---|
| `qwen3-embedding:4b` (the default) | **37** | **59** | 38 | 57 | **0.69** |
| `qwen3-embedding:0.6b` (*Small*) | 35 | 54 | **39** | 55 | 0.68 |
| `embeddinggemma-2` (740M), no prefixes | 27 | 57 | 31 | **59** | 0.63 |

- **The 0.6b is nearly as good as the 4b** on place 1 and in the search
  as a whole; the 4b finds more within the first five (59 against 54).
- **`embeddinggemma-2` finds, but ranks worse**: within the first five as
  often as the 4b, on place 1 ten fewer. It ran without the prefixes it
  was trained with (`task: search result | query: …` for questions,
  `title: … | text: …` for passages; its Ollama template adds none, and
  VAF sends only Qwen's question prefix so far), which help with the
  order most: a fair measure needs VAF to send them, and a rebuild.
- The models understand different questions: from model to model single
  questions move by ten places and more both ways (Apollo's samples
  1 → 18 → 4).
- A model change needs `vaf knowledge reindex --force`; without it every
  file counts as unchanged and the search stops with "the knowledge
  index was built with …".

## Reranking the knowledge search (2026-11-16)

`vaf knowledge eval` on the *Raumfahrt* set (`tests/data/`: 7 articles,
68 questions, German, English and across both), `qwen3-embedding:4b`,
chunks of 260 tokens, 10 candidates a question:

| Reranker | Place 1 | Top 5 | MRR | Seconds a question |
|---|---|---|---|---|
| none (the hybrid search) | 38 | 58 | 0.69 | – |
| `d3:4b` (`--rerank-decision`) | **54** | **66** | **0.88** | 2.2 |
| `tev1:4b` (decision) | **54** | 65 | 0.86 | 2.0 |
| `nimble` (decision) | 53 | 65 | 0.86 | 4.7 |
| `d3:2b` (decision) | 51 | 65 | 0.85 | 0.9 |
| `B-A-M-N/Qwen3-Reranker-4B` | 49 | 65 | 0.83 | 2.4 |
| `gemma4:e2b` (four runs) | 46–47 | 64 | 0.78–0.79 | 1.5 cold, 0.5 warm |
| `B-A-M-N/qwen3-reranker-0.6b-fp16` | 45 | 65 | 0.79 | 0.6 |
| `phi4-mini:3.8b` | 44 | 65 | 0.78 | 2.1 |
| `tev1:0.8b` (decision) | 42 | 63 | 0.75 | 0.5 |
| `lfm3:1.7b` | 41 | 61 | 0.73 | 1.0 |
| `llama3.2:3b` | 38 | 63 | 0.71 | 1.4 |
| `saihantaki/bge-reranker-v2-gemma:q4_k_m` | 37 | 56 | 0.67 | 1.0 |

- **A System One model (`decision`) beats every dedicated reranker**: it
  judges all ten candidates in one call. `d3:2b` beats Qwen3-Reranker 4B
  at a third of its time.
- **Without one, `gemma4:e2b`** (`VAF_RERANKER_MODEL`): as good as the
  small Qwen3-Reranker, as fast once loaded, and pulled anyway.
- The bge result says nothing about that model: VAF sent it
  Qwen3-Reranker's prompt format. A cloud model cannot rerank (no
  log-probabilities). Two questions stayed outside the ten candidates for
  all: what the search does not bring, no reranker finds.

**In decision steps it turns round** (*Arbeitszeugnis – Testsatz
messen*, 201 graded sentences, six grades):

| Decision model | Exact | Within one grade | Confidence 0.9 or more | Run |
|---|---|---|---|---|
| `nimble-v3:9b` | **63 %** | 92 % | **79 sentences, 94 % right** | 121 s |
| `nimble` | **63 %** | 92 % | **70 sentences, 86 % right** | 117 s |
| `d3:9b` | 57 % | 96 % | none (5 above 0.7) | 90 s |
| `clef-flash:9b` | 53 % | 92 % | none; 0.7–0.9: 48 sentences, 92 % right | 114 s |
| `d3:4b` | 55 % | **97 %** | none (4 above 0.7) | 64 s |
| `d3:2b` | 48 % | 92 % | 1 | 36 s |
| `tev1:4b` | 45 % | 81 % | 34 sentences, 94 % right | 72 s |

The d3 models rarely miss by more than a grade but are almost never sure,
so a threshold ("go on alone when sure") sends nearly everything to the
agent; `tev1:4b` grades too well. `nimble`'s confidence means something
(86 % right at 0.9 or more), so **`nimble` stays the default**;
`nimble-v3:9b` separates more sharply (94 %, 79 sentences alone at 0.9)
but is licensed CC BY-NC 4.0, non-commercial only. `clef-flash:9b` works
with a threshold of 0.7.
