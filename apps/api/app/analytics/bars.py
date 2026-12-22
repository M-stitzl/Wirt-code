"""Kerzen und gleitende Durchschnitte aus einem yfinance-DataFrame."""
import math
from datetime import datetime

SMA = (20, 50, 200)


def _num(v, digits=4):
    return None if v is None or math.isnan(v) else round(float(v), digits)


def build_bars(df, cutoff: datetime) -> list[dict]:
    df = df.dropna(subset=["Open", "High", "Low", "Close"]).copy()
    for n in SMA:
        df[f"sma{n}"] = df["Close"].rolling(n).mean()
    out = []
    for ts, row in df.iterrows():
        if ts.date() < cutoff.date():
            continue
        out.append({
            "time": ts.date().isoformat(),
            "open": _num(row["Open"]), "high": _num(row["High"]),
            "low": _num(row["Low"]), "close": _num(row["Close"]),
            "volume": _num(row["Volume"], 0),
            **{f"sma{n}": _num(row[f"sma{n}"]) for n in SMA},
        })
    return out
