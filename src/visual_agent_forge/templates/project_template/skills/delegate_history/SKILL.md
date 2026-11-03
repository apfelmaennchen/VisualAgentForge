---
name: delegate_history
description: >-
  Hands summaries of longer stretches of this conversation to the agent
  vaf_session_summarizer. Load it for questions like "what did we talk about
  last week" or "summarize our chats about X".
version: "1.0.0"
tags: [delegation, history]
tools: [run_sub_agent]
agents: [vaf_session_summarizer]
---
# Conversation history: `vaf_session_summarizer`

**When:** a question about many earlier turns: an overview, the decisions
of a week, everything about a topic. For one to three turns use
`session_history_search` / `session_history_read` yourself.

**How:** `run_sub_agent` with `agent: "vaf_session_summarizer"` and the range
(turn numbers, or dates: "since 2026-09-21") plus the focus ("decisions on
the trip", "everything about the offer").

**Back:** a structured summary with turn numbers. Answer from it.
