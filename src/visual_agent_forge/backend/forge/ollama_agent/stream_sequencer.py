from typing import List, Dict, Any, Optional

class StreamSequencer:
    def __init__(self):
        self.steps: List[Dict[str, Any]] = []
        self._current_thinking: str = ""
        self._current_synthesis: str = ""
        self._thinking_counter: int = 1
        self.telemetry: Optional[Any] = None  # Telemetrie-Speicher

    def set_telemetry(self, telemetry: Any):
        """Speichert das Telemetrie-Objekt des Turns."""
        self.telemetry = telemetry

    def consume(self, event) -> List[Dict[str, Any]]:
        """Verarbeitet ein einzelnes StreamEvent und gibt die aktuelle Step-Liste zurück."""
        if not event:
            return self.steps

        # 1. Thinking Delta akkumulieren
        thinking_delta = getattr(event, "thinking_delta", None)
        if thinking_delta:
            self._current_thinking += thinking_delta

        # 2. Content / Synthesis Delta akkumulieren
        content_delta = getattr(event, "content_delta", None)
        if content_delta:
            # Falls zuvor gedacht wurde, Thinking-Schritt abschließen
            self._flush_thinking()
            self._current_synthesis += content_delta

        # 3. Phasen-Abschlüsse verarbeiten
        phase_type = getattr(event, "phase_type", None)
        phase_completed = getattr(event, "phase_completed", None)

        if phase_completed and str(phase_type) in ("PhaseType.AGENT_REASONING", "PhaseType.TOOL_SELECTION"):
            self._flush_thinking()

        elif str(phase_type) == "PhaseType.TOOL_EXECUTION":
            self._flush_thinking()
            tool_call = getattr(event, "tool_call", None)
            if tool_call and phase_completed:
                tool_result = str(tool_call.get("result", ""))
                is_error = tool_result.startswith("Error") or "Exception" in tool_result
                tool_duration = getattr(phase_completed, "wall_duration", 0.0) or 0.0

                self.steps.append({
                    "type": "tool",
                    "name": tool_call.get("name", "Unbekannt"),
                    "args": tool_call.get("args", {}),
                    "result": tool_result,
                    "duration": tool_duration,
                    "is_error": is_error,
                })

        return self.get_active_steps()

    def _flush_thinking(self):
        """Schließt einen Denkblock ab und schiebt ihn in die Schritte."""
        if self._current_thinking.strip():
            self.steps.append({
                "type": "thinking",
                "index": self._thinking_counter,
                "content": self._current_thinking
            })
            self._thinking_counter += 1
            self._current_thinking = ""

    def finalize(self) -> List[Dict[str, Any]]:
        """Wird am Ende des Streams aufgerufen, um noch offene Puffer zu leeren."""
        self._flush_thinking()
        if self._current_synthesis.strip():
            self.steps.append({
                "type": "content",
                "content": self._current_synthesis
            })
            self._current_synthesis = ""
        return self.steps

    def get_active_steps(self) -> List[Dict[str, Any]]:
        """Liefert fertige Steps plus die aktuell noch gestreamten Deltas für das Live-Rendering."""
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