"""Finnhub: Suche, Profil, Kennzahlen, Kurs, News (nur US im Gratisplan)."""
from datetime import date, timedelta

import httpx

from ..common import ApiError, cache
from ..config import FINNHUB_API_KEY

BASE = "https://finnhub.io/api/v1"


async def _get(path: str, **params):
    if not FINNHUB_API_KEY:
        raise ApiError(503, "FINNHUB_API_KEY fehlt in der .env")
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(f"{BASE}/{path}", params=params,
                                 headers={"X-Finnhub-Token": FINNHUB_API_KEY})
    except httpx.HTTPError as e:
        raise ApiError(502, "Finnhub ist nicht erreichbar") from e
    if r.status_code == 401:
        raise ApiError(502, "Finnhub lehnt den API-Key ab")
    if r.status_code == 403:
        raise ApiError(403, "Im Finnhub-Gratisplan nicht enthalten (nur US-Aktien)")
    if r.status_code == 429:
        raise ApiError(429, "Finnhub-Limit erreicht (60 Abrufe/Minute), kurz warten")
    if r.status_code >= 400:
        raise ApiError(502, f"Finnhub antwortet mit Fehler {r.status_code}")
    return r.json()


async def search(q: str) -> list[dict]:
    raw = await cache.get(f"fh:search:{q.lower()}", 3600, lambda: _get("search", q=q, exchange="US"))
    return [{"symbol": x["symbol"], "name": x["description"], "type": x.get("type") or ""}
            for x in raw.get("result", [])[:10]]


async def quote(symbol: str) -> dict:
    q = await cache.get(f"fh:quote:{symbol}", 10, lambda: _get("quote", symbol=symbol))
    if not q.get("t"):
        raise ApiError(404, f"Kein Kurs für {symbol} gefunden")
    return q


async def profile(symbol: str) -> dict:
    p = await cache.get(f"fh:profile:{symbol}", 86400, lambda: _get("stock/profile2", symbol=symbol))
    if not p.get("name"):
        raise ApiError(404, f"Kein Firmenprofil für {symbol} gefunden")
    return p


async def metrics(symbol: str) -> dict:
    m = await cache.get(f"fh:metric:{symbol}", 3600,
                        lambda: _get("stock/metric", symbol=symbol, metric="all"))
    return m.get("metric") or {}


async def news(symbol: str, days: int = 14) -> list[dict]:
    end = date.today()
    start = end - timedelta(days=days)
    return await cache.get(f"fh:news:{symbol}:{days}", 300, lambda: _get(
        "company-news", symbol=symbol, **{"from": start.isoformat(), "to": end.isoformat()}))
