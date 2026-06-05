import asyncio
from collections.abc import Awaitable, Callable


class PeriodicTask:
    def __init__(self, interval_seconds: float, callback: Callable[[], Awaitable[None]]) -> None:
        self._interval_seconds = interval_seconds
        self._callback = callback
        self._running = False

    async def run(self) -> None:
        self._running = True
        while self._running:
            await self._callback()
            await asyncio.sleep(self._interval_seconds)

    def stop(self) -> None:
        self._running = False
