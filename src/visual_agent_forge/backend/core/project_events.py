"""
Visual Agent Forge - Project Events
===================================
What changed in a project that an open page shows without being asked
(GET /api/v1/dashboard/events): a job started in a session (the chat of
that session follows it live), what waits for a person changed (the
badge counts again). Published on the broadcaster's "project:<id>"
channel; a worker thread publishes through the event loop.

Only this process's changes: a run of `vaf flow run` in a terminal is not
reported (the page reads it on its next load).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio

from visual_agent_forge.backend.core.job_broadcaster import broadcaster
from visual_agent_forge.schemas.dashboard import ProjectEvent


def channel(project_id: str) -> str:
    return f"project:{project_id}"


def publish(project_id: str, event: ProjectEvent) -> None:
    """On the event loop."""
    broadcaster.publish_nowait(channel(project_id), event)


def publish_from_thread(loop: asyncio.AbstractEventLoop, project_id: str, event: ProjectEvent) -> None:
    """From a job's worker thread: queues are not thread-safe. A loop that
    is gone (the CLI ended) has nobody listening."""
    try:
        loop.call_soon_threadsafe(publish, project_id, event)
    except RuntimeError:
        pass


def waiting_changed(project_id: str) -> None:
    publish(project_id, ProjectEvent(kind="waiting_changed"))
