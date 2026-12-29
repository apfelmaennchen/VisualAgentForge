"""
Visual Agent Forge - Agent Execution Router & Worker
=====================================================
Provides the core ReAct (Reason & Act) orchestrator for handling iterative model
reasoning, tool invocation loops, reasoning trace sanitization, and structured JSON
output formatting via Ollama integration.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Under Review
AI Provenance:  AI-Assisted (Refactored, documented, and verified manually)
"""

import copy
import json
import re
import time
from collections.abc import Generator
from typing import Any

import ollama
from pydantic import BaseModel

from visual_agent_forge.backend.forge.ollama_agent import lost_output, model_output_errors
from visual_agent_forge.backend.forge.ollama_agent.history_to_ollama_messages import (
    history_to_ollama_messages,
)
from visual_agent_forge.backend.forge.ollama_agent.phase_telemetry import (
    AgentTurnTelemetry,
    PhaseTelemetry,
    PhaseType,
    StreamEvent,
)
from visual_agent_forge.backend.forge.ollama_agent.think_tag_filter import (
    ThinkTagFilter,
)
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.tools import ToolExecutor, ToolResult

# Starts with "[SYSTEM ANNOUNCEMENT:" so it is kept out of the saved history
BUDGET_ANNOUNCEMENT = (
    "[SYSTEM ANNOUNCEMENT: No more tool calls are possible in this answer; the tool budget is used up. "
    "Do not plan or announce further tool calls. Answer the user's request now, using only the results "
    "above. If something is still missing, say what it is and that the user can ask again to continue.]"
)
# Sent after the tool loop when the task wants JSON (output_schema or
# "json"): the conversation goes on with this request, so the model sees its
# answer and every tool result; kept out of the saved history like the above
FORMAT_REQUEST = (
    "[SYSTEM ANNOUNCEMENT: Now give the result as JSON in the required format, from everything "
    "above: your answer and the tool results. No tool calls, no text around the JSON.]"
)
# Rounds in a row that only repeated the previous call before the turn is
# wrapped up: the model is stuck, more rounds only burn the budget
MAX_REPEAT_ROUNDS = 2


def limit_notice(rounds: int, repeated: bool) -> str:
    if repeated:
        return (f"The agent repeated the same tool call and was stopped after {rounds} tool rounds; "
                "it answered with what it had.")
    return (f"Tool limit reached: {rounds} tool rounds (max_tool_turns). The agent answered with what "
            "it had; raise max_tool_turns in the agent if it needs more.")


def empty_answer_text(rounds: int) -> str:
    return (f"(No answer: the tool limit was reached after {rounds} tool rounds before the agent "
            "had a result.)")


def context_full_text(num_ctx: int | None) -> str:
    size = f"num_ctx {num_ctx:,} tokens" if num_ctx else "the agent's num_ctx"
    return (f"(No answer: the context was full ({size}) before the agent answered: the conversation, "
            "the tool results and its thinking used it up. Start a new session, or give the agent a "
            "larger num_ctx.)")


def context_full_notice(num_ctx: int | None) -> str:
    size = f" ({num_ctx:,} tokens)" if num_ctx else ""
    return (f"The answer stopped at the end of the context{size}: it may be cut off. A new session, or a "
            "larger num_ctx for the agent, gives it room.")


class ReActOrchestrator:
    """
    Reason & Act (ReAct) Orchestrator for managing iterative model reasoning, tool execution
    loops, and optional structured JSON output generation using Ollama.

    Handles streaming responses, system instruction injections, model reasoning trace
    filtering, tool contexts, and multi-phase execution telemetry tracking.
    """

    def __init__(
        self,
        model: str,
        system_instructions: str | None = None,
        host: str | None = None,
        max_tool_turns: int = 8,
        options: dict[str, Any] | None = None,
        tool_executor: ToolExecutor | None = None,
        response_format: dict[str, Any] | type[BaseModel] | None = None,
        tool_context: dict[str, Any] | None = None,
        include_thinking_history: bool = False,
        thinking_history_note: str = "",
        job_id: str | None = None,
        agent_id: str | None = None,
        task_id: str | None = None,
        flow_id: str | None = None,
    ):
        """
        Initializes the ReActOrchestrator instance.

        :param model: Name of the Ollama model to invoke.
        :param system_instructions: Optional system prompt instructions to guide model persona and behavior.
        :param host: Optional custom Ollama API base endpoint host URL.
        :param max_tool_turns: Maximum allowed iterations for the tool execution loop per turn.
        :param options: Generation parameters (e.g., temperature, num_ctx, think).
        :param tool_executor: Registry/executor instance providing available executable tools and schemas.
        :param response_format: Desired JSON Schema or Pydantic BaseModel class for structured output.
        :param tool_context: Context payload passed to tool execution calls (e.g., auth tokens, session state).
        :param include_thinking_history: Whether to preserve thinking/reasoning blocks in persistent message history.
        :param thinking_history_note: How that was decided ("left out (auto: gemma4 family)"), for the telemetry.
        """
        self.model = model
        self.system_instructions = system_instructions or ""
        self.max_tool_turns = max_tool_turns
        self.options = options or {}
        self.client = ollama.Client(host=host) if host else ollama.Client()
        self.tool_executor = tool_executor
        self.tool_context = tool_context or {}
        self.raw_response_format = response_format
        self.include_thinking_history = include_thinking_history
        self.thinking_history_note = thinking_history_note

        # Who runs the turn, for the telemetry
        self.job_id = job_id
        self.agent_id = agent_id
        self.task_id = task_id
        self.flow_id = flow_id

        # Convert Pydantic BaseModel to JSON Schema if provided as a class type
        if isinstance(response_format, type) and issubclass(response_format, BaseModel):
            self.response_format = response_format.model_json_schema()
        else:
            self.response_format = response_format

    @staticmethod
    def _sanitize_json_output(content: str) -> str:
        """
        Strips Markdown code fence blocks (e.g. ```json ... ```) from raw strings using regex.

        :param content: Raw content string returned by the model.
        :return: Sanitized string ready for JSON parsing.
        """
        clean = content.strip()
        clean = re.sub(r"^```(?:json)?\s*", "", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\s*```$", "", clean)
        return clean.strip()

    @staticmethod
    def _sanitize_message_history(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """
        Removes internal thinking blocks and attributes from historical message payloads.
        Handles <think> tags, unclosed tags, and channel tokens.
        """
        sanitized = []
        for msg in messages:
            msg_copy = copy.deepcopy(msg)

            # Remove top-level reasoning keys
            msg_copy.pop("thinking", None)
            msg_copy.pop("reasoning_content", None)

            if isinstance(msg_copy.get("content"), str):
                content = msg_copy["content"]
                # 1. Strip complete <think>...</think> blocks
                content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL)
                # 2. Handle unclosed trailing <think> tags if present
                content = re.sub(r"<think>.*$", "", content, flags=re.DOTALL)
                # 3. Handle Gemma-style channel tokens if leaked into text content
                content = re.sub(r"<\|channel\|>thought.*?<\|channel\|>text", "", content, flags=re.DOTALL)

                msg_copy["content"] = content.strip()

            sanitized.append(msg_copy)
        return sanitized

    def _answer_as_json(
            self,
            conversation: list[dict[str, Any]],
            active_options: dict[str, Any],
    ) -> tuple[str, PhaseTelemetry]:
        """The JSON answer after a tool loop: the same conversation (the
        agent's prompt, the tool results, the model's answer) with
        FORMAT_REQUEST, constrained by `format`, without thinking (the
        thinking is done; it only has to be written down) and without tools.
        The same context as before, so Ollama reuses its cache."""
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": [*conversation, {"role": "user", "content": FORMAT_REQUEST}],
            "format": self.response_format,
            "stream": False,
            "options": active_options,
            "think": False,
        }
        start = time.perf_counter()
        response = self.client.chat(**kwargs)
        duration = time.perf_counter() - start

        data = response.model_dump() if hasattr(response, "model_dump") else dict(response)
        content = self._sanitize_json_output(data.get("message", {}).get("content", "") or "")
        telemetry = PhaseTelemetry.from_ollama_chunk(
            phase_type=PhaseType.AGENT_REASONING,
            name="Answer as JSON",
            chunk_dict=data,
            wall_duration=duration,
            ttft_wall=0.0
        )
        return content, telemetry

    def run_turn_stream(
            self,
            turn_index: int,
            messages: list[dict[str, Any]],
    ) -> Generator[StreamEvent, None, tuple[list[dict[str, Any]], AgentTurnTelemetry]]:
        """
        Executes a single multi-turn agent interaction in streaming mode.

        Orchestrates model thinking streams and the tool loop. A JSON answer
        (response_format) comes from the same call when the agent has no
        tools, else from one more call with FORMAT_REQUEST after the loop.

        :param turn_index: Current turn index in the multi-turn session.
        :param messages: Full incoming conversation message history.
        :yield: StreamEvent objects containing text deltas, thinking steps, and tool execution progress.
        :return: Tuple of (the turn's history without system messages, turn_telemetry).
        """
        turn_telemetry = AgentTurnTelemetry(
            turn_index=turn_index,
            context_limit=self.options.get("num_ctx", 0),  # 0: Ollama's default (VAF does not know it)
            job_id=self.job_id,
            agent_id=self.agent_id,
            task_id=self.task_id,
            flow_id=self.flow_id,
            model=self.model,
            thinking_history=self.thinking_history_note or None,
        )

        # 1. Convert incoming UI step history into native Ollama chat messages
        converted_messages = history_to_ollama_messages(messages, include_thinking=self.include_thinking_history)

        # 2. Filter out previous/legacy system prompts from input message history
        working_messages = [m for m in converted_messages if m.get("role") != "system"]

        active_tools_schemas = (
            self.tool_executor.schemas
            if (self.tool_executor and self.tool_executor.schemas)
            else None
        )

        # `think` is a parameter of its own (below); in options Ollama would
        # warn about an unknown option on every call
        active_options = {key: value for key, value in self.options.items() if key != "think"}
        # max_tool_turns: 0 = an agent that only answers
        offered_tools = active_tools_schemas if self.max_tool_turns > 0 else None
        # Without tools there is no loop to finish: the one call answers in
        # the format right away
        json_in_loop = bool(self.response_format) and not offered_tools

        # 3. Prepend configured system instructions to the working context
        if self.system_instructions:
            working_messages.insert(0, {"role": "system", "content": self.system_instructions})

        loop_count = 0
        tool_rounds = 0  # rounds in which tools ran
        repeat_rounds = 0  # rounds in a row that only repeated the previous call
        last_call: tuple[str, str] | None = None
        wrap_up = False  # the next step answers without tools
        output_retries = 0  # answers in a row Ollama stopped for a mistake of the answer
        tool_names = [str(schema.get("function", {}).get("name", "")) for schema in active_tools_schemas or []]

        # =========================================================================
        # PHASE 1: REASONING & TOOL EXECUTION LOOP
        # max_tool_turns counts the rounds with tool calls (the answering step
        # used to be one of them, so max_tool_turns: 1 allowed no tool at
        # all). Only if the model asks for tools once more after the last
        # round is the limit reached: the user is told, and a final step
        # without tools makes the model answer.
        # =========================================================================
        while True:
            loop_count += 1
            detected_tool_calls = []
            is_final_budget_turn = wrap_up
            phase_name = f"Reasoning Step {loop_count} (tool rounds {tool_rounds}/{self.max_tool_turns})"

            current_text_chunks: list[str] = []
            current_thinking_chunks: list[str] = []

            phase_start = time.perf_counter()
            first_token_time: float | None = None

            if is_final_budget_turn:
                working_messages.append({"role": "user", "content": BUDGET_ANNOUNCEMENT})
                active_tools = None
            else:
                active_tools = offered_tools

            # ALWAYS pass working_messages intact during intermediate tool turns.
            # Thinking MUST be preserved mid-loop for Gemma 4 / Qwen 3.6 tool execution.
            chat_kwargs: dict[str, Any] = {
                "model": self.model,
                "messages": working_messages,
                "tools": active_tools,
                "stream": True,
                "options": active_options,
            }

            if json_in_loop:
                chat_kwargs["format"] = self.response_format
            if "think" in self.options:
                chat_kwargs["think"] = self.options["think"]
            if is_final_budget_turn:
                # No thinking for the answer after the limit: thinking models
                # (qwen3) used it to plan the next tool call instead of answering
                chat_kwargs["think"] = False

            stream = self.client.chat(**chat_kwargs)
            think_filter = ThinkTagFilter()
            final_reasoning_telemetry: PhaseTelemetry | None = None
            output_error: tuple[str, str] | None = None  # (Ollama's error, the note to the model)

            try:
                for chunk in stream:
                    chunk_dict = chunk if isinstance(chunk, dict) else chunk.model_dump()
                    msg = chunk_dict.get("message", {})

                    content_delta = msg.get("content", "") or ""
                    thinking_delta = msg.get("thinking", "") or msg.get("reasoning_content", "") or ""
                    tool_calls_chunk = msg.get("tool_calls", [])

                    # Track Time to First Token (TTFT)
                    if (content_delta or thinking_delta or tool_calls_chunk) and first_token_time is None:
                        first_token_time = time.perf_counter()

                    # Stream native thinking attributes from reasoning models
                    if thinking_delta:
                        current_thinking_chunks.append(thinking_delta)
                        yield StreamEvent(phase_type=PhaseType.AGENT_REASONING, thinking_delta=thinking_delta)

                    # Process content delta and parse inline <think> tags if present
                    if content_delta:
                        parsed = think_filter.process_chunk(content_delta)
                        if parsed.thinking_delta:
                            current_thinking_chunks.append(parsed.thinking_delta)
                            yield StreamEvent(phase_type=PhaseType.AGENT_REASONING,
                                              thinking_delta=parsed.thinking_delta)

                        if parsed.text_delta:
                            current_text_chunks.append(parsed.text_delta)
                            # A JSON answer is shown once, cleaned, at the end
                            if not self.response_format:
                                yield StreamEvent(phase_type=PhaseType.AGENT_REASONING, content_delta=parsed.text_delta)

                    # Collect requested tool calls if budget turn limit is not reached
                    if tool_calls_chunk and not is_final_budget_turn:
                        detected_tool_calls.extend(tool_calls_chunk)

                    # Capture performance metrics when streaming completes
                    if chunk_dict.get("done", False):
                        wall_dur = time.perf_counter() - phase_start
                        ttft = (first_token_time - phase_start) if first_token_time else 0.0

                        final_reasoning_telemetry = PhaseTelemetry.from_ollama_chunk(
                            phase_type=PhaseType.AGENT_REASONING,
                            name=phase_name,
                            chunk_dict=chunk_dict,
                            wall_duration=wall_dur,
                            ttft_wall=ttft
                        )

                # Flush any remaining buffer tokens inside the think tag parser
                flushed = think_filter.flush()
                if flushed.thinking_delta:
                    current_thinking_chunks.append(flushed.thinking_delta)
                    yield StreamEvent(phase_type=PhaseType.AGENT_REASONING, thinking_delta=flushed.thinking_delta)

                if flushed.text_delta:
                    current_text_chunks.append(flushed.text_delta)
                    if not self.response_format:
                        yield StreamEvent(phase_type=PhaseType.AGENT_REASONING, content_delta=flushed.text_delta)

            except ollama.ResponseError as err:
                # Ollama stops an answer it cannot read (an invented tool, no
                # JSON in the arguments, a loop of repeats): a mistake of this
                # answer, which ended the whole turn before (2026-12-21)
                note = model_output_errors.note_for_model(str(err.error), tool_names)
                if note is None or output_retries >= model_output_errors.MAX_OUTPUT_RETRIES:
                    raise
                output_retries += 1
                output_error = (str(err.error), note)
            finally:
                if hasattr(stream, "close"):
                    stream.close()

            # Fallback telemetry calculation if model didn't send 'done' flag
            if final_reasoning_telemetry is None:
                wall_dur = time.perf_counter() - phase_start
                ttft = (first_token_time - phase_start) if first_token_time else 0.0

                final_reasoning_telemetry = PhaseTelemetry(
                    phase_type=PhaseType.AGENT_REASONING,
                    name=phase_name,
                    wall_duration=wall_dur,
                    ttft_wall=ttft
                )

            turn_telemetry.phases.append(final_reasoning_telemetry)
            yield StreamEvent(phase_type=PhaseType.AGENT_REASONING, phase_completed=final_reasoning_telemetry)

            if output_error is not None:
                # The answer is dropped; the model is told and answers again
                # (the note is kept out of the saved history like the others)
                yield StreamEvent(phase_type=PhaseType.AGENT_REASONING,
                                  notice=model_output_errors.notice(output_error[0], output_retries),
                                  retract="".join(current_text_chunks))
                working_messages.append({"role": "user", "content": output_error[1]})
                continue
            output_retries = 0

            current_text = "".join(current_text_chunks)
            current_thinking = "".join(current_thinking_chunks)

            # Ollama stops a call at num_ctx (done_reason "length"): without
            # this the chat showed the telemetry and no answer, and nobody said why
            num_ctx = self.options.get("num_ctx") if isinstance(self.options.get("num_ctx"), int) else None
            context_full = final_reasoning_telemetry.done_reason == "length" or bool(
                num_ctx and final_reasoning_telemetry.prompt_tokens + final_reasoning_telemetry.eval_tokens >= num_ctx)
            if context_full and not detected_tool_calls and not self.response_format:
                if not current_text.strip():
                    current_text = context_full_text(num_ctx)
                    yield StreamEvent(phase_type=PhaseType.AGENT_REASONING, content_delta=current_text)
                else:
                    yield StreamEvent(phase_type=PhaseType.AGENT_REASONING, notice=context_full_notice(num_ctx))

            # Tokens written that never arrived: a parser dropped them (see lost_output)
            lost = None if context_full else lost_output.notice(
                final_reasoning_telemetry.eval_tokens, current_text, current_thinking, detected_tool_calls)
            if lost:
                logger.warning(f"Model {self.model}: {lost}")
                yield StreamEvent(phase_type=PhaseType.AGENT_REASONING, notice=lost)

            if is_final_budget_turn and not current_text.strip() and not self.response_format:
                # Some models answer the budget announcement with nothing (or
                # with a tool call they can no longer make): never a blank answer
                current_text = empty_answer_text(tool_rounds)
                yield StreamEvent(phase_type=PhaseType.AGENT_REASONING, content_delta=current_text)

            assistant_msg: dict[str, Any] = {"role": "assistant", "content": current_text}

            if current_thinking:
                assistant_msg["thinking"] = current_thinking

            if detected_tool_calls and not is_final_budget_turn and tool_rounds >= self.max_tool_turns:
                # Budget used up and the model still wants tools: not run
                wrap_up = True
                yield StreamEvent(phase_type=PhaseType.AGENT_REASONING,
                                  notice=limit_notice(tool_rounds, repeated=False))
                continue

            # Execute tool invocations if requested by model
            if detected_tool_calls and not is_final_budget_turn:
                assistant_msg["tool_calls"] = detected_tool_calls
                working_messages.append(assistant_msg)
                tool_rounds += 1
                only_repeats = True

                for call in detected_tool_calls:
                    func_info = call.get("function", {})
                    tool_name = func_info.get("name", "unknown_tool")
                    tool_args = func_info.get("arguments", {})

                    exec_start = time.perf_counter()

                    # The same call as the one just before (same tool, same
                    # arguments): not run again, the model is told so. A call
                    # repeated after another one runs (a list re-read after a
                    # move is legitimate).
                    signature = (tool_name, json.dumps(tool_args, sort_keys=True, default=str))
                    repeated = signature == last_call
                    last_call = signature
                    only_repeats = only_repeats and repeated

                    # Execute the tool via provided ToolExecutor
                    try:
                        if repeated:
                            tool_result = ToolResult.error(
                                f"Not run again: this is the same call of {tool_name} with the same "
                                "arguments as just before; its result is above. Use it, change the "
                                "arguments, or give your answer."
                            )
                        elif self.tool_executor:
                            tool_result = self.tool_executor.execute(
                                tool_name,
                                tool_args,
                                execution_context=self.tool_context
                            )
                        else:
                            tool_result = ToolResult.error("Error: No ToolExecutor provided.")
                    except Exception as e:
                        tool_result = ToolResult.error(f"Tool Execution Error: {str(e)}")

                    exec_wall = time.perf_counter() - exec_start

                    exec_telemetry = PhaseTelemetry(
                        phase_type=PhaseType.TOOL_EXECUTION,
                        name=f"Execute: {tool_name}",
                        wall_duration=exec_wall
                    )
                    turn_telemetry.phases.append(exec_telemetry)

                    # Ollama reads the tool's name from "tool_name" (a "name" is
                    # dropped); templates that show it fail without it (500 "tool
                    # message has no name or call ID")
                    working_messages.append({
                        "role": "tool",
                        "content": str(tool_result),
                        "tool_name": tool_name,
                    })

                    yield StreamEvent(
                        phase_type=PhaseType.TOOL_EXECUTION,
                        tool_call={"name": tool_name, "args": tool_args, "result": tool_result},
                        phase_completed=exec_telemetry,
                    )

                repeat_rounds = repeat_rounds + 1 if only_repeats else 0
                if repeat_rounds >= MAX_REPEAT_ROUNDS:
                    wrap_up = True
                    yield StreamEvent(phase_type=PhaseType.AGENT_REASONING,
                                      notice=limit_notice(tool_rounds, repeated=True))
                # Continue Phase 1 loop with updated tool result messages
                continue

            else:
                # No further tool calls: the answer (a JSON one follows below)
                if not self.response_format:
                    working_messages.append(assistant_msg)
                break

        # =========================================================================
        # JSON ANSWER (response_format)
        # Without tools the loop's one call already answered in the format.
        # After a tool loop the conversation goes on: the model's answer and
        # FORMAT_REQUEST are sent, the JSON replaces them in the history.
        # =========================================================================
        if self.response_format:
            if json_in_loop:
                clean_content, json_telemetry = self._sanitize_json_output(current_text), None
            else:
                clean_content, json_telemetry = self._answer_as_json(
                    [*working_messages, assistant_msg], active_options)
                turn_telemetry.phases.append(json_telemetry)
            working_messages.append({"role": "assistant", "content": clean_content})
            yield StreamEvent(
                phase_type=PhaseType.AGENT_REASONING,
                content_delta=clean_content,
                phase_completed=json_telemetry,
            )

        # =========================================================================
        # STEP 3: RETURN PAYLOAD PREPARATION & INTER-TURN SANITIZATION
        # =========================================================================

        # 1. Filter out internal system announcement messages and legacy system prompts
        cleaned_history = [
            m for m in working_messages
            if m.get("role") != "system" and not (
                    m.get("role") == "user" and
                    isinstance(m.get("content"), str) and
                    m.get("content", "").startswith("[SYSTEM ANNOUNCEMENT:")
            )
        ]

        # 2. Apply inter-turn sanitization if thinking history shouldn't persist to the next user turn
        if not self.include_thinking_history:
            cleaned_history = self._sanitize_message_history(cleaned_history)

        return cleaned_history, turn_telemetry