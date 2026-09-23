"""
Visual Agent Forge - Job Stream Event Schema
=============================================
Single Source of Truth für den SSE-Wire-Vertrag zwischen Backend
(job_service.py / jobs.py) und jedem Consumer (Frontend SessionJobStore,
zukünftige externe Clients).

Bisher wurde dieses Format an drei Stellen unabhängig "erraten"
(job_service.py beim Schreiben, stream_renderer.py und session_job_store.py
beim Lesen) — mit dem Ergebnis, dass ein Feldname- oder Typ-Mismatch
lautlos ins Leere lief (z. B. "thinking_live" wurde vom Frontend nie
erkannt). Ab jetzt importieren beide Seiten diese Modelle, sodass ein
Schema-Mismatch eine sichtbare pydantic.ValidationError wird statt eines
leeren UI-Elements.

WICHTIG - Importpfad-Annahme:
Diese Datei liegt hier als visual_agent_forge/schemas/job_stream_events.py
(gleichrangig zu backend/ und frontend/, damit keine Seite von der
anderen importieren muss). Falls euer tatsächliches Package-Layout
anders aussieht, ist das ein Ein-Zeilen-Fix in den drei Importstellen
(job_service.py, jobs_client.py, session_job_store.py).
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, TypeAdapter

# ---------------------------------------------------------------------------
# Execution Steps — spiegeln StreamSequencer.get_active_steps()/finalize()
# 1:1 wider. StreamSequencer selbst bleibt bei einfachen Dicts (interne
# Domänenlogik, muss dieses Schema nicht kennen) — validiert wird erst an
# der Wire-Grenze, wenn daraus ein StreamUpdateEvent gebaut wird.
# ---------------------------------------------------------------------------


class StepThinking(BaseModel):
    """Abgeschlossener Denkblock."""

    type: Literal["thinking"] = "thinking"
    index: int
    content: str


class StepThinkingLive(BaseModel):
    """Noch laufender, live gestreamter Denkblock."""

    type: Literal["thinking_live"] = "thinking_live"
    index: int
    content: str


class StepTool(BaseModel):
    """Abgeschlossene Tool-Ausführung (Tools werden nicht live gestreamt)."""

    type: Literal["tool"] = "tool"
    name: str
    args: dict[str, Any] = Field(default_factory=dict)
    result: str = ""
    duration: float = 0.0
    is_error: bool = False


class StepContent(BaseModel):
    """Abgeschlossener finaler Antworttext — taucht nur in der persistierten
    Historie auf (StreamSequencer.finalize()), NIE in einem laufenden
    stream_update-Event."""

    type: Literal["content"] = "content"
    content: str


class StepContentLive(BaseModel):
    """Noch laufender, live gestreamter finaler Antworttext."""

    type: Literal["content_live"] = "content_live"
    content: str


Step = Annotated[
    StepThinking | StepThinkingLive | StepTool | StepContent | StepContentLive,
    Field(discriminator="type"),
]


# ---------------------------------------------------------------------------
# Top-Level SSE Events — das, was tatsächlich über GET /jobs/{id}/stream
# als `data: ...` gesendet wird.
# ---------------------------------------------------------------------------


class TurnTelemetrySummary(BaseModel):
    """Payload des "telemetry"-Feldes im finalen stop-Event bei normalem
    Abschluss. Bei Abbruch (StopEvent.reason == "cancelled") ist telemetry
    None — es gibt in dem Fall keine finalen Metriken/Payload."""

    project: str | None = None
    status: str = "completed"
    payload: Any = None
    steps: list[Step] = Field(default_factory=list)
    metrics: dict[str, Any] | None = None


class StreamUpdateEvent(BaseModel):
    """Laufende Zwischenaktualisierung während der Ausführung. `steps`
    enthält IMMER den kompletten aktuellen Stand (kein Delta/Append) —
    Konsumenten diffen selbst gegen ihren letzten bekannten Stand."""

    type: Literal["stream_update"] = "stream_update"
    steps: list[Step] = Field(default_factory=list)


class StopEvent(BaseModel):
    """Beendet den Stream endgültig.

    - Normaler Abschluss: `telemetry` gesetzt, `reason` None.
    - Manueller Abbruch (stop_execution): `reason="cancelled"`,
      `telemetry` None.
    - Nach einem ErrorEvent: beides None (nur das reine Streamende).
    """

    type: Literal["stop"] = "stop"
    telemetry: TurnTelemetrySummary | None = None
    reason: str | None = None


class ErrorEvent(BaseModel):
    """Unbehandelter Fehler während der Job-Ausführung. Wird im Job-Worker
    IMMER von einem separaten StopEvent gefolgt (das den Stream beendet)."""

    type: Literal["error"] = "error"
    message: str


JobStreamEvent = Annotated[
    StreamUpdateEvent | StopEvent | ErrorEvent,
    Field(discriminator="type"),
]

# Einmal instanziiert (TypeAdapter-Konstruktion ist nicht kostenlos) —
# von jobs_client.py zum Validieren jedes eingehenden Events genutzt.
JobStreamEventAdapter: TypeAdapter[JobStreamEvent] = TypeAdapter(JobStreamEvent)