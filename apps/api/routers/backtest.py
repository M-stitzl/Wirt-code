"""Endpunkt für den Backtest der Momentum-Regel, Grundlage für IDEA."""

import asyncio
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query

from analytics.backtest import price_table, run_backtest
from analytics.universe import SECTORS, Sector
from contract import envelope
from providers.errors import MarketError
from providers.yahoo import YahooClient
from routers.market import Yahoo

router = APIRouter(prefix="/api")

LIMITATIONS = [
    (
        "Die Aktienliste stammt von heute. Firmen, die pleitegingen oder übernommen wurden, "
        "fehlen; der Vergleich mit dem ETF fällt dadurch zu gut aus. Auch der Vergleich mit der "
        "ganzen Liste behebt das nur zum Teil."
    ),
    "Wer so lange an den Einstellungen dreht, bis alles besteht, täuscht sich selbst.",
    "Steuern, Spreads in unruhigen Märkten und verspätete Ausführung sind nicht enthalten.",
    "Ein guter Backtest ist keine Prognose.",
]


async def load_prices(
    yahoo: YahooClient, chosen: Sector
) -> tuple[dict[str, Any], list[str], list[datetime]]:
    """Zehn Jahre Kurse je Aktie, fehlende Symbole und die Zeitpunkte der letzten Kurse."""
    wanted = [*chosen.symbols, chosen.benchmark]
    # Yahoo sperrt bei zu vielen gleichzeitigen Abrufen.
    gate = asyncio.Semaphore(6)

    async def load(symbol: str) -> Any:
        async with gate:
            return await yahoo.history(symbol, "1d", "10y")

    results = await asyncio.gather(*(load(s) for s in wanted), return_exceptions=True)
    frames, missing, moments = {}, [], []
    for symbol, result in zip(wanted, results, strict=True):
        if isinstance(result, MarketError):
            if symbol == chosen.benchmark:
                raise result
            missing.append(symbol)
        elif isinstance(result, BaseException):
            raise result
        else:
            frames[symbol] = result[0]
            moments.append(result[1])
    return frames, missing, moments


@router.get("/backtest/momentum")
async def momentum_backtest(
    yahoo: Yahoo,
    sector: Literal["pharma", "defense", "ai"],
    lookback: Annotated[int, Query(ge=1, le=12)] = 6,
    top: Annotated[int, Query(ge=2, le=8)] = 5,
    hold: Annotated[int, Query(ge=1, le=6)] = 2,
    cost_bps: Annotated[float, Query(alias="costBps", ge=0, le=200)] = 10,
) -> dict[str, Any]:
    chosen = SECTORS[sector]
    frames, missing, moments = await load_prices(yahoo, chosen)
    table = price_table(frames, chosen.benchmark)
    names = [s for s in chosen.symbols if s in frames]
    data = await asyncio.to_thread(
        run_backtest, table, names, chosen.benchmark,
        lookback=lookback, top=top, hold=hold, cost=cost_bps / 10_000,
    )
    if data is None:
        raise MarketError(404, "Zu wenig Kurshistorie für einen Backtest")
    head = {
        "sector": sector,
        "sectorName": chosen.name,
        "benchmarkSymbol": chosen.benchmark,
        "symbols": names,
        "missing": missing,
        "parameters": {
            "lookbackMonths": lookback, "top": top, "holdMonths": hold, "costBps": cost_bps,
        },
        "limitations": LIMITATIONS,
    }
    return envelope(head | data, "yfinance", min(moments), delayed=True)
