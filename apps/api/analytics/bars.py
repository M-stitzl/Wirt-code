"""Kerzen und gleitende Durchschnitte für GP."""

import math
from datetime import date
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
