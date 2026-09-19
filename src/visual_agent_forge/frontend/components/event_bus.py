import asyncio
import inspect
from typing import Callable, Dict, Any


class EventBus:
    def __init__(self):
        self._listeners: Dict[str, list[Callable]] = {}

    def on(self, event_name: str, callback: Callable):
        if event_name not in self._listeners:
            self._listeners[event_name] = []
        self._listeners[event_name].append(callback)

    def off(self, event_name: str, callback: Callable):
        """Unsubscribes a listener from an event."""
        if event_name in self._listeners:
            self._listeners[event_name] = [
                cb for cb in self._listeners[event_name] if cb != callback
            ]

    def emit(self, event_name: str, data: Any = None):
        """
        Emits an event to all registered listeners. Handles both synchronous 
        functions and asynchronous coroutines safely.
        """
        if event_name in self._listeners:
            for callback in self._listeners[event_name]:
                if inspect.iscoroutinefunction(callback):
                    # Check if an active asyncio event loop exists (e.g. in NiceGUI / FastAPI)
                    try:
                        loop = asyncio.get_running_loop()
                        loop.create_task(callback(data))
                    except RuntimeError:
                        # Fallback if emitted outside an active event loop
                        asyncio.run(callback(data))
                else:
                    res = callback(data)
                    # Handle cases where a normal def returns an un-awaited coroutine object
                    if inspect.iscoroutine(res):
                        try:
                            loop = asyncio.get_running_loop()
                            loop.create_task(res)
                        except RuntimeError:
                            asyncio.run(res)


# Singleton instance
bus = EventBus()