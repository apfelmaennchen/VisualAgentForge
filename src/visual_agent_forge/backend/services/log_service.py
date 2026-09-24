"""
Visual Agent Forge - Reading the log file
=========================================
The dashboard's log view: the newest entries of `~/VisualAgentForge/log/vaf.log`
(settings.LOG_FILE, written by backend/core/logger.py), parsed into time,
level, source and message; lines that do not start an entry (tracebacks)
belong to the entry before. Only the end of the file is read.
"""

from __future__ import annotations

import re
from pathlib import Path

from visual_agent_forge.schemas.dashboard import LogEntry, LogResponse

LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
TAIL_BYTES = 1_000_000  # the newest ~1 MB is plenty for a view
_ENTRY = re.compile(
    r"^(?P<time>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) \| (?P<level>[A-Z]+)\s* \| (?P<name>[^|]*?) \| (?P<source>[^|]*?) \| (?P<message>.*)$"
)


def parse(text: str) -> list[LogEntry]:
    entries: list[LogEntry] = []
    for line in text.splitlines():
        match = _ENTRY.match(line)
        if match:
            entries.append(LogEntry(
                time=match["time"], level=match["level"], source=match["source"].strip(),
                message=match["message"],
            ))
        elif entries and line.strip():
            entries[-1].message += "\n" + line  # e.g. a traceback
    return entries


def read_log(path: Path, limit: int = 300, level: str = "INFO", contains: str = "") -> LogResponse:
    """The newest `limit` entries at `level` or above whose message or source
    contains `contains` (case ignored), oldest first."""
    if not path.is_file():
        return LogResponse(path=str(path), entries=[], size=0)
    size = path.stat().st_size
    with path.open("rb") as handle:
        if size > TAIL_BYTES:
            handle.seek(size - TAIL_BYTES)
            handle.readline()  # a cut line
        text = handle.read().decode("utf-8", errors="replace")
    minimum = LEVELS.index(level) if level in LEVELS else 1
    needle = contains.lower().strip()
    entries = [
        e for e in parse(text)
        if (LEVELS.index(e.level) if e.level in LEVELS else 1) >= minimum
        and (not needle or needle in e.message.lower() or needle in e.source.lower())
    ]
    return LogResponse(path=str(path), entries=entries[-limit:], size=size)
