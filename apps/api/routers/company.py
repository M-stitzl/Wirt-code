"""Endpunkte für DES (Profil) und FA (Abschlüsse)."""

import asyncio
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from analytics.fundamentals import NoFundamentals, annual_fundamentals, quarterly_fundamentals
from analytics.profile import company_profile, market_snapshot, shares_outstanding
from contract import envelope
from providers.errors import MarketError
from providers.finnhub import FinnhubClient
from providers.sec import SecClient, SecNotFound
from routers.market import Finnhub

router = APIRouter(prefix="/api")

Symbol = Annotated[str, Path(pattern=r"^[A-Za-z][A-Za-z0-9.\-]{0,9}$")]


def get_sec(request: Request) -> SecClient:
    return request.app.state.sec


Sec = Annotated[SecClient, Depends(get_sec)]


def only_known_parameters(request: Request) -> None:
    """Ein Tippfehler wie `asof` würde sonst unbemerkt Zukunftswissen liefern."""
    unknown = set(request.query_params) - {"period", "years", "quarters", "asOf"}
    if unknown:
        raise HTTPException(422, f"Unbekannte Parameter: {', '.join(sorted(unknown))}")


@router.get("/fundamentals/{symbol}", dependencies=[Depends(only_known_parameters)])
async def fundamentals(
    symbol: Symbol,
    sec: Sec,
    period: Literal["annual", "quarterly"] = "annual",
    years: Annotated[int, Query(ge=1, le=15)] = 5,
    quarters: Annotated[int, Query(ge=1, le=40)] = 8,
    as_of: Annotated[date | None, Query(alias="asOf")] = None,
) -> dict[str, Any]:
    facts = await sec.company_facts(await sec.cik(symbol))
    if period == "quarterly":
        build, count = quarterly_fundamentals, quarters
    else:
        build, count = annual_fundamentals, years
    result = await asyncio.to_thread(build, facts.data, count, as_of)
    data = {"symbol": symbol.upper().replace(".", "-"), "name": facts.data["entityName"], **result}
    return envelope(data, "sec", facts.fetched_at)


async def _market(finnhub: FinnhubClient, symbol: str) -> dict[str, Any] | None:
    try:
        quote, metrics = await asyncio.gather(finnhub.quote(symbol), finnhub.metrics(symbol))
    except MarketError:
        return None  # Die SEC-Daten bleiben auch ohne Kurs nützlich.
    return market_snapshot(quote, metrics)


@router.get("/profile/{symbol}")
async def profile(symbol: Symbol, sec: Sec, finnhub: Finnhub) -> dict[str, Any]:
    cik = await sec.cik(symbol)
    submissions, market = await asyncio.gather(
        sec.submissions(cik), _market(finnhub, symbol.upper().replace("-", "."))
    )
    data = company_profile(symbol, submissions.data)
    data["sharesOutstanding"] = None
    data["latestAnnual"] = None
    data["currency"] = None
    data["market"] = market
    as_of = submissions.fetched_at
    try:
        facts = await sec.company_facts(cik)
        as_of = min(as_of, facts.fetched_at)
        data["sharesOutstanding"] = shares_outstanding(facts.data, datetime.now(UTC).date())
        annual = await asyncio.to_thread(annual_fundamentals, facts.data, 1)
        data["latestAnnual"] = annual["periods"][0]
        data["currency"] = annual["currency"]
    except (NoFundamentals, SecNotFound):
        pass  # Fonds und IFRS-Firmen haben ein Profil, aber keine auswertbaren Abschlüsse.
    return envelope(data, "sec", as_of)
