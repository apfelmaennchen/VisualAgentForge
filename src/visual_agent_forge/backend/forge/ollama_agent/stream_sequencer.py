from typing import List, Dict, Any, Optional

from visual_agent_forge.backend.forge.tools.tool_executor import ToolResult

class StreamSequencer:
    def __init__(self):
        self.steps: List[Dict[str, Any]] = []
        self._current_thinking: str = ""
        self._current_synthesis: str = ""
        self._thinking_counter: int = 1
        # The model call a tool step belongs to: calls of one round go back to
        # the model as one assistant message (history_to_ollama_messages)
        self._round: int = 0
        # The round the answer text was last written in: text of a later
        # model call (after a tool) starts a new paragraph instead of being
        # glued to the last sentence ("…neckThe analyzer says …")
        self._synthesis_round: int = 0
        self.telemetry: Optional[Any] = None  # telemetry of the current turn

    def set_telemetry(self, telemetry: Any):
        """Stores the telemetry object of the turn."""
        self.telemetry = telemetry

    def consume(self, event) -> List[Dict[str, Any]]:
        """Consumes a single StreamEvent and returns the current step list."""
        if not event:
            return self.steps

        # 1. Accumulate thinking delta
        thinking_delta = getattr(event, "thinking_delta", None)
        if thinking_delta:
            self._current_thinking += thinking_delta

        # 2. Accumulate content / synthesis delta
        content_delta = getattr(event, "content_delta", None)
        if content_delta:
            # Close a pending thinking block before content starts
            self._flush_thinking()
            if self._current_synthesis and self._synthesis_round != self._round:
                self._current_synthesis = self._current_synthesis.rstrip() + "\n\n"
                content_delta = content_delta.lstrip()
            self._synthesis_round = self._round
            self._current_synthesis += content_delta

        # A dropped answer's text (Ollama stopped it): out of the answer again,
        # so a model's loop of repeats is not saved as part of it
        retract = (getattr(event, "retract", "") or "").strip()
        shown = self._current_synthesis.rstrip()
        if retract and shown.endswith(retract):
            # (stripped: a new paragraph's first delta lost its leading blanks)
            self._current_synthesis = shown[: -len(retract)].rstrip()
            if self._current_synthesis:
                self._current_synthesis += "\n\n"

        # A notice for the user (e.g. the tool limit was reached)
        notice = getattr(event, "notice", None)
        if notice:
            self.add_step({"type": "notice", "status": "limit", "content": notice})

        # 3. Handle phase completions
        phase_type = getattr(event, "phase_type", None)
        phase_completed = getattr(event, "phase_completed", None)

        if phase_completed and str(phase_type) in ("PhaseType.AGENT_REASONING", "PhaseType.TOOL_SELECTION"):
            self._flush_thinking()
            self._round += 1

        elif str(phase_type) == "PhaseType.TOOL_EXECUTION":
            self._flush_thinking()
            tool_call = getattr(event, "tool_call", None)
            if tool_call and phase_completed:
                raw_result = tool_call.get("result", "")
                # ToolExecutor / ReActOrchestrator deliver a ToolResult with a
                # structured flag. Plain strings (e.g. from a custom executor)
                # fall back to the soft-error prefix convention.
                if not isinstance(raw_result, ToolResult):
                    raw_result = ToolResult.from_tool_output(raw_result)
                is_error = raw_result.is_error
                tool_result = str(raw_result)
                tool_duration = getattr(phase_completed, "wall_duration", 0.0) or 0.0

                self.steps.append({
                    "type": "tool",
                    "name": tool_call.get("name", "unknown"),
                    "args": tool_call.get("args", {}),
                    "result": tool_result,
                    "duration": tool_duration,
                    "is_error": is_error,
                    "round": self._round,
                })

        return self.get_active_steps()

    def add_step(self, step: Dict[str, Any]) -> Dict[str, Any]:
        """Appends a step produced outside the model stream (e.g. an approval
        request during a tool call), after any thinking still being streamed."""
        self._flush_thinking()
        self.steps.append(step)
        return step

    def _flush_thinking(self):
        """Closes the current thinking block and appends it to the steps."""
        if self._current_thinking.strip():
            self.steps.append({
                "type": "thinking",
                "index": self._thinking_counter,
                "content": self._current_thinking
            })
            self._thinking_counter += 1
            self._current_thinking = ""

    def finalize(self) -> List[Dict[str, Any]]:
        """Called at the end of the stream to flush any pending buffers."""
        self._flush_thinking()
        if self._current_synthesis.strip():
            self.steps.append({
                "type": "content",
                "content": self._current_synthesis
            })
            self._current_synthesis = ""
        return self.steps

    def get_active_steps(self) -> List[Dict[str, Any]]:
        """Returns finished steps plus the still-streaming deltas for live rendering."""
        active = list(self.steps)
        if self._current_thinking.strip():
            active.append({
                "type": "thinking_live",
                "index": self._thinking_counter,
                "content": self._current_thinking
            })
        if self._current_synthesis.strip():
            active.append({
                "type": "content_live",
                "content": self._current_synthesis
            })
        return active