"""Marktüberblick für die Kursleiste."""

from datetime import datetime
from typing import Any

import pandas as pd

from contract import stamp

# Kennung für das Frontend: (Anzeigename, Yahoo-Ticker)
INDICES = {
    "SPX": ("S&P 500", "^GSPC"),
    "IXIC": ("Nasdaq", "^IXIC"),
    "DJI": ("Dow Jones", "^DJI"),
    "VIX": ("VIX", "^VIX"),
    "EURUSD": ("EUR/USD", "EURUSD=X"),
}


def index_row(
    key: str, latest: tuple[pd.Series, float, datetime] | None
) -> dict[str, Any]:
    """Eine Zeile der Leiste; ohne Daten bleiben die Werte leer."""
    row: dict[str, Any] = {
        "id": key, "name": INDICES[key][0], "price": None, "change": None,
        "changePercent": None, "previousClose": None, "asOf": None,
    }
    if latest is None:
        return row
    closes, price, moment = latest
    row |= {"price": round(price, 4), "asOf": stamp(moment)}
    # Vortag = letzte Kerze vor dem Handelstag des Kurses. Yahoos `chartPreviousClose` meint
    # dagegen den Schlusskurs vor dem ganzen abgefragten Zeitraum.
    before = [c for day, c in closes.dropna().items() if day.date() < moment.date()]
    if before:
        previous = float(before[-1])
        row |= {
            "previousClose": round(previous, 4),
            "change": round(price - previous, 4),
            "changePercent": round((price / previous - 1) * 100, 4),
        }
    return row
