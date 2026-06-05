import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")


class AsyncRateLimiter:
    def __init__(self, min_interval_seconds: float) -> None:
        self._min_interval_seconds = min_interval_seconds
        self._lock = asyncio.Lock()
        self._last_run = 0.0

    async def run(self, func: Callable[[], Awaitable[T]]) -> T:
        loop = asyncio.get_running_loop()
        async with self._lock:
            elapsed = loop.time() - self._last_run
            delay = self._min_interval_seconds - elapsed
            if delay > 0:
                await asyncio.sleep(delay)
            result = await func()
            self._last_run = loop.time()
            return result
