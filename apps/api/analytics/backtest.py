"""Backtest für Momentum: Hätte die Regel nach Kosten den Sektor-ETF geschlagen?

Schutz vor Selbsttäuschung:
- Das Signal nutzt nur Schlusskurse bis zum Monatsende, gehandelt wird erst am Folgetag.
- Jede Umschichtung kostet Geld.
- Verglichen wird auch mit der ganzen Liste zu gleichen Teilen. Die Liste stammt von heute und
  enthält deshalb bekannte Gewinner; nur dieser Vergleich zeigt, was die Regel selbst beiträgt.
- Bei mehreren Monaten Haltedauer laufen versetzte Teildepots, damit der Starttag nicht zählt.
"""

import math
from typing import Any

import numpy as np
import pandas as pd

DAYS_PER_MONTH = 21
MIN_NAMES = 6
MIN_MONTHS = 24
T_LIMIT = 2.0  # übliche Schwelle, grob 95 % Sicherheit


def price_table(frames: dict[str, pd.DataFrame], benchmark: str) -> pd.DataFrame:
    """Bereinigte Schlusskurse an den Handelstagen des ETF."""
    closes = {}
    for symbol, frame in frames.items():
        series = frame["Close"].dropna()
        series.index = [moment.date() for moment in series.index]
        closes[symbol] = series[~series.index.duplicated(keep="last")]
    table = pd.DataFrame(closes).sort_index()
    return table.loc[closes[benchmark].index]


def month_ends(table: pd.DataFrame) -> list[int]:
    """Positionen der letzten Handelstage je Monat; der laufende Monat zählt nicht."""
    months = [(day.year, day.month) for day in table.index]
    return [i for i in range(len(months) - 1) if months[i] != months[i + 1]]


def momentum(prices: np.ndarray, position: int, lookback: int) -> np.ndarray:
    """Rendite über den Rückblick; NaN, wenn eine Aktie noch nicht lange genug notiert ist."""
    start = position - lookback * DAYS_PER_MONTH
    if start < 0:
        return np.full(prices.shape[1], np.nan)
    return prices[position] / prices[start] - 1


def _simulate(
    prices: np.ndarray, picks: dict[int, np.ndarray], first: int, cost: float
) -> tuple[np.ndarray, float]:
    """Depotwert je Tag ab `first` und die Summe aller Umschichtungen."""
    # Fällt eine Aktie weg, bleibt ihr letzter Kurs stehen, bis das Depot umschichtet.
    filled = pd.DataFrame(prices).ffill().to_numpy()
    values = np.ones(len(prices) - first)
    shares, cash, turnover = np.zeros(prices.shape[1]), 1.0, 0.0
    for day in range(first, len(prices)):
        today = np.nan_to_num(filled[day])
        value = cash + float(shares @ today)
        if day in picks:
            chosen = picks[day]
            target = np.zeros_like(shares)
            target[chosen] = 1 / len(chosen)
            traded = float(np.abs(target - shares * today / value).sum())
            turnover += traded / 2
            value *= 1 - traded * cost
            shares = np.divide(target * value, today, out=np.zeros_like(shares), where=today > 0)
            cash = 0.0
        values[day - first] = value
    return values, turnover


def _portfolio(
    table: pd.DataFrame, names: list[str], lookback: int, top: int | None, hold: int, cost: float,
    begin: int,
) -> tuple[np.ndarray, float]:
    """Mittel der versetzten Teildepots. `top=None` hält immer die ganze Liste."""
    prices = table[names].to_numpy(dtype=float)
    ends = [i for i in month_ends(table) if i >= begin]
    runs = []
    for offset in range(hold):
        picks = {}
        for number, end in enumerate(ends):
            if number and (number - offset) % hold:
                continue
            score = momentum(prices, end, lookback)
            usable = np.flatnonzero(~np.isnan(score) & ~np.isnan(prices[end]))
            if top is not None:
                usable = usable[np.argsort(-score[usable], kind="stable")][:top]
            if len(usable):
                picks[end + 1] = usable
        runs.append(_simulate(prices, picks, ends[0] + 1, cost))
    values = np.mean([v for v, _ in runs], axis=0)
    return values, float(np.mean([t for _, t in runs]))


def _first_signal(table: pd.DataFrame, names: list[str], lookback: int) -> int | None:
    """Erstes Monatsende, an dem genug Aktien eine ausreichende Historie haben."""
    prices = table[names].to_numpy(dtype=float)
    for end in month_ends(table):
        if np.count_nonzero(~np.isnan(momentum(prices, end, lookback))) >= MIN_NAMES:
            return end
    return None


def _monthly(values: pd.Series) -> pd.Series:
    groups = np.array([day.year * 12 + day.month for day in values.index])
    last = values.groupby(groups).last()
    return pd.concat([pd.Series([values.iloc[0]]), last]).pct_change().iloc[1:]


def _stats(values: pd.Series) -> dict[str, float]:
    years = (values.index[-1] - values.index[0]).days / 365.25
    daily = values.pct_change().dropna()
    return {
        "annualizedReturn": round(float((values.iloc[-1] / values.iloc[0]) ** (1 / years) - 1), 4),
        "totalReturn": round(float(values.iloc[-1] / values.iloc[0] - 1), 4),
        "volatility": round(float(daily.std() * math.sqrt(252)), 4),
        "maxDrawdown": round(float((values / values.cummax() - 1).min()), 4),
    }


def _excess(strategy: pd.Series, other: pd.Series) -> dict[str, Any]:
    gap = _monthly(strategy).to_numpy() - _monthly(other).to_numpy()
    spread = gap.std(ddof=1)
    t = float(gap.mean() / (spread / math.sqrt(len(gap)))) if spread > 1e-12 else 0.0
    return {
        "annualizedExcess": round(
            _stats(strategy)["annualizedReturn"] - _stats(other)["annualizedReturn"], 4
        ),
        "monthsAhead": round(float((gap > 0).mean()), 4),
        "tStat": round(t, 2),
        "significant": t >= T_LIMIT,
    }


def run_backtest(
    table: pd.DataFrame, names: list[str], benchmark: str, *, lookback: int, top: int, hold: int,
    cost: float,
) -> dict[str, Any] | None:
    begin = _first_signal(table, names, lookback)
    if begin is None or len([e for e in month_ends(table) if e >= begin]) < MIN_MONTHS:
        return None
    days = table.index[begin + 1 :]

    def series(look: int, count: int | None, start: int = begin) -> tuple[pd.Series, float]:
        values, turnover = _portfolio(table, names, look, count, hold, cost, start)
        return pd.Series(values, index=table.index[-len(values) :]), turnover

    strategy, turnover = series(lookback, top)
    basket, _ = series(lookback, None)
    index = table[benchmark].loc[days]
    index = index / index.iloc[0]
    versus_index, versus_basket = _excess(strategy, index), _excess(strategy, basket)

    middle = len(days) // 2
    halves = [
        {
            "start": part[0].isoformat(),
            "end": part[-1].isoformat(),
            "excessVsBenchmark": _excess(strategy.loc[part], index.loc[part])["annualizedExcess"],
            "excessVsEqualWeight": _excess(strategy.loc[part], basket.loc[part])[
                "annualizedExcess"
            ],
        }
        for part in (days[: middle + 1], days[middle:])
    ]
    # Alle Varianten beginnen am selben Tag, sonst wären sie nicht vergleichbar.
    common = max(filter(None, (_first_signal(table, names, m) for m in (3, 6, 9, 12))))
    shared = table[benchmark].iloc[common + 1 :]
    variants = []
    for look in (3, 6, 9, 12):
        values, _ = series(look, top, common)
        equal, _ = series(look, None, common)
        variants.append(
            {
                "lookbackMonths": look,
                "excessVsBenchmark": _excess(values, shared)["annualizedExcess"],
                "excessVsEqualWeight": _excess(values, equal)["annualizedExcess"],
            }
        )

    years = (days[-1] - days[0]).days / 365.25
    checks = {
        "beatsBenchmark": versus_index["annualizedExcess"] > 0,
        "beatsBenchmarkSignificantly": versus_index["significant"],
        "beatsEqualWeight": versus_basket["annualizedExcess"] > 0,
        "beatsEqualWeightSignificantly": versus_basket["significant"],
        "worksInBothHalves": all(h["excessVsEqualWeight"] > 0 for h in halves),
        "worksForAllLookbacks": all(v["excessVsEqualWeight"] > 0 for v in variants),
    }
    prices = table[names].to_numpy(dtype=float)
    score = momentum(prices, len(prices) - 1, lookback)
    order = [i for i in np.argsort(-score, kind="stable") if not np.isnan(score[i])]
    ends = [i for i, day in enumerate(days) if i in (0, len(days) - 1)
            or (day.year, day.month) != (days[i + 1].year, days[i + 1].month)]
    return {
        "start": days[0].isoformat(),
        "end": days[-1].isoformat(),
        "months": len(_monthly(strategy)),
        "strategy": _stats(strategy) | {"turnoverPerYear": round(turnover / years, 2)},
        "equalWeight": _stats(basket),
        "benchmark": _stats(index),
        "vsBenchmark": versus_index,
        "vsEqualWeight": versus_basket,
        "halves": halves,
        "lookbacks": variants,
        "checks": checks,
        "approved": all(checks.values()),
        "ranking": [
            {"symbol": names[i], "momentum": round(float(score[i]), 4), "selected": rank < top}
            for rank, i in enumerate(order)
        ],
        "series": {
            "dates": [days[i].isoformat() for i in ends],
            "strategy": [round(float(strategy.iloc[i]), 4) for i in ends],
            "equalWeight": [round(float(basket.iloc[i]), 4) for i in ends],
            "benchmark": [round(float(index.iloc[i]), 4) for i in ends],
        },
    }
