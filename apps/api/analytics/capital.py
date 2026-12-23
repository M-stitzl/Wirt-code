"""Aktienzahl, Schulden und Geldreserven: die Brücke vom Firmenwert zum Wert je Aktie."""

from typing import Any

# Je Fristigkeit gilt der erste gemeldete Tag, damit nichts doppelt zählt.
SECURITIES_TAGS = [
    [
        "MarketableSecuritiesCurrent",
        "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
        "ShortTermInvestments",
    ],
    ["MarketableSecuritiesNoncurrent", "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent"],
]
CASH_WITH_RESTRICTED_TAG = "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"


def item_value(period: dict, name: str) -> float | None:
    entry = period["items"].get(name)
    return entry["value"] if entry else None


def share_count(
    quarters: list[dict], cover: float | None, price: float, market_cap: float | None
) -> dict[str, Any] | None:
    """Verwässerte Aktienzahl, geprüft am Börsenwert (Aktienklassen, frische Splits)."""
    diluted = next((v for q in quarters[:4] if (v := item_value(q, "sharesDiluted"))), None)
    for value, basis in ((diluted, "diluted"), (cover, "cover")):
        if value and (market_cap is None or abs(value * price / market_cap - 1) <= 0.25):
            return {"value": value, "basis": basis}
    if market_cap:
        return {"value": market_cap / price, "basis": "marketCap"}
    return None


def _at(raw: dict, tag: str, day: str) -> float | None:
    """Zuletzt gemeldeter Bestand eines Postens an einem Stichtag."""
    units = raw.get("facts", {}).get("us-gaap", {}).get(tag, {}).get("units", {})
    rows = [r for r in units.get("USD", []) if r["end"] == day and "start" not in r]
    return max(rows, key=lambda r: r["filed"])["val"] if rows else None


def securities(raw: dict, day: str) -> dict[str, Any] | None:
    """Börsengängige Wertpapiere zum Bilanzstichtag."""
    found = []
    for group in SECURITIES_TAGS:
        known = [(tag, value) for tag in group if (value := _at(raw, tag, day)) is not None]
        found += known[:1]
    if not found:
        return None
    return {"value": sum(value for _, value in found), "tags": [tag for tag, _ in found]}


def cash_balance(raw: dict, period: dict) -> float | None:
    """Bargeld; manche Firmen (Gilead, GE) melden es nur samt kleiner gesperrter Beträge."""
    cash = item_value(period, "cash")
    return _at(raw, CASH_WITH_RESTRICTED_TAG, period["periodEnd"]) if cash is None else cash


def net_debt(periods: list[dict], raw: dict) -> dict[str, Any] | None:
    """Finanzschulden minus Bargeld, ohne Wertpapiere und Leasing. Bewusst ohne Ersatz durch
    Finnhub: Dort fehlen Schulden teils ganz (Gilead: 6 Mrd. Guthaben statt 20 Mrd. Schulden)."""
    cash = cash_balance(raw, periods[0]) if periods else None
    # Schulden nennen manche Firmen nicht in jedem Quartal: dann zählt der letzte bekannte Stand.
    known = next((p for p in periods[:3] if item_value(p, "totalDebt") is not None), None)
    if cash is None or known is None:
        return None
    return {
        "value": item_value(known, "totalDebt") - cash,
        "source": "sec",
        "debtAsOf": known["periodEnd"],
    }
