"""SEC EDGAR: Ticker -> CIK und alle XBRL-Fakten einer Firma. Kein Key noetig."""
import httpx

from ..common import ApiError, cache
from ..config import SEC_USER_AGENT


async def _get(url: str):
    try:
        async with httpx.AsyncClient(timeout=40) as client:
            r = await client.get(url, headers={"User-Agent": SEC_USER_AGENT})
    except httpx.HTTPError as e:
        raise ApiError(502, "Die SEC ist nicht erreichbar") from e
    if r.status_code == 404:
        raise ApiError(404, "Keine XBRL-Abschlüsse bei der SEC gefunden")
    if r.status_code in (403, 429):
        raise ApiError(502, "Die SEC blockiert gerade Abrufe; SEC_USER_AGENT in der .env setzen oder warten")
    if r.status_code >= 400:
        raise ApiError(502, f"Die SEC antwortet mit Fehler {r.status_code}")
    return r.json()


async def cik_for(symbol: str) -> int:
    async def load():
        raw = await _get("https://www.sec.gov/files/company_tickers.json")
        return {row["ticker"].upper(): row["cik_str"] for row in raw.values()}

    table = await cache.get("sec:tickers", 86400, load)
    cik = table.get(symbol.replace(".", "-"))
    if cik is None:
        raise ApiError(404, f"{symbol} meldet nicht an die SEC (nur US-Emittenten)")
    return cik


async def company_facts(symbol: str) -> tuple[int, dict]:
    cik = await cik_for(symbol)
    facts = await cache.get(f"sec:facts:{cik}", 6 * 3600, lambda: _get(
        f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"))
    return cik, facts
