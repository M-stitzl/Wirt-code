"""Endpunkte für VAL: Bewertung nach DCF und Multiples, dazu rNPV für Pharma."""

import asyncio
import re
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from analytics import rnpv
from analytics.capital import cash_balance, net_debt, securities, share_count
from analytics.fundamentals import NoFundamentals, annual_fundamentals, quarterly_fundamentals
from analytics.profile import shares_outstanding
from analytics.valuation import (
    DISCOUNT_RATE,
    MIN_SPREAD,
    TERMINAL_GROWTH,
    trailing_year,
    value_company,
)
from contract import envelope
from providers.errors import MarketError
from providers.finnhub import FinnhubClient
from routers.company import Sec, Symbol
from routers.market import Finnhub

router = APIRouter(prefix="/api")

MAX_PEERS = 8
US_SYMBOL = re.compile(r"^[A-Z]{1,5}([.\-][A-Z])?$")
PARAMETERS = {"growth", "fcfMargin", "discountRate", "terminalGrowth", "netDebt", "peers"}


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


async def _statements(raw: dict) -> tuple[list[dict], list[dict]]:
    """Letzte Quartale und Jahre, nur für Abschlüsse in Dollar."""
    annual = await asyncio.to_thread(annual_fundamentals, raw, 4)
    if annual["currency"] != "USD":
        # Kurs in Dollar und Abschluss in anderer Währung ergäben einen falschen Wert.
        raise MarketError(404, f"Bewertung nur für Abschlüsse in USD, nicht {annual['currency']}")
    try:
        quarterly = await asyncio.to_thread(quarterly_fundamentals, raw, 4)
    except NoFundamentals:
        return [], annual["periods"]  # Manche Firmen melden nur jährlich.
    return quarterly["periods"], annual["periods"]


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
    own_net_debt: Annotated[float | None, Query(alias="netDebt", ge=-1e12, le=1e12)] = None,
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
    quarters, annual = await _statements(facts.data)
    cover = shares_outstanding(facts.data, datetime.now(UTC).date())
    sic = str(submissions.data.get("sic") or "")
    data = value_company(
        quarters=quarters,
        annual=annual,
        cover_shares=cover["value"] if cover else None,
        price=quote["c"],
        metrics=metrics,
        net_debt=net_debt(quarters or annual, facts.data)
        if own_net_debt is None
        else {"value": own_net_debt, "source": "user", "debtAsOf": None},
        securities=securities(facts.data, (quarters or annual)[0]["periodEnd"]),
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


class DrugInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=60)
    phase: Literal["phase1", "phase2", "phase3", "filed", "approved"]
    probability: float | None = Field(default=None, ge=0, le=1)
    peakSales: float = Field(gt=0, le=1e12)
    launchYear: int = Field(ge=1980, le=2060)
    patentExpiry: int = Field(ge=2000, le=2080)
    yearsToPeak: int = Field(default=rnpv.YEARS_TO_PEAK, ge=1, le=15)
    margin: float = Field(default=rnpv.MARGIN, gt=0, le=0.9)
    developmentCosts: float = Field(default=0, ge=0, le=1e12)

    @model_validator(mode="after")
    def check_years(self) -> "DrugInput":
        this_year = datetime.now(UTC).year
        if self.patentExpiry < max(self.launchYear, this_year):
            raise ValueError("patentExpiry muss nach launchYear und in der Zukunft liegen")
        if self.phase != "approved" and self.launchYear < this_year:
            raise ValueError("launchYear liegt in der Vergangenheit, phase ist nicht approved")
        return self


class PipelineInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    drugs: list[DrugInput] = Field(min_length=1, max_length=20)
    discountRate: float = Field(default=rnpv.DISCOUNT_RATE, ge=0.04, le=0.3)
    overheadPerYear: float = Field(default=0, ge=0, le=1e11)
    netDebt: float | None = Field(default=None, ge=-1e12, le=1e12)

    @model_validator(mode="after")
    def check_names(self) -> "PipelineInput":
        if len({drug.name for drug in self.drugs}) != len(self.drugs):
            raise ValueError("Jeder Wirkstoff braucht einen eigenen Namen")
        return self


@router.post("/valuation/{symbol}/rnpv")
async def pipeline(
    symbol: Symbol, body: PipelineInput, sec: Sec, finnhub: Finnhub
) -> dict[str, Any]:
    cik = await sec.cik(symbol)
    ticker = symbol.upper().replace("-", ".")
    facts, quote, metrics = await asyncio.gather(
        sec.company_facts(cik), finnhub.quote(ticker), finnhub.metrics(ticker)
    )
    quarters, annual = await _statements(facts.data)
    recent = quarters or annual
    today = datetime.now(UTC).date()
    cover = shares_outstanding(facts.data, today)
    cap = metrics.get("marketCapitalization")
    shares = share_count(
        quarters, cover["value"] if cover else None, quote["c"], cap * 1e6 if cap else None
    )
    debt = net_debt(recent, facts.data)
    reserves = securities(facts.data, recent[0]["periodEnd"])
    if body.netDebt is not None:
        used = {"value": body.netDebt, "source": "user"}
    elif debt:
        used = {
            "value": debt["value"] - (reserves["value"] if reserves else 0),
            "source": "reported",
        }
    else:
        raise MarketError(404, "Schulden und Bargeld nicht gemeldet, bitte netDebt angeben")
    if shares is None:
        raise MarketError(404, "Aktienzahl nicht verfügbar")

    drugs = [
        rnpv.Drug(
            name=d.name,
            probability=rnpv.APPROVAL_CHANCE[d.phase] if d.probability is None else d.probability,
            peak_sales=d.peakSales,
            launch_year=d.launchYear,
            patent_expiry=d.patentExpiry,
            years_to_peak=d.yearsToPeak,
            margin=d.margin,
            development_costs=d.developmentCosts,
        )
        for d in body.drugs
    ]
    result = await asyncio.to_thread(
        rnpv.value_pipeline,
        drugs,
        today=today,
        rate=body.discountRate,
        overhead=body.overheadPerYear,
        net_debt=used["value"],
        shares=shares["value"],
        price=quote["c"],
    )
    for row, given in zip(result["drugs"], body.drugs, strict=True):
        row["phase"] = given.phase
        row["probabilitySource"] = "average" if given.probability is None else "user"

    notes = []
    if any(d.probability is None and d.phase != "approved" for d in body.drugs):
        notes.append(
            "Ohne eigene Angabe gilt die Zulassungschance im Schnitt aller Krankheiten "
            "(BIO, 2011-2020). Bei Krebs liegt sie deutlich niedriger."
        )
    if not body.overheadPerYear:
        notes.append("Verwaltung und allgemeine Forschung sind nicht abgezogen (overheadPerYear).")

    cash = cash_balance(facts.data, recent[0])
    liquid = None if cash is None else cash + (reserves["value"] if reserves else 0)
    flow = trailing_year(quarters, annual, "freeCashFlow")
    burn = -flow["value"] if flow and flow["value"] < 0 else None
    data = {
        "symbol": symbol.upper().replace(".", "-"),
        "name": facts.data["entityName"],
        "currency": "USD",
        "price": quote["c"],
        **result,
        "inputs": {
            "netDebt": used,
            "shares": shares,
            "discountRate": body.discountRate,
            "overheadPerYear": body.overheadPerYear,
        },
        "cashRunway": {
            "liquidity": liquid,
            "burnPerYear": burn,
            # None heißt: Die Firma verbrennt kein Geld oder die Zahlen fehlen.
            "years": round(liquid / burn, 1) if liquid is not None and burn else None,
        },
        "notes": notes,
    }
    as_of = min(facts.fetched_at, datetime.fromtimestamp(quote["t"], UTC))
    return envelope(data, "sec, finnhub", as_of)
