"""Cache im Arbeitsspeicher. Gleichzeitige Anfragen auf denselben Key laden nur einmal."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any


class TTLCache:
    def __init__(self, max_items: int = 256) -> None:
        self._items: dict[str, tuple[float, Any]] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._max_items = max_items

    async def get(self, key: str, ttl: float, load: Callable[[], Awaitable[Any]]) -> Any:
        async with self._locks.setdefault(key, asyncio.Lock()):
            hit = self._items.get(key)
            if hit and hit[0] > time.monotonic():
                return hit[1]
            try:
                value = await load()
            except BaseException:
                self._locks.pop(key, None)
                raise
            if len(self._items) >= self._max_items:
                oldest = min(self._items, key=lambda k: self._items[k][0])
                del self._items[oldest]
                self._locks.pop(oldest, None)
            self._items[key] = (time.monotonic() + ttl, value)
            return value
