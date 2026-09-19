import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Coroutine

def run_async_sync(coro: Coroutine[Any, Any, Any]) -> Any:
    """
    Executes an async coroutine synchronously from blocking code.
    Runs in a separate thread to avoid conflicts with active asyncio event loops.
    """
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(asyncio.run, coro)
        return future.result()