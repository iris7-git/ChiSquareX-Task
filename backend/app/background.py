import asyncio
from collections.abc import Coroutine
from typing import Any

_tasks: set[asyncio.Task[Any]] = set()


def spawn(coro: Coroutine[Any, Any, Any]) -> asyncio.Task[Any]:
    task = asyncio.create_task(coro)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return task

async def drain(timeout: float = 5.0) -> None:
    """Wait for spawned background tasks to finish. Used by tests (and graceful shutdown)."""
    pending = list(_tasks)
    if pending:
        await asyncio.wait(pending, timeout=timeout)