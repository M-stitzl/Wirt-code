"""Gemeinsame Bausteine: Antwortformat, Fehler, Cache."""
import asyncio
import re
import time
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,14}(/[A-Z]{3,5})?$")


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def clean_symbol(raw: str) -> str:
    symbol = raw.strip().upper()
    if not SYMBOL_RE.match(symbol):
        raise ApiError(400, f"Ungültiges Symbol: {raw[:20]}")
    return symbol


def iso(ts: float | None = None) -> str:
    dt = datetime.fromtimestamp(ts, timezone.utc) if ts else datetime.now(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def envelope(data: Any, source: str, as_of: str | None = None, delayed: bool = False) -> dict:
    return {"data": data, "source": source, "asOf": as_of or iso(), "delayed": delayed}


class TTLCache:
    """Kleiner Cache; gleichzeitige Anfragen auf denselben Key laden nur einmal."""

    def __init__(self, max_items: int = 256):
        self._items: dict[str, tuple[float, Any]] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._max = max_items

    async def get(self, key: str, ttl: float, load: Callable[[], Awaitable[Any]]) -> Any:
        hit = self._items.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            hit = self._items.get(key)
            if hit and hit[0] > time.monotonic():
                return hit[1]
            value = await load()
            if len(self._items) >= self._max:
                oldest = min(self._items, key=lambda k: self._items[k][0])
                self._items.pop(oldest)
                self._locks.pop(oldest, None)
            self._items[key] = (time.monotonic() + ttl, value)
            return value


cache = TTLCache()
