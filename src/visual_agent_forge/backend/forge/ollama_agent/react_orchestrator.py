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
from typing import Any, Literal, Self

import ollama
from pydantic import BaseModel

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
from visual_agent_forge.backend.forge.tools import ToolExecutor, ToolResult
from visual_agent_forge.backend.schemas.agent_files import OllamaOptionsSchema

# Execution payload return strategies
ReturnMode = Literal["full_context", "history_only", "final_message"]

# Starts with "[SYSTEM ANNOUNCEMENT:" so it is kept out of the saved history
BUDGET_ANNOUNCEMENT = (
    "[SYSTEM ANNOUNCEMENT: No more tool calls are possible in this answer; the tool budget is used up. "
    "Do not plan or announce further tool calls. Answer the user's request now, using only the results "
    "above. If something is still missing, say what it is and that the user can ask again to continue.]"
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

        # Meta Context Speicherung
        self.job_id = job_id
        self.agent_id = agent_id
        self.task_id = task_id
        self.flow_id = flow_id

        # Convert Pydantic BaseModel to JSON Schema if provided as a class type
        if isinstance(response_format, type) and issubclass(response_format, BaseModel):
            self.response_format = response_format.model_json_schema()
        else:
            self.response_format = response_format

    @classmethod
    def with_defaults(
            cls,
            model: str,
            system_instructions: str,
            options: dict[str, Any] | None = None,
            include_thinking_history: bool = False,
            **kwargs
    ) -> Self:
        """
        Factory convenience method for instantiating the orchestrator with pre-validated
        Ollama option schemas.

        :param model: Target model name.
        :param system_instructions: System prompt instructions.
        :param options: Dict of generation parameters to validate against OllamaOptionsSchema.
        :param include_thinking_history: Flag to keep or strip thinking content in history.
        :param kwargs: Additional arguments forwarded to __init__.
        :return: Initialized ReActOrchestrator instance.
        """
        validated_options = OllamaOptionsSchema(**(options or {})).model_dump(exclude_none=True)

        return cls(
            model=model,
            system_instructions=system_instructions,
            options=validated_options,
            include_thinking_history=include_thinking_history,
            **kwargs
        )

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

    def _execute_phase_2_formatting(
            self,
            working_messages: list[dict[str, Any]],
            messages: list[dict[str, Any]],
            active_options: dict[str, Any],
    ) -> tuple[str, PhaseTelemetry]:
        """
        Executes Phase 2 structured JSON output formatting.

        Feeds gathered facts and intermediate results from Phase 1 into a non-thinking,
        single-pass transformation prompt configured with JSON schema constraints.

        :param working_messages: Active message context accumulated during turn processing.
        :param messages: Original conversation history leading into this turn.
        :param active_options: Options passed into the chat request.
        :return: Tuple containing (clean_json_str, telemetry_data).
        """
        last_assistant_draft = working_messages[-1].get("content", "")

        # Fall back to raw tool output if assistant generated no explicit narrative draft
        if not last_assistant_draft.strip():
            tool_contents = [
                m["content"] for m in working_messages if m.get("role") == "tool" and m.get("content")
            ]
            last_assistant_draft = "\n\n".join(tool_contents) if tool_contents else "No extracted data available."

        user_query = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")

        phase2_messages = [
            {
                "role": "system",
                "content": (
                    "You are a strict data transformation forge. "
                    "Convert the provided extracted facts into the requested JSON schema. "
                    "Do not add, hallucinate, or omit any core information."
                )
            },
            {
                "role": "user",
                "content": f"Task: {user_query}\n\nExtracted Facts:\n{last_assistant_draft}"
            }
        ]

        phase2_kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": phase2_messages,
            "format": self.response_format,
            "stream": False,
            "options": active_options,
            "think": False,  # Disable chain-of-thought during final JSON formatting pass
        }

        p2_start = time.perf_counter()
        p2_response = self.client.chat(**phase2_kwargs)
        p2_dur = time.perf_counter() - p2_start

        p2_dict = p2_response.model_dump() if hasattr(p2_response, "model_dump") else dict(p2_response)
        p2_content = p2_dict.get("message", {}).get("content", "") or ""
        clean_content = self._sanitize_json_output(p2_content)

        p2_telemetry = PhaseTelemetry.from_ollama_chunk(
            phase_type=PhaseType.AGENT_REASONING,
            name="Phase 2: JSON Formatting",
            chunk_dict=p2_dict,
            wall_duration=p2_dur,
            ttft_wall=0.0
        )

        return clean_content, p2_telemetry

    def run_turn_stream(
            self,
            turn_index: int,
            messages: list[dict[str, Any]],
            return_mode: ReturnMode = "history_only",
    ) -> Generator[StreamEvent, None, tuple[list[dict[str, Any]] | dict[str, Any], AgentTurnTelemetry]]:
        """
        Executes a single multi-turn agent interaction in streaming mode.

        Orchestrates model thinking streams, tool invocation loops (Phase 1),
        and optional JSON schema formatting (Phase 2).

        :param turn_index: Current turn index in the multi-turn session.
        :param messages: Full incoming conversation message history.
        :param return_mode: Format strategy for final payload return ('full_context', 'history_only', 'final_message').
        :yield: StreamEvent objects containing text deltas, thinking steps, and tool execution progress.
        :return: Tuple of (return_payload, turn_telemetry) upon completion generator return.
        """
        turn_telemetry = AgentTurnTelemetry(
            turn_index=turn_index,
            context_limit=self.options.get("num_ctx", 0),  # 0: Ollama's default (VAF does not know it)
            job_id=self.job_id,
            agent_id=self.agent_id,
            task_id=self.task_id,
            flow_id=self.flow_id,
            model=self.model,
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

        active_options = self.options

        # 3. Prepend configured system instructions to the working context
        if self.system_instructions:
            working_messages.insert(0, {"role": "system", "content": self.system_instructions})

        loop_count = 0
        tool_rounds = 0  # rounds in which tools ran
        repeat_rounds = 0  # rounds in a row that only repeated the previous call
        last_call: tuple[str, str] | None = None
        wrap_up = False  # the next step answers without tools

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
                # max_tool_turns: 0 = an agent that only answers
                active_tools = active_tools_schemas if self.max_tool_turns > 0 else None

            # ALWAYS pass working_messages intact during intermediate tool turns.
            # Thinking MUST be preserved mid-loop for Gemma 4 / Qwen 3.6 tool execution.
            chat_kwargs: dict[str, Any] = {
                "model": self.model,
                "messages": working_messages,
                "tools": active_tools,
                "stream": True,
                "options": active_options,
            }

            if "think" in self.options:
                chat_kwargs["think"] = self.options["think"]
            if is_final_budget_turn:
                # No thinking for the answer after the limit: thinking models
                # (qwen3) used it to plan the next tool call instead of answering
                chat_kwargs["think"] = False

            stream = self.client.chat(**chat_kwargs)
            think_filter = ThinkTagFilter()
            final_reasoning_telemetry: PhaseTelemetry | None = None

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
                            # Suppress streaming standard text if Phase 2 JSON formatting will follow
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

            current_text = "".join(current_text_chunks)
            current_thinking = "".join(current_thinking_chunks)

            if is_final_budget_turn and not current_text.strip() and not self.response_format:
                # Some models answer the budget announcement with nothing (or
                # with a tool call they can no longer make): never a blank answer
                current_text = empty_answer_text(tool_rounds)
                yield StreamEvent(phase_type=PhaseType.AGENT_REASONING, content_delta=current_text)

            assistant_msg: dict[str, Any] = {
                "role": "assistant",
                "content": current_text if not self.response_format else "",
            }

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

                    working_messages.append({
                        "role": "tool",
                        "content": str(tool_result),
                        "name": tool_name,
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
                # No further tool calls detected; complete Phase 1
                if not self.response_format:
                    working_messages.append(assistant_msg)
                break

        # =========================================================================
        # PHASE 2: FINAL FORMATTING (Optional Structured Output Pass)
        # =========================================================================
        if self.response_format:
            clean_content, p2_telemetry = self._execute_phase_2_formatting(
                working_messages=working_messages,
                messages=converted_messages,
                active_options=active_options,
            )

            turn_telemetry.phases.append(p2_telemetry)
            working_messages.append({
                "role": "assistant",
                "content": clean_content
            })

            yield StreamEvent(
                phase_type=PhaseType.AGENT_REASONING,
                content_delta=clean_content,
                phase_completed=p2_telemetry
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

        # 3. Structure return payload according to requested return_mode
        if return_mode == "final_message":
            return_payload = cleaned_history[-1]
        elif return_mode == "history_only":
            return_payload = cleaned_history
        else:  # "full_context"
            if self.include_thinking_history:
                return_payload = working_messages
            else:
                return_payload = self._sanitize_message_history(working_messages)

        return return_payload, turn_telemetry