"""Portfolio-Auswertung für PORT. Renditen und Gewichte sind Anteile, Beträge in USD."""

import math
from datetime import date
from typing import Any

import pandas as pd

from analytics.compare import TRADING_DAYS, align, performance

# Mindestzahl an Tagesrenditen, damit eine Kennzahl nicht auf Zufall beruht.
MIN_DAYS = 20
MIN_DAYS_VAR95 = 100
MIN_DAYS_VAR99 = 240


def _loss(share: float, value: float) -> dict[str, float]:
    """Verlust als positive Zahl; ein Gewinn zählt als Verlust von 0."""
    share = max(0.0, -share)
    return {"percent": round(share, 6), "amount": round(share * value, 2)}


def _risk(daily: pd.Series, reference: pd.Series | None, value: float) -> dict[str, Any]:
    days = len(daily)
    beta = None
    if reference is not None and days >= MIN_DAYS and reference.var() > 0:
        beta = round(float(daily.cov(reference) / reference.var()), 4)
    # Historische Simulation: Verluste kommen aus echten Tagen, ohne Annahme einer Normalverteilung.
    cut95 = daily.quantile(0.05, interpolation="lower") if days >= MIN_DAYS_VAR95 else None
    cut99 = daily.quantile(0.01, interpolation="lower") if days >= MIN_DAYS_VAR99 else None
    return {
        "observations": days,
        "volatility": round(float(daily.std() * math.sqrt(TRADING_DAYS)), 6)
        if days >= MIN_DAYS
        else None,
        "beta": beta,
        "var95": None if cut95 is None else _loss(float(cut95), value),
        "var99": None if cut99 is None else _loss(float(cut99), value),
        "expectedShortfall95": None
        if cut95 is None
        else _loss(float(daily[daily <= cut95].mean()), value),
    }


def evaluate(
    frames: dict[str, pd.DataFrame], shares: dict[str, float], first: date, benchmark: str
) -> dict[str, Any] | None:
    table, limited_by = align(frames, first)
    if len(table) < 2:
        return None

    amounts = table[list(shares)] * pd.Series(shares)
    values = amounts.sum(axis=1)
    total, invested = float(values.iloc[-1]), float(values.iloc[0])
    weights = amounts.iloc[-1] / total
    # Risiko des heutigen Depots: heutige Gewichte auf die vergangenen Tage angewandt.
    daily = (table[list(shares)].pct_change().dropna() * weights).sum(axis=1)

    index = table.get(benchmark)
    result = performance(values)
    del result["volatility"]  # steht mit heutiger Gewichtung unter `risk`
    index_return = float(index.iloc[-1] / index.iloc[0] - 1) if index is not None else None
    result["benchmarkReturn"] = None if index_return is None else round(index_return, 6)
    result["excessReturn"] = (
        None if index_return is None else round(result["totalReturn"] - index_return, 6)
    )

    def returns(series: pd.Series) -> list[float]:
        return [round(float(v), 6) for v in series / series.iloc[0] - 1]

    return {
        "currency": "USD",
        "start": table.index[0].isoformat(),
        "end": table.index[-1].isoformat(),
        "limitedBy": limited_by,
        "value": round(total, 2),
        "positions": [
            {
                "symbol": symbol,
                "shares": count,
                "price": round(float(table[symbol].iloc[-1]), 4),
                "value": round(float(amounts[symbol].iloc[-1]), 2),
                "weight": round(float(weights[symbol]), 6),
                "totalReturn": round(float(table[symbol].iloc[-1] / table[symbol].iloc[0] - 1), 6),
                # Beitrag zur Gesamtrendite; alle Beiträge zusammen ergeben `totalReturn`.
                "contribution": round(
                    float(amounts[symbol].iloc[-1] - amounts[symbol].iloc[0]) / invested, 6
                ),
            }
            for symbol, count in shares.items()
        ],
        "performance": result,
        "risk": _risk(daily, None if index is None else index.pct_change().dropna(), total),
        "dates": [day.isoformat() for day in table.index],
        "values": [round(float(v), 2) for v in values],
        "returns": returns(values),
        "benchmarkReturns": None if index is None else returns(index),
    }
