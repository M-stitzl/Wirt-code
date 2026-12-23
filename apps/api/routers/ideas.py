"""Endpunkt für IDEA: Rangliste je Sektor mit Begründung und Gegenargumenten."""

import asyncio
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter

from analytics.backtest import price_table, run_backtest
from analytics.capital import net_debt, securities
from analytics.fundamentals import NoFundamentals
from analytics.ideas import WEIGHTS, rank_ideas
from analytics.profile import shares_outstanding
from analytics.universe import SECTORS
from analytics.valuation import value_company
from contract import envelope
from providers.errors import MarketError
from providers.finnhub import FinnhubClient
from providers.sec import SecClient, SecError, SecNotFound
from providers.yahoo import YahooClient
from routers.backtest import load_prices
from routers.company import Sec
from routers.market import Finnhub, Yahoo
from routers.valuation import statements

router = APIRouter(prefix="/api")

LIMITATIONS = [
    "Die Rangliste ist nicht belegt und keine Kaufempfehlung. Sie zeigt, wo sich Recherche lohnt.",
    "Die Gewichte sind Startannahmen. Nur Momentum ist getestet, die Gesamtnote nicht.",
    "Der Rang vergleicht nur Aktien derselben Liste. Auch Platz 1 kann zu teuer sein.",
    "Die Bewertung gilt langfristig und sagt wenig über die nächsten acht Wochen.",
    "FDA-Termine, Studien und Rüstungsaufträge sind noch nicht enthalten, nur Quartalszahlen.",
]


async def _value(
    sec: SecClient, symbol: str, price: float, metrics: dict[str, dict]
) -> tuple[dict[str, Any] | None, str | None, str | None, datetime | None]:
    """(Bewertung, Grund falls keine, Firmenname, Stand)."""
    name = None
    try:
        facts = await sec.company_facts(await sec.cik(symbol))
        name = facts.data["entityName"]
        quarters, annual = await statements(facts.data)
    except (SecNotFound, SecError, NoFundamentals, MarketError) as error:
        return None, str(error), name, None
    recent = quarters or annual
    cover = shares_outstanding(facts.data, datetime.now(UTC).date())
    result = await asyncio.to_thread(
        value_company,
        quarters=quarters,
        annual=annual,
        cover_shares=cover["value"] if cover else None,
        price=price,
        metrics=metrics.get(symbol, {}),
        # Die Aktien der Liste vergleichen sich untereinander. Das spart viele Finnhub-Abrufe.
        peers={k: v for k, v in metrics.items() if k != symbol},
        net_debt=net_debt(recent, facts.data),
        securities=securities(facts.data, recent[0]["periodEnd"]),
        financial=False,
        chosen={},
    )
    return result, None, name, facts.fetched_at


def _found(names: list[str], results: list[Any]) -> dict[str, Any]:
    """Nur Ausfälle der Datenquelle werden zur Lücke, Programmfehler nicht."""
    for result in results:
        if isinstance(result, BaseException) and not isinstance(result, MarketError):
            raise result
    return {
        name: result for name, result in zip(names, results, strict=True)
        if not isinstance(result, MarketError)
    }


async def build_ideas(
    sec: SecClient, finnhub: FinnhubClient, yahoo: YahooClient, sector: str
) -> tuple[dict[str, Any], datetime]:
    """Rangliste und Stand der ältesten Quelle; auch das Papierdepot nutzt sie."""
    chosen = SECTORS[sector]
    frames, missing, moments = await load_prices(yahoo, chosen)
    names = [s for s in chosen.symbols if s in frames]
    table = price_table(frames, chosen.benchmark)
    found = await asyncio.gather(
        *(finnhub.metrics(s) for s in names),
        *(yahoo.outlook(s) for s in names),
        return_exceptions=True,
    )
    metrics = {k: v for k, v in _found(names, found[: len(names)]).items() if v}
    outlooks = _found(names, found[len(names) :])
    prices = {s: float(table[s].dropna().iloc[-1]) for s in names}
    valued = await asyncio.gather(*(_value(sec, s, prices[s], metrics) for s in names))

    companies = {}
    for symbol, (valuation, reason, name, fetched) in zip(names, valued, strict=True):
        known = metrics.get(symbol, {})
        cap, volume = known.get("marketCapitalization"), known.get("3MonthAverageTradingVolume")
        companies[symbol] = {
            "name": name,
            "valuation": valuation,
            "valuationMissing": reason,
            "outlook": outlooks.get(symbol),
            "marketCap": cap * 1e6 if cap else None,
            "dollarVolume": volume * 1e6 * prices[symbol] if volume else None,
        }
        if fetched:
            moments.append(fetched)

    rows, test = await asyncio.gather(
        asyncio.to_thread(
            rank_ideas, table, chosen.benchmark, companies, datetime.now(UTC).date()
        ),
        asyncio.to_thread(
            run_backtest, table, names, chosen.benchmark, lookback=6, top=5, hold=2, cost=0.001
        ),
    )
    data = {
        "sector": sector,
        "sectorName": chosen.name,
        "benchmarkSymbol": chosen.benchmark,
        "currency": "USD",
        # Bleibt falsch, bis Backtest und Papierdepot der ganzen Rangliste bestanden sind.
        "approved": False,
        "momentumBacktestApproved": test["approved"] if test else None,
        "weights": WEIGHTS,
        "pricesUntil": table.index[-1].isoformat(),
        "ideas": rows,
        "missing": missing,
        "limitations": LIMITATIONS,
    }
    return data, min(moments)


@router.get("/ideas")
async def ideas(
    sec: Sec, finnhub: Finnhub, yahoo: Yahoo, sector: Literal["pharma", "defense", "ai"]
) -> dict[str, Any]:
    data, as_of = await build_ideas(sec, finnhub, yahoo, sector)
    return envelope(data, "sec, finnhub, yfinance", as_of, delayed=True)
