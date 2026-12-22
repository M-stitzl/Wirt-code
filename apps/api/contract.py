"""Gemeinsame Hülle aller REST-Antworten, siehe CLAUDE.md."""

from datetime import UTC, datetime
from typing import Any


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def envelope(data: Any, source: str, as_of: datetime, delayed: bool = False) -> dict[str, Any]:
    return {"data": data, "source": source, "asOf": stamp(as_of), "delayed": delayed}
