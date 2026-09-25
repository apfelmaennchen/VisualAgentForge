"""
Visual Agent Forge - UI Event Bus
=================================
Events between UI components of the process (e.g. "a definition changed":
selectors reload). One module-level instance, `bus`.
"""

import asyncio
import inspect
from typing import Any, Callable

from visual_agent_forge.backend.core.logger import logger


class EventBus:
    def __init__(self) -> None:
        self._listeners: dict[str, list[Callable]] = {}
        # asyncio keeps only weak references to tasks: without these, a
        # listener's task could be garbage-collected before it has run
        self._tasks: set[asyncio.Task] = set()

    def on(self, event_name: str, callback: Callable) -> None:
        self._listeners.setdefault(event_name, []).append(callback)

    def off(self, event_name: str, callback: Callable) -> None:
        """Unsubscribes a listener from an event."""
        if event_name in self._listeners:
            self._listeners[event_name] = [cb for cb in self._listeners[event_name] if cb != callback]

    def emit(self, event_name: str, data: Any = None) -> None:
        """Calls every listener; async ones run as tasks. A failing listener
        (e.g. of a page that was closed) is logged and does not keep the
        others from their event."""
        for callback in list(self._listeners.get(event_name, [])):
            try:
                result = callback(data)
                if inspect.iscoroutine(result):
                    self._schedule(event_name, result)
            except Exception:
                logger.exception(f"UI event '{event_name}': a listener failed.")

    def _schedule(self, event_name: str, coroutine: Any) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # emitted outside the event loop
            asyncio.run(coroutine)
            return
        task = loop.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(lambda t: self._done(event_name, t))

    def _done(self, event_name: str, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            logger.error(f"UI event '{event_name}': a listener failed: {task.exception()!r}")


bus = EventBus()
