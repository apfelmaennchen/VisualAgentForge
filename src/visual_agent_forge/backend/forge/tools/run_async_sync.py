"""
Visual Agent Forge - Async Tools from the Job Thread
====================================================
Tools run synchronously in the job's worker thread; an async tool
(`run_sub_agent`) is handed to the server's event loop, where the job
broadcaster, the approval registry and the job's cancel hook live. A
coroutine on a loop of its own would publish stream events into queues of
the server loop that are not woken (the UI saw a sub-agent's steps only when
something else woke the loop) and could not be stopped with its parent.
"""

import asyncio
import concurrent.futures
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Coroutine

# How often a waiting job thread looks whether its job was stopped
CANCEL_POLL_S = 0.2


def run_async_sync(
    coro: Coroutine[Any, Any, Any],
    loop: asyncio.AbstractEventLoop | None = None,
    cancel_event: threading.Event | None = None,
) -> Any:
    """Runs the coroutine to its end and returns its result. On `loop` when
    that loop runs in another thread (the job's server loop), stopping it
    when `cancel_event` is set; otherwise (no loop: tests, scripts) on a
    temporary loop in a thread of its own."""
    if loop is None or loop.is_closed() or not loop.is_running() or _runs_on(loop):
        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(asyncio.run, coro).result()

    future = asyncio.run_coroutine_threadsafe(coro, loop)
    while True:
        try:
            return future.result(timeout=CANCEL_POLL_S)
        except concurrent.futures.TimeoutError:
            if cancel_event is not None and cancel_event.is_set():
                future.cancel()  # cancels the task on the loop, e.g. the sub-agent's job
        except concurrent.futures.CancelledError:
            raise RuntimeError("Stopped together with the job.") from None


def _runs_on(loop: asyncio.AbstractEventLoop) -> bool:
    """True in the loop's own thread, where waiting for it would deadlock."""
    try:
        return asyncio.get_running_loop() is loop
    except RuntimeError:
        return False
