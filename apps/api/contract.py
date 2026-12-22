"""Gemeinsame Hülle aller REST-Antworten, siehe CLAUDE.md."""

from datetime import UTC, datetime
from typing import Any


def envelope(data: Any, source: str, as_of: datetime, delayed: bool = False) -> dict[str, Any]:
    stamp = as_of.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"data": data, "source": source, "asOf": stamp, "delayed": delayed}
