"""Endpunkte für DES (Profil) und FA (Abschlüsse)."""

import asyncio
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Query, Request

from analytics.fundamentals import NoFundamentals, annual_fundamentals
from analytics.profile import company_profile, shares_outstanding
from contract import envelope
from providers.sec import SecClient, SecNotFound

router = APIRouter(prefix="/api")

Symbol = Annotated[str, Path(pattern=r"^[A-Za-z][A-Za-z0-9.\-]{0,9}$")]


def get_sec(request: Request) -> SecClient:
    return request.app.state.sec


Sec = Annotated[SecClient, Depends(get_sec)]


@router.get("/fundamentals/{symbol}")
async def fundamentals(
    symbol: Symbol,
    sec: Sec,
    period: Literal["annual"] = "annual",
    years: Annotated[int, Query(ge=1, le=15)] = 5,
    as_of: Annotated[date | None, Query(alias="asOf")] = None,
) -> dict[str, Any]:
    facts = await sec.company_facts(await sec.cik(symbol))
    result = await asyncio.to_thread(annual_fundamentals, facts.data, years, as_of)
    data = {"symbol": symbol.upper().replace(".", "-"), "name": facts.data["entityName"], **result}
    return envelope(data, "sec", facts.fetched_at)


@router.get("/profile/{symbol}")
async def profile(symbol: Symbol, sec: Sec) -> dict[str, Any]:
    cik = await sec.cik(symbol)
    submissions = await sec.submissions(cik)
    data = company_profile(symbol, submissions.data)
    data["sharesOutstanding"] = None
    data["latestAnnual"] = None
    data["currency"] = None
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
