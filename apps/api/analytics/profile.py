"""Stammdaten für DES aus den SEC-Daten."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from contract import stamp
from providers.sec import filing_url


def shares_outstanding(raw_facts: dict, today: date) -> dict[str, Any] | None:
    """Aktuelle Aktienzahl vom Deckblatt. Veraltete Werte (mehrere Aktienklassen) entfallen."""
    dei = raw_facts.get("facts", {}).get("dei", {})
    rows = dei.get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", [])
    if not rows:
        return None
    newest = max(rows, key=lambda r: (r["end"], r["filed"]))
    # Ausländische Firmen melden die Zahl nur einmal im Jahr.
    yearly = newest["form"].startswith(("20-F", "40-F"))
    if date.fromisoformat(newest["end"]) < today - timedelta(days=460 if yearly else 200):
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


def market_snapshot(quote: dict, metrics: dict) -> dict[str, Any]:
    """Kurs und Kennzahlen von Finnhub, mit eigener Quelle und eigenem Zeitstempel."""
    millions = metrics.get("marketCapitalization")
    return {
        "price": quote["c"],
        "change": quote["d"],
        "changePercent": quote["dp"],
        "previousClose": quote["pc"],
        "marketCap": millions * 1e6 if millions else None,
        "peTTM": metrics.get("peTTM"),
        "psTTM": metrics.get("psTTM"),
        "priceToBook": metrics.get("pbQuarterly"),
        "epsTTM": metrics.get("epsTTM"),
        "beta": metrics.get("beta"),
        "dividendYieldPercent": metrics.get("currentDividendYieldTTM"),
        "high52Week": metrics.get("52WeekHigh"),
        "low52Week": metrics.get("52WeekLow"),
        "source": "finnhub",
        "asOf": stamp(datetime.fromtimestamp(quote["t"], UTC)),
    }
