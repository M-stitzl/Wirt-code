"""Rangliste je Sektor (IDEA): fünf Bausteine mit den Startgewichten aus dem Projektplan.

Jeder Baustein ist ein Rang innerhalb des Sektors von 0 bis 100, keine Prognose. Fehlt ein
Baustein, zählen die übrigen anteilig; fehlt zu viel, bekommt die Aktie keinen Rang.
"""

import math
from datetime import date, timedelta
from statistics import mean, median
from typing import Any

import pandas as pd

WEIGHTS = {"valuation": 0.25, "momentum": 0.25, "earnings": 0.20, "catalyst": 0.20, "risk": 0.10}
LABELS = {
    "valuation": "Bewertung", "momentum": "Momentum", "earnings": "Gewinndynamik",
    "catalyst": "Kurstreiber", "risk": "Risiko",
}
MIN_COVERAGE = 0.6
MOMENTUM_DAYS = 126
CATALYST_DAYS = 56
STRONG, WEAK = 70, 30
IMPLAUSIBLE_GAP = 0.75
HIGH_DEBT = 0.25  # Anteil am Börsenwert


def percentiles(values: dict[str, float | None]) -> dict[str, float | None]:
    """Rang von 0 (niedrigster Wert) bis 100; gleiche Werte teilen sich den Rang."""
    known = {k: v for k, v in values.items() if v is not None}
    if len(known) < 3:
        return dict.fromkeys(values)
    result: dict[str, float | None] = {}
    for key, value in values.items():
        if value is None:
            result[key] = None
            continue
        below = sum(v < value for v in known.values())
        same = sum(v == value for v in known.values()) - 1
        result[key] = 100 * (below + same / 2) / (len(known) - 1)
    return result


def _average(*parts: float | None) -> float | None:
    known = [p for p in parts if p is not None]
    return mean(known) if known else None


def price_facts(table: pd.DataFrame, symbol: str, benchmark: str) -> dict[str, Any]:
    """Momentum gegenüber dem ETF und Schwankung des letzten Jahres."""
    closes, index = table[symbol], table[benchmark]
    facts: dict[str, Any] = {"momentum": None, "volatility": None, "momentumTurnsAt": None}
    if len(table) > MOMENTUM_DAYS:
        now, before = closes.iloc[-1], closes.iloc[-1 - MOMENTUM_DAYS]
        market = index.iloc[-1] / index.iloc[-1 - MOMENTUM_DAYS]
        if not (math.isnan(now) or math.isnan(before)):
            facts["momentum"] = float(now / before - market)
            # Unter diesem Kurs wäre die Aktie schwächer gelaufen als der ETF.
            facts["momentumTurnsAt"] = float(before * market)
    daily = closes.iloc[-253:].pct_change(fill_method=None).dropna()
    if len(daily) >= 200:
        facts["volatility"] = float(daily.std() * math.sqrt(252))
    return facts


def earnings_facts(outlook: dict[str, Any] | None) -> dict[str, float | None]:
    """Mittlere Gewinnüberraschung und Änderung der Analystenmeinung in drei Monaten."""
    outlook = outlook or {}
    # Bei Gewinnen nahe null explodieren die Prozentwerte, deshalb die Grenze von 50 %.
    surprises = [max(-0.5, min(0.5, s)) for s in outlook.get("surprises") or []]
    opinions = outlook.get("recommendations") or {}

    def score(row: dict[str, int] | None) -> float | None:
        points = {"strongBuy": 2, "buy": 1, "hold": 0, "sell": -1, "strongSell": -2}
        count = sum(row[k] for k in points) if row else 0
        return sum(row[k] * p for k, p in points.items()) / count if count else None

    now, before = score(opinions.get("0m")), score(opinions.get("-3m"))
    return {
        "surprise": mean(surprises) if surprises else None,
        "revision": None if now is None or before is None else now - before,
    }


def catalyst(outlook: dict[str, Any] | None, today: date) -> dict[str, Any] | None:
    """Nächste Quartalszahlen, wenn sie in den kommenden acht Wochen liegen."""
    found = (outlook or {}).get("nextEarnings")
    if not found or not today <= found["date"] <= today + timedelta(days=CATALYST_DAYS):
        return None
    return {
        "type": "earnings",
        "date": found["date"].isoformat(),
        "confirmed": not found["estimated"],
        "source": "yfinance",
    }


def scenarios(valuation: dict[str, Any] | None) -> dict[str, Any] | None:
    """Drei Fälle aus der Bewertung. Wahrscheinlichkeiten bleiben leer, bis die Rangliste
    ihren Nutzen belegt hat; stattdessen steht da, welche Chance nötig wäre."""
    methods = [m for m in (valuation or {}).get("footballField", []) if m["mid"] is not None]
    if not methods:
        return None
    price = valuation["price"]
    values = {k: round(median(m[k] for m in methods), 2) for k in ("low", "mid", "high")}
    low, high = values["low"], values["high"]
    # Nur sinnvoll, wenn der Kurs zwischen schlechtem und gutem Fall liegt.
    needed = round((price - low) / (high - low), 4) if low < price < high else None
    return {
        **{
            name: {"value": values[k], "return": round(values[k] / price - 1, 4),
                   "probability": None}
            for name, k in (("bad", "low"), ("base", "mid"), ("good", "high"))
        },
        "expectedReturn": None,
        "breakEvenProbability": needed,
        "methods": [m["method"] for m in methods],
    }


def _percent(value: float) -> str:
    return f"{value * 100:+.0f} %".replace("-", "−")


def _arguments(
    row: dict[str, Any], places: dict[str, float | None]
) -> tuple[list[str], list[str]]:
    """Was für und was gegen die Aktie spricht. `places`: Rang je Einzelwert im Sektor."""
    facts, cases = row["facts"], row["scenarios"]
    up, down = [], []

    def add(key: str, text: str, good: bool = True, bad: bool = True) -> None:
        """Ein guter Rang allein reicht nicht: Der Wert selbst muss auch gut sein."""
        place = places[key]
        if place is not None and place >= STRONG and good:
            up.append(text)
        elif place is not None and place <= WEAK and bad:
            down.append(text)

    if cases:
        gap = cases["base"]["return"]
        text = f"Der Basiswert liegt {_percent(gap)} zum Kurs"
        if cases["good"]["return"] <= 0:
            down.append(text + ", selbst im guten Fall liegt er darunter.")
        elif gap <= 0:
            down.append(text + ": rechnerisch zu teuer.")
        else:
            add("valuation", text + ".", bad=False)
        if abs(gap) > IMPLAUSIBLE_GAP:
            down.append("Der Abstand zum Kurs ist so groß, dass eher die Annahmen nicht passen. "
                        "Bitte in VAL prüfen.")
    if (gain := facts["momentum"]) is not None:
        add("momentum", f"{_percent(gain)} gegenüber dem ETF in sechs Monaten.", gain > 0, gain < 0)
    if (surprise := facts["surprise"]) is not None:
        text = f"Gewinn im Schnitt {_percent(surprise)} zur Erwartung der Analysten"
        add("surprise", text + ".", surprise > 0, surprise <= 0)
        add("surprise", text + ", weniger als bei den meisten der Liste.", False, surprise > 0)
    if (change := facts["revision"]) is not None:
        trend = "besser" if change > 0 else "schlechter"
        add("revision", f"Analysten sind {trend} gestimmt als vor drei Monaten.", change > 0,
            change < 0)
    if facts["volatility"] is not None:
        size = f"{facts['volatility'] * 100:.0f} % Schwankung pro Jahr"
        add("volatility", f"Ruhiger als die meisten der Liste: {size}.", bad=False)
        add("volatility", f"Starke Ausschläge: {size}.", good=False)
    if (debt := facts["netDebtToMarketCap"]) is not None:
        add("debt", f"Hohe Schulden: netto {debt * 100:.0f} % des Börsenwerts.", False, debt > HIGH_DEBT)
    event = row["catalyst"]
    if row["scores"]["catalyst"] is not None:
        if event is None:
            down.append("Kein bekannter Termin in den nächsten acht Wochen.")
        elif not event["confirmed"]:
            down.append(f"Der Termin am {event['date']} ist nur geschätzt.")
    missing = [LABELS[k] for k, v in row["scores"].items() if v is None]
    if missing:
        down.append(f"Ohne Daten, daher nicht bewertet: {', '.join(missing)}.")
    return up, down


def _refuted_by(row: dict[str, Any], valuation: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Messbare Punkte, an denen ein Argument für die Aktie wegfällt."""
    points = []
    facts = row["facts"]
    if facts["momentum"] is not None and facts["momentum"] > 0:
        level = round(facts["momentumTurnsAt"], 2)
        points.append({
            "type": "price", "value": level,
            "text": f"Unter {level:.2f} $ ist der Vorsprung vor dem ETF weg (Stand heute).",
        })
    dcf = (valuation or {}).get("dcf")
    if dcf and dcf["impliedGrowth"] is not None and dcf["perShare"] > valuation["price"]:
        points.append({
            "type": "revenueGrowth", "value": dcf["impliedGrowth"],
            "text": f"Wächst der Umsatz weniger als {_percent(dcf['impliedGrowth'])} pro Jahr, "
                    "ist die Aktie nach dem DCF nicht mehr günstig.",
        })
    return points


def rank_ideas(
    table: pd.DataFrame,
    benchmark: str,
    companies: dict[str, dict[str, Any]],
    today: date,
) -> list[dict[str, Any]]:
    """`companies`: je Symbol name, valuation, valuationMissing, outlook, dollarVolume."""
    rows = {}
    for symbol, company in companies.items():
        valuation = company["valuation"]
        cap = company["marketCap"]
        debt = valuation["inputs"]["netDebt"] if valuation else None
        reserves = valuation["inputs"]["securities"] if valuation else None
        leverage = None
        if debt and cap:
            leverage = (debt["value"] - (reserves["value"] if reserves else 0)) / cap
        rows[symbol] = {
            "symbol": symbol,
            "name": company["name"],
            "price": round(float(table[symbol].dropna().iloc[-1]), 2),
            "facts": price_facts(table, symbol, benchmark)
            | earnings_facts(company["outlook"])
            | {"dollarVolume": company["dollarVolume"], "netDebtToMarketCap": leverage},
            "catalyst": catalyst(company["outlook"], today),
            "scenarios": scenarios(valuation),
            "valuationUnavailable": company["valuationMissing"],
        }

    def ranked(pick: Any, sign: int = 1) -> dict[str, float | None]:
        raw = {s: pick(r) for s, r in rows.items()}
        return percentiles({s: None if v is None else sign * v for s, v in raw.items()})

    value = ranked(lambda r: r["scenarios"] and r["scenarios"]["base"]["return"])
    momentum = ranked(lambda r: r["facts"]["momentum"])
    surprise = ranked(lambda r: r["facts"]["surprise"])
    revision = ranked(lambda r: r["facts"]["revision"])
    calm = ranked(lambda r: r["facts"]["volatility"], -1)
    liquid = ranked(lambda r: r["facts"]["dollarVolume"])
    solid = ranked(lambda r: r["facts"]["netDebtToMarketCap"], -1)

    for symbol, row in rows.items():
        event = row["catalyst"]
        scores = {
            "valuation": value[symbol],
            "momentum": momentum[symbol],
            "earnings": _average(surprise[symbol], revision[symbol]),
            # Volle Punkte nur für bestätigte Termine. Ohne Terminabfrage fehlt der Baustein.
            "catalyst": None if companies[symbol]["outlook"] is None
            else 0.0 if event is None else 100.0 if event["confirmed"] else 50.0,
            "risk": _average(calm[symbol], liquid[symbol], solid[symbol]),
        }
        coverage = sum(WEIGHTS[k] for k, v in scores.items() if v is not None)
        total = None
        if coverage >= MIN_COVERAGE - 1e-9:
            total = sum(WEIGHTS[k] * v for k, v in scores.items() if v is not None) / coverage
            total = round(total, 1)
        row["scores"] = {k: None if v is None else round(v, 1) for k, v in scores.items()}
        row["coverage"], row["score"] = round(coverage, 2), total
        row["reasons"], row["counterarguments"] = _arguments(
            row,
            {"valuation": value[symbol], "momentum": momentum[symbol],
             "surprise": surprise[symbol], "revision": revision[symbol],
             "volatility": calm[symbol], "debt": solid[symbol]},
        )
        row["refutedBy"] = _refuted_by(row, companies[symbol]["valuation"])
        row["facts"] = {k: None if v is None else round(v, 4) for k, v in row["facts"].items()}

    order = sorted(rows.values(), key=lambda r: (r["score"] is None, -(r["score"] or 0)))
    return [
        {"rank": None if row["score"] is None else place, **row}
        for place, row in enumerate(order, 1)
    ]
