"""Papierdepot: Was wurde aus den festgehaltenen Ranglisten von IDEA?

Gekauft wird zum Schlusskurs des ersten Handelstags nach dem Festhalten, gehalten werden die
besten fünf Aktien zu gleichen Teilen acht Wochen lang.
"""

from datetime import date, datetime
from statistics import mean
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

TOP = 5
HOLD_DAYS = 40  # Handelstage, also acht Wochen
COST = 0.001
MIN_FINISHED = 8
NEW_YORK = ZoneInfo("America/New_York")


def evaluate(snapshot: dict[str, Any], table: pd.DataFrame, benchmark: str) -> dict[str, Any]:
    recorded = datetime.fromisoformat(snapshot["created_at"])
    # Beides zählt: Wer nachts oder am Wochenende festhält, kauft trotzdem erst danach.
    known = max(date.fromisoformat(snapshot["day"]), recorded.astimezone(NEW_YORK).date())
    ranked = sorted(
        (row for row in snapshot["data"]["ideas"] if row["rank"] is not None),
        key=lambda row: row["rank"],
    )
    result: dict[str, Any] = {
        "week": snapshot["week"],
        "recordedAt": recorded,
        "status": "waiting",
        "entryDate": None, "lastDate": None, "daysHeld": 0,
        "top": None, "wholeList": None, "benchmark": None,
        "excessVsBenchmark": None, "excessVsWholeList": None, "rankCorrelation": None,
        "picks": [{"symbol": r["symbol"], "rank": r["rank"], "score": r["score"], "return": None}
                  for r in ranked[:TOP]],
        "withoutPrices": [],
    }
    entry = next((i for i, day in enumerate(table.index) if day > known), None)
    if entry is None:
        return result
    end = min(entry + HOLD_DAYS, len(table) - 1)
    # Der letzte Tag kann noch laufen: fertig ist ein Eintrag erst, wenn danach ein Tag folgt.
    finished = entry + HOLD_DAYS < len(table) - 1

    # Fällt eine Aktie weg, bleibt ihr letzter Kurs stehen.
    window = table.iloc[entry : end + 1].ffill()
    gross = window.iloc[-1] / window.iloc[0]
    names = [r["symbol"] for r in ranked]
    usable = [s for s in names if s in gross.index and not pd.isna(gross[s])]
    result["withoutPrices"] = [s for s in names if s not in usable]
    picks = [p["symbol"] for p in result["picks"] if p["symbol"] in usable]
    result |= {
        "status": "finished" if finished else "running",
        "entryDate": table.index[entry].isoformat(),
        "lastDate": table.index[end].isoformat(),
        "daysHeld": end - entry,
    }
    if not picks:
        return result
    kept = (1 - COST) ** (2 if finished else 1)

    def after_costs(symbols: list[str]) -> float:
        return float(gross[symbols].mean()) * kept - 1

    top, whole, index = after_costs(picks), after_costs(usable), float(gross[benchmark]) - 1
    correlation = None
    if len(usable) >= 5 and end > entry:
        scores = pd.Series({r["symbol"]: r["score"] for r in ranked})[usable]
        value = scores.rank().corr(gross[usable].rank())
        correlation = None if pd.isna(value) else round(float(value), 2)
    for pick in result["picks"]:
        if pick["symbol"] in usable:
            pick["return"] = round(float(gross[pick["symbol"]]) - 1, 4)
    return result | {
        "top": round(top, 4),
        "wholeList": round(whole, 4),
        "benchmark": round(index, 4),
        "excessVsBenchmark": round(top - index, 4),
        "excessVsWholeList": round(top - whole, 4),
        "rankCorrelation": correlation,
    }


def summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Nur abgeschlossene Einträge zählen, laufende sagen noch nichts."""
    done = [r for r in results if r["status"] == "finished" and r["top"] is not None]

    def average(key: str) -> float | None:
        known = [r[key] for r in done if r[key] is not None]
        return round(mean(known), 4) if known else None

    return {
        "recorded": len(results),
        "finished": len(done),
        "enough": len(done) >= MIN_FINISHED,
        "averageExcessVsBenchmark": average("excessVsBenchmark"),
        "averageExcessVsWholeList": average("excessVsWholeList"),
        "shareAheadOfBenchmark": round(mean(r["excessVsBenchmark"] > 0 for r in done), 4)
        if done
        else None,
        "averageRankCorrelation": average("rankCorrelation"),
    }
