"""
Visual Agent Forge - Project Events (UI side)
=============================================
One listener per project for the whole UI process (`of(api_client)`: the
project's API client is shared by its pages, like the job store):
it follows GET /dashboard/events and hands each ProjectEvent to its
subscribers (the chats, the waiting badge), so they need not ask every few
seconds. When the stream ends (the server restarted) it connects again
and hands out `None`: subscribers read their state once, as they may have
missed something.

Subscribers are called outside any page context: they only note what to
do, a timer of their page does it.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import weakref
from collections.abc import Callable
from typing import Any

from visual_agent_forge.schemas.dashboard import ProjectEvent

logger = logging.getLogger("vaf")

RECONNECT_SECONDS = 3

Subscriber = Callable[[ProjectEvent | None], None]


class ProjectEvents:
    def __init__(self, api_client: Any) -> None:
        self.api_client = api_client
        self._subscribers: list[Subscriber] = []
        self._task: asyncio.Task | None = None

    def subscribe(self, callback: Subscriber) -> None:
        self._subscribers.append(callback)
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._listen())

    def unsubscribe(self, callback: Subscriber) -> None:
        if callback in self._subscribers:
            self._subscribers.remove(callback)
        if not self._subscribers and self._task:
            self._task.cancel()
            self._task = None

    async def _listen(self) -> None:
        with contextlib.suppress(asyncio.CancelledError):
            while self._subscribers:
                async for event in self.api_client.dashboard.events():
                    self._hand_out(event)
                await asyncio.sleep(RECONNECT_SECONDS)
                self._hand_out(None)

    def _hand_out(self, event: ProjectEvent | None) -> None:
        for callback in list(self._subscribers):
            try:
                callback(event)
            except Exception as e:
                logger.error(f"Error in a project event subscriber: {e}", exc_info=True)


_listeners: weakref.WeakKeyDictionary[Any, ProjectEvents] = weakref.WeakKeyDictionary()


def of(api_client: Any) -> ProjectEvents:
    """The listener of the project this API client belongs to."""
    listener = _listeners.get(api_client)
    if listener is None:
        listener = _listeners[api_client] = ProjectEvents(api_client)
    return listener
