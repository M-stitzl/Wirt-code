"""Endpunkt für das Papierdepot: festgehaltene Ranglisten und was daraus wurde."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter

from analytics.backtest import price_table
from analytics.paper import COST, HOLD_DAYS, MIN_FINISHED, TOP, evaluate, summary
from analytics.universe import SECTORS
from contract import envelope, stamp
from routers.backtest import load_prices
from routers.market import Yahoo
from routers.preferences import Store

router = APIRouter(prefix="/api")

LIMITATIONS = [
    f"Unter {MIN_FINISHED} abgeschlossenen Wochen sagt der Durchschnitt nichts aus.",
    (
        "Die Zeiträume überschneiden sich. Acht Einträge zählen deshalb viel weniger als acht "
        "unabhängige Versuche."
    ),
    "Festgehalten wird nur in Wochen, in denen das Terminal bei jemandem lief.",
]


@router.get("/paper")
async def paper(
    store: Store, yahoo: Yahoo, sector: Literal["pharma", "defense", "ai"]
) -> dict[str, Any]:
    chosen = SECTORS[sector]
    rows = [row for row in await store.snapshots() if row["sector"] == sector]
    results: list[dict[str, Any]] = []
    source, as_of = "supabase", datetime.now(UTC)
    if rows:
        # Auch Aktien, die inzwischen von der Liste gestrichen wurden, zählen weiter.
        used = {idea["symbol"] for row in rows for idea in row["data"]["ideas"]}
        frames, _, moments = await load_prices(yahoo, replace(chosen, symbols=tuple(sorted(used))))
        table = price_table(frames, chosen.benchmark)
        results = await asyncio.to_thread(
            lambda: [evaluate(row, table, chosen.benchmark) for row in rows]
        )
        source, as_of = "supabase, yfinance", min(moments)
    data = {
        "sector": sector,
        "sectorName": chosen.name,
        "benchmarkSymbol": chosen.benchmark,
        "rules": {
            "top": TOP, "holdDays": HOLD_DAYS, "costBps": COST * 10_000,
            "minFinished": MIN_FINISHED,
        },
        "summary": summary(results),
        "snapshots": [r | {"recordedAt": stamp(r["recordedAt"])} for r in results],
        "limitations": LIMITATIONS,
    }
    return envelope(data, source, as_of, delayed=True)
