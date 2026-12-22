import asyncio
from typing import Literal

from fastapi import APIRouter, Query

from ..analytics.bars import build_bars
from ..analytics.fundamentals import build_fundamentals
from ..common import ApiError, clean_symbol, envelope, iso
from ..providers import finnhub, sec, yahoo

router = APIRouter(prefix="/api")


@router.get("/search")
async def search(q: str = Query(min_length=1, max_length=60)):
    return envelope(await finnhub.search(q.strip()), "finnhub")


@router.get("/profile/{symbol}")
async def profile(symbol: str):
    symbol = clean_symbol(symbol)
    p, m, q = await asyncio.gather(finnhub.profile(symbol), finnhub.metrics(symbol),
                                   finnhub.quote(symbol))
    millions = lambda v: v * 1e6 if v else None
    return envelope({
        "symbol": symbol, "name": p["name"], "exchange": p.get("exchange"),
        "industry": p.get("finnhubIndustry"), "country": p.get("country"),
        "currency": p.get("currency"), "ipo": p.get("ipo"), "website": p.get("weburl"),
        "marketCap": millions(p.get("marketCapitalization")),
        "sharesOutstanding": millions(p.get("shareOutstanding")),
        "price": q["c"], "change": q["d"], "changePercent": q["dp"], "previousClose": q["pc"],
        "peTTM": m.get("peTTM"), "psTTM": m.get("psTTM"), "pb": m.get("pbQuarterly"),
        "epsTTM": m.get("epsTTM"), "beta": m.get("beta"),
        "dividendYield": m.get("currentDividendYieldTTM"),
        "high52w": m.get("52WeekHigh"), "low52w": m.get("52WeekLow"),
    }, "finnhub", iso(q["t"]))


@router.get("/bars/{symbol:path}")
async def bars(symbol: str, interval: Literal["1d", "1wk"] = "1d",
               range: Literal["1mo", "3mo", "6mo", "1y", "2y", "5y"] = "1y"):
    df, cutoff = await yahoo.history(clean_symbol(symbol), interval, range)
    rows = build_bars(df, cutoff)
    if not rows:
        raise ApiError(404, "Keine Kurse in diesem Zeitraum")
    # Kurse sind um Splits und Dividenden bereinigt.
    return envelope(rows, "yfinance", rows[-1]["time"] + "T00:00:00Z", delayed=True)


@router.get("/fundamentals/{symbol}")
async def fundamentals(symbol: str, period: Literal["annual", "quarterly"] = "annual",
                       limit: int = Query(default=6, ge=1, le=20)):
    cik, facts = await sec.company_facts(clean_symbol(symbol))
    rows, filed = build_fundamentals(facts, cik, period, limit)
    if not rows:
        raise ApiError(404, "Keine US-GAAP-Abschlüsse in USD gefunden")
    return envelope(rows, "sec", f"{filed}T00:00:00Z")


@router.get("/news/{symbol}")
async def news(symbol: str, limit: int = Query(default=40, ge=1, le=200)):
    items = sorted(await finnhub.news(clean_symbol(symbol)), key=lambda n: n["datetime"], reverse=True)
    rows = [{"id": n["id"], "headline": n["headline"], "summary": n.get("summary") or "",
             "publisher": n.get("source") or "", "url": n["url"], "publishedAt": iso(n["datetime"])}
            for n in items[:limit] if str(n.get("url", "")).startswith(("https://", "http://"))]
    return envelope(rows, "finnhub")
