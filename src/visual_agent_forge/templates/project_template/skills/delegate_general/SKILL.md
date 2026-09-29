---
name: delegate_general
description: >-
  Hands a self-contained part of a bigger job (read one part of a document,
  check one item, research one question) to the general agent default_agent,
  so your own context stays small. Load it when you split work into parts.
version: "1.0.0"
tags: [delegation]
tools: [run_sub_agent]
agents: [default_agent]
---
# One part of a bigger job: `default_agent`

**When:** a job with independent parts, each too big for your own context:
one reading window of a long file, one of several web pages, one question
of a list. Not for work a specialised agent of your skills covers.

**How:** `run_sub_agent` with `agent: "default_agent"` and a prompt that
stands on its own:
- exactly what to read or do (file path and chunk range, URL, question),
- which tools to use for it (e.g. "read with knowledge_fetch_chunks"),
- the form and length of the answer ("5 to 10 points, with chunk numbers").

One part per call; never hand it the whole job.

**Back:** the part's result. Put the parts together yourself, and say which
parts failed.
