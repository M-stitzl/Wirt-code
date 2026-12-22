"""Endpunkt für VAL (Bewertung)."""

import asyncio
import re
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from analytics.fundamentals import NoFundamentals, annual_fundamentals, quarterly_fundamentals
from analytics.profile import shares_outstanding
from analytics.valuation import DISCOUNT_RATE, MIN_SPREAD, TERMINAL_GROWTH, value_company
from contract import envelope
from providers.errors import MarketError
from providers.finnhub import FinnhubClient
from routers.company import Sec, Symbol
from routers.market import Finnhub

router = APIRouter(prefix="/api")

MAX_PEERS = 8
US_SYMBOL = re.compile(r"^[A-Z]{1,5}([.\-][A-Z])?$")
PARAMETERS = {"growth", "fcfMargin", "discountRate", "terminalGrowth", "peers"}


def only_known_parameters(request: Request) -> None:
    """Ein Tippfehler würde sonst unbemerkt mit der Startannahme rechnen."""
    unknown = set(request.query_params) - PARAMETERS
    if unknown:
        raise HTTPException(422, f"Unbekannte Parameter: {', '.join(sorted(unknown))}")


async def _peers(
    finnhub: FinnhubClient, symbol: str, wanted: str | None
) -> tuple[dict[str, dict], list[str]]:
    """Kennzahlen der Vergleichsfirmen und die Namen derer, die nicht ladbar waren."""
    if wanted is None:
        try:
            names = await finnhub.peers(symbol)
        except MarketError:
            return {}, []
    else:
        names = [name.strip().upper() for name in wanted.split(",") if name.strip()]
        wrong = [name for name in names if not US_SYMBOL.match(name)]
        if wrong or len(set(names)) > MAX_PEERS:
            raise HTTPException(422, f"peers braucht höchstens {MAX_PEERS} gültige US-Symbole")
    names = [n.replace("-", ".") for n in dict.fromkeys(names) if US_SYMBOL.match(n)]
    # Andere Aktienklassen derselben Firma sind kein Vergleich.
    names = [n for n in names if n.split(".")[0] != symbol.split(".")[0]][:MAX_PEERS]
    found = await asyncio.gather(*(finnhub.metrics(n) for n in names), return_exceptions=True)
    result = {}
    for name, metrics in zip(names, found, strict=True):
        if isinstance(metrics, BaseException) and not isinstance(metrics, MarketError):
            raise metrics
        if isinstance(metrics, dict) and metrics:
            result[name] = metrics
    return result, [name for name in names if name not in result]


@router.get("/valuation/{symbol}", dependencies=[Depends(only_known_parameters)])
async def valuation(
    symbol: Symbol,
    sec: Sec,
    finnhub: Finnhub,
    growth: Annotated[float | None, Query(ge=-0.3, le=0.6)] = None,
    fcf_margin: Annotated[float | None, Query(alias="fcfMargin", gt=0, le=0.8)] = None,
    discount_rate: Annotated[float | None, Query(alias="discountRate", ge=0.03, le=0.3)] = None,
    terminal_growth: Annotated[
        float | None, Query(alias="terminalGrowth", ge=-0.05, le=0.06)
    ] = None,
    peers: Annotated[str | None, Query(max_length=80)] = None,
) -> dict[str, Any]:
    rate = DISCOUNT_RATE if discount_rate is None else discount_rate
    forever = TERMINAL_GROWTH if terminal_growth is None else terminal_growth
    if rate - forever < MIN_SPREAD - 1e-9:
        raise HTTPException(
            422, f"discountRate muss mindestens {MIN_SPREAD:.0%} über terminalGrowth liegen"
        )

    cik = await sec.cik(symbol)
    ticker = symbol.upper().replace("-", ".")
    facts, submissions, quote, metrics, (others, missing) = await asyncio.gather(
        sec.company_facts(cik),
        sec.submissions(cik),
        finnhub.quote(ticker),
        finnhub.metrics(ticker),
        _peers(finnhub, ticker, peers),
    )
    annual = await asyncio.to_thread(annual_fundamentals, facts.data, 4)
    if annual["currency"] != "USD":
        # Kurs in Dollar und Abschluss in anderer Währung ergäben einen falschen Wert.
        raise MarketError(404, f"Bewertung nur für Abschlüsse in USD, nicht {annual['currency']}")
    try:
        quarterly = await asyncio.to_thread(quarterly_fundamentals, facts.data, 4)
        quarters = quarterly["periods"]
    except NoFundamentals:
        quarters = []  # Manche Firmen melden nur jährlich, dann zählt das letzte Jahr.
    cover = shares_outstanding(facts.data, datetime.now(UTC).date())
    sic = str(submissions.data.get("sic") or "")
    data = value_company(
        quarters=quarters,
        annual=annual["periods"],
        cover_shares=cover["value"] if cover else None,
        price=quote["c"],
        metrics=metrics,
        peers=others,
        financial=sic.isdigit() and 6000 <= int(sic) < 6500,
        chosen={
            "growth": growth,
            "fcfMargin": fcf_margin,
            "discountRate": discount_rate,
            "terminalGrowth": terminal_growth,
        },
    )
    data["peersSource"] = "finnhub" if peers is None else "user"
    if missing:
        data["notes"].append(f"Nicht geladene Vergleichsfirmen: {', '.join(missing)}.")
    head = {
        "symbol": symbol.upper().replace(".", "-"),
        "name": facts.data["entityName"],
        "industry": submissions.data.get("sicDescription") or None,
        "currency": "USD",
    }
    as_of = min(facts.fetched_at, datetime.fromtimestamp(quote["t"], UTC))
    return envelope(head | data, "sec, finnhub", as_of)
