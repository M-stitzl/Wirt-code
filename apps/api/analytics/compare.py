"""Renditevergleich für COMP. Alle Renditen sind Anteile (0.12 = 12 %) und enthalten Dividenden."""

import math
from datetime import date
from typing import Any

import pandas as pd

TRADING_DAYS = 252
YEAR = 365.25


def _closes(frame: pd.DataFrame, first: date) -> pd.Series:
    closes = frame["Close"].dropna()
    closes = closes[closes > 0]
    closes.index = [moment.date() for moment in closes.index]
    closes = closes[~closes.index.duplicated(keep="last")]
    return closes[closes.index >= first]


def performance(closes: pd.Series) -> dict[str, float | None]:
    daily = closes.pct_change().dropna()
    total = closes.iloc[-1] / closes.iloc[0] - 1
    years = (closes.index[-1] - closes.index[0]).days / YEAR
    volatility = daily.std() * math.sqrt(TRADING_DAYS) if len(daily) >= 20 else None
    return {
        "totalReturn": round(float(total), 6),
        # Unter einem Jahr wäre eine Jahresrendite nur eine Hochrechnung.
        "annualizedReturn": round(float((1 + total) ** (1 / years) - 1), 6)
        if years >= 0.99
        else None,
        "volatility": None if volatility is None else round(float(volatility), 6),
        "maxDrawdown": round(float((closes / closes.cummax() - 1).min()), 6),
    }


def align(frames: dict[str, pd.DataFrame], first: date) -> tuple[pd.DataFrame, str | None]:
    """Tabelle aller gemeinsamen Handelstage. Ist ein Wert erst später an die Börse gegangen,
    verkürzt er den Zeitraum für alle und wird als zweiter Wert genannt."""
    closes = {symbol: _closes(frame, first) for symbol, frame in frames.items()}
    table = pd.concat(closes, axis=1, join="inner").sort_index()
    youngest = max(closes, key=lambda symbol: closes[symbol].index[0])
    late = (closes[youngest].index[0] - first).days > 7
    return table, youngest if late else None


def compare(
    frames: dict[str, pd.DataFrame], first: date, benchmark: str | None
) -> dict[str, Any] | None:
    """Vergleicht nur Tage, an denen alle einen Kurs haben, ab dem ersten gemeinsamen Tag."""
    table, limited_by = align(frames, first)
    if len(table) < 2:
        return None

    stats = {symbol: performance(table[symbol]) for symbol in table}
    reference = stats.get(benchmark, {}).get("totalReturn")
    return {
        "start": table.index[0].isoformat(),
        "end": table.index[-1].isoformat(),
        "limitedBy": limited_by,
        "dates": [day.isoformat() for day in table.index],
        "series": [
            {
                "symbol": symbol,
                "isBenchmark": symbol == benchmark,
                **stats[symbol],
                "excessReturn": None
                if reference is None or symbol == benchmark
                else round(stats[symbol]["totalReturn"] - reference, 6),
                "returns": [round(float(v), 6) for v in table[symbol] / table[symbol].iloc[0] - 1],
            }
            for symbol in table
        ],
    }
