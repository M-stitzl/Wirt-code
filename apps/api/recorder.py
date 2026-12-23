"""Hält einmal pro Woche und Sektor die Rangliste von IDEA fest, solange das Backend läuft."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from analytics.universe import SECTORS
from providers.errors import MarketError
from providers.supabase import SupabaseClient

log = logging.getLogger("uvicorn.error")
FIRST_DELAY = 60  # der Start des Terminals hat Vorrang
PAUSE = 3 * 3600
MIN_RANKED = 12
MIN_COVERAGE = 0.85


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def entry(sector: str, data: dict[str, Any], today: date) -> dict[str, Any] | None:
    """Zeile für die Datenbank, `None` bei lückenhaften oder veralteten Daten."""
    day = date.fromisoformat(data["pricesUntil"])
    ranked = [row for row in data["ideas"] if row["rank"] is not None]
    coverage = sum(row["coverage"] for row in data["ideas"]) / max(1, len(data["ideas"]))
    # Ein Eintrag bleibt für immer. Bei Ausfällen einer Quelle lieber später noch einmal.
    if monday(day) != monday(today) or len(ranked) < MIN_RANKED or coverage < MIN_COVERAGE:
        return None
    keep = ("symbol", "rank", "score", "coverage", "scores")
    return {
        "week": monday(day).isoformat(),
        "sector": sector,
        "day": day.isoformat(),
        "data": {
            "weights": data["weights"],
            "ideas": [{key: row[key] for key in keep} for row in data["ideas"]],
        },
    }


class Recorder:
    def __init__(
        self, store: SupabaseClient, rank: Callable[[str], Awaitable[dict[str, Any]]]
    ) -> None:
        """`rank` liefert die Daten von IDEA für einen Sektor."""
        self.store, self.rank = store, rank
        self.task: asyncio.Task | None = None

    def start(self) -> None:
        if self.store.url and self.store.key:
            self.task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    async def record_missing(self) -> list[str]:
        """Fehlende Einträge dieser Woche anlegen; liefert die neuen Sektoren."""
        today = datetime.now(ZoneInfo("America/New_York")).date()
        known = {
            row["sector"] for row in await self.store.snapshots()
            if row["week"] == monday(today).isoformat()
        }
        new = []
        for sector in SECTORS:
            if sector in known:
                continue
            row = entry(sector, await self.rank(sector), today)
            if row and await self.store.add_snapshot(row):
                new.append(sector)
        return new

    async def _run(self) -> None:
        await asyncio.sleep(FIRST_DELAY)
        while True:
            try:
                if new := await self.record_missing():
                    log.info("Papierdepot: Rangliste festgehalten für %s", ", ".join(new))
            except MarketError as error:
                log.warning("Papierdepot: %s", error)
            except Exception:  # darf das Terminal nie stören
                log.exception("Papierdepot: Festhalten fehlgeschlagen")
            await asyncio.sleep(PAUSE)
