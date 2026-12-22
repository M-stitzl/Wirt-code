"""Kerzen und gleitende Durchschnitte für GP."""

import math
from datetime import date, datetime, timedelta, tzinfo
from typing import Any

import pandas as pd

SMA_WINDOWS = (20, 50, 200)


def _number(value: float, digits: int = 4) -> float | None:
    return None if math.isnan(value) else round(float(value), digits)


def build_bars(frame: pd.DataFrame, first: date) -> list[dict[str, Any]]:
    """Rechnet mit dem ganzen Vorlauf, gibt aber nur Kerzen ab `first` zurück."""
    frame = frame.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    for window in SMA_WINDOWS:
        frame[f"sma{window}"] = frame["Close"].rolling(window).mean()
    return [
        {
            "time": moment.date().isoformat(),
            **{name.lower(): _number(row[name]) for name in ("Open", "High", "Low", "Close")},
            "volume": _number(row["Volume"], 0),
            **{f"sma{window}": _number(row[f"sma{window}"]) for window in SMA_WINDOWS},
        }
        for moment, row in frame.iterrows()
        if moment.date() >= first
    ]


def bars_as_of(last_bar: str, weekly: bool, zone: tzinfo | None, moment: datetime) -> datetime:
    """Zeitpunkt des letzten Kurses, aber nie später als das Ende der letzten Kerze."""
    start = datetime.fromisoformat(last_bar).replace(tzinfo=zone or moment.tzinfo)
    return min(moment, start + timedelta(days=7 if weekly else 1))
