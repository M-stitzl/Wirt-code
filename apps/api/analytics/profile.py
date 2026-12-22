"""Stammdaten für DES aus den SEC-Daten."""

from datetime import date, timedelta
from typing import Any

from providers.sec import filing_url


def shares_outstanding(raw_facts: dict, today: date) -> dict[str, Any] | None:
    """Aktuelle Aktienzahl vom Deckblatt. Veraltete Werte (mehrere Aktienklassen) entfallen."""
    dei = raw_facts.get("facts", {}).get("dei", {})
    rows = dei.get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", [])
    if not rows:
        return None
    newest = max(rows, key=lambda r: (r["end"], r["filed"]))
    if date.fromisoformat(newest["end"]) < today - timedelta(days=200):
        return None
    return {
        "value": newest["val"],
        "date": newest["end"],
        "url": filing_url(int(raw_facts["cik"]), newest["accn"]),
    }


def company_profile(symbol: str, submissions: dict) -> dict[str, Any]:
    cik = int(submissions["cik"])
    ticker = symbol.upper().replace(".", "-")
    listings = dict(zip(submissions.get("tickers", []), submissions.get("exchanges", [])))
    fiscal_end = submissions.get("fiscalYearEnd") or ""

    recent = submissions["filings"]["recent"]
    filings = [
        {"form": form, "filed": filed, "url": filing_url(cik, accession)}
        for form, filed, accession in zip(
            recent["form"], recent["filingDate"], recent["accessionNumber"]
        )
        if form in {"10-K", "10-Q", "8-K", "20-F", "40-F", "6-K"}
    ]
    return {
        "symbol": ticker,
        "name": submissions["name"],
        "cik": cik,
        "exchange": listings.get(ticker),
        "industry": submissions.get("sicDescription") or None,
        "fiscalYearEnd": f"{fiscal_end[:2]}-{fiscal_end[2:]}" if len(fiscal_end) == 4 else None,
        "recentFilings": filings[:5],
    }
