"""Macht aus den XBRL-Rohdaten der SEC vergleichbare Jahres- und Quartalsabschlüsse und Kennzahlen.

Grundsätze:
- Je Posten gilt der zuletzt gemeldete Wert, damit spätere Korrekturen enthalten sind.
- Mit `as_of` zählt nur, was an diesem Tag schon veröffentlicht war (für Backtests).
- Fehlt ein Posten, bleibt er None. Es wird nichts geschätzt.
- `derived` markiert Werte, die wir aus gemeldeten Werten berechnet haben.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from itertools import pairwise
from typing import Any

from providers.sec import filing_url

ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"}
QUARTERLY_FORMS = ANNUAL_FORMS | {"10-Q", "10-Q/A"}

# Reihenfolge = Priorität. "Revenues" steht vorn, weil es die Gesamtsumme ist; bei Pfizer
# enthält "RevenueFromContract..." zum Beispiel nur einen Teil des Umsatzes.
DURATION_TAGS = {
    "revenue": [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
        "RevenuesNetOfInterestExpense",
    ],
    "costOfRevenue": ["CostOfRevenue", "CostOfGoodsAndServicesSold"],
    "grossProfit": ["GrossProfit"],
    "researchAndDevelopment": [
        "ResearchAndDevelopmentExpense",
        "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost",
    ],
    "operatingIncome": ["OperatingIncomeLoss"],
    "netIncome": ["NetIncomeLoss", "ProfitLoss"],
    "operatingCashFlow": ["NetCashProvidedByUsedInOperatingActivities"],
    "capitalExpenditure": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsToAcquireOtherPropertyPlantAndEquipment",  # Eli Lilly
    ],
}
INSTANT_TAGS = {
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
    "currentAssets": ["AssetsCurrent"],
    "totalAssets": ["Assets"],
    "currentLiabilities": ["LiabilitiesCurrent"],
    "totalLiabilities": ["Liabilities"],
    "equity": ["StockholdersEquity"],
}
EPS_TAG = "EarningsPerShareDiluted"
SHARES_TAG = "WeightedAverageNumberOfDilutedSharesOutstanding"


class NoFundamentals(Exception):
    """Für diese Firma gibt es keine auswertbaren Abschlüsse."""


@dataclass(frozen=True)
class Split:
    """Aktiensplit: Werte aus Meldungen vor `first_filed` zählen noch alte Aktien."""

    first_filed: str
    ratio: float


def _days(row: dict) -> int:
    return (date.fromisoformat(row["end"]) - date.fromisoformat(row["start"])).days


def _is_year(row: dict) -> bool:
    return "start" in row and 350 <= _days(row) <= 380


def _is_quarter(days: int) -> bool:
    return 75 <= days <= 105


def _gap(earlier: str, later: str) -> int:
    return (date.fromisoformat(later) - date.fromisoformat(earlier)).days


class _Facts:
    def __init__(self, raw: dict, as_of: date | None) -> None:
        self.cik = int(raw["cik"])
        self._gaap = raw.get("facts", {}).get("us-gaap", {})
        self._cutoff = as_of.isoformat() if as_of else "9999-12-31"
        self.currency = self._find_currency()

    def _find_currency(self) -> str:
        units = self._gaap.get("Assets", {}).get("units", {})
        newest = {
            unit: max((r["end"] for r in rows if r["filed"] <= self._cutoff), default="")
            for unit, rows in units.items()
        }
        if not any(newest.values()):
            raise NoFundamentals("Keine Abschlüsse nach US-GAAP bei der SEC gefunden")
        return max(newest, key=lambda unit: (newest[unit], unit == "USD"))

    def rows(self, tag: str, unit: str) -> list[dict]:
        rows = self._gaap.get(tag, {}).get("units", {}).get(unit, [])
        return [r for r in rows if r["filed"] <= self._cutoff]

    def annual(self, tag: str, unit: str, instant: bool = False) -> dict[str, dict]:
        """Zuletzt gemeldeter Wert je Stichtag, nur aus Jahresberichten."""
        latest: dict[str, dict] = {}
        for row in sorted(self.rows(tag, unit), key=lambda r: r["filed"]):
            fits = "start" not in row if instant else _is_year(row)
            if row["form"] in ANNUAL_FORMS and fits:
                latest[row["end"]] = row
        return latest

    def quarterly(
        self, tag: str, unit: str, instant: bool = False, additive: bool = True
    ) -> dict[str, dict]:
        """Wert je Quartalsende. Q4 und Cashflows werden meist nur kumuliert gemeldet; bei
        `additive` ergibt sich das Quartal dann als Differenz zweier kumulierter Werte."""
        rows = [r for r in self.rows(tag, unit) if r["form"] in QUARTERLY_FORMS]
        rows.sort(key=lambda r: r["filed"])
        if instant:
            return {r["end"]: r for r in rows if "start" not in r}
        rows = [r for r in rows if "start" in r]
        found = {r["end"]: r for r in rows if _is_quarter(_days(r))}
        if not additive:
            return found

        by_start: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            by_start[row["start"]].append(row)
        for group in by_start.values():
            for end in {r["end"] for r in group} - found.keys():
                # Erste Meldung und der damals bekannte Vorwert: So mischen sich keine
                # Zahlen von vor und nach einer späteren Korrektur.
                total = next(r for r in group if r["end"] == end)
                before = [
                    r
                    for r in group
                    if r["filed"] <= total["filed"] and _is_quarter(_gap(r["end"], end))
                ]
                if before:
                    value = total["val"] - before[-1]["val"]
                    found[end] = {**total, "val": value, "derived": True}
        return found


def _split_ratio(old: float, new: float) -> float | None:
    """Liefert das Splitverhältnis, wenn sich die Aktienzahl eines Zeitraums so ändert."""
    if old <= 0 or new <= 0:
        return None
    ratio = new / old
    for candidate in (1.5, *range(2, 51)):
        if abs(ratio / candidate - 1) < 0.01:
            return float(candidate)
        if abs(ratio * candidate - 1) < 0.01:
            return 1 / candidate
    return None


def find_splits(rows: list[dict]) -> list[Split]:
    """Erkennt Splits daran, dass derselbe Zeitraum später mit anderer Aktienzahl gemeldet wird."""
    periods: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        if "start" in row:
            periods[(row["start"], row["end"])].append(row)

    found: list[tuple[str, str, float]] = []  # (letzte alte Meldung, erste neue Meldung, Faktor)
    for reports in periods.values():
        reports.sort(key=lambda r: r["filed"])
        for old, new in pairwise(reports):
            ratio = _split_ratio(old["val"], new["val"])
            if ratio:
                found.append((old["filed"], new["filed"], ratio))

    # Derselbe Split taucht in vielen Zeiträumen auf: überlappende Fenster zusammenfassen.
    merged: list[tuple[str, str, float]] = []
    for low, high, ratio in sorted(found, key=lambda item: item[1]):
        for i, (m_low, m_high, m_ratio) in enumerate(merged):
            if m_ratio == ratio and low < m_high and m_low < high:
                merged[i] = (max(low, m_low), min(high, m_high), ratio)
                break
        else:
            merged.append((low, high, ratio))
    return [Split(high, ratio) for _, high, ratio in merged]


def _split_factor(filed: str, splits: list[Split]) -> float:
    factor = 1.0
    for split in splits:
        if filed < split.first_filed:
            factor *= split.ratio
    return factor


def _div(a: float | None, b: float | None) -> float | None:
    return a / b if a is not None and b is not None and b > 0 else None


def _growth(new: float | None, old: float | None) -> float | None:
    ratio = _div(new, old)
    return ratio - 1 if ratio is not None else None


def annual_fundamentals(raw: dict, years: int = 5, as_of: date | None = None) -> dict[str, Any]:
    return _fundamentals(raw, years, as_of, quarterly=False)


def quarterly_fundamentals(
    raw: dict, quarters: int = 8, as_of: date | None = None
) -> dict[str, Any]:
    return _fundamentals(raw, quarters, as_of, quarterly=True)


def _fundamentals(raw: dict, count: int, as_of: date | None, quarterly: bool) -> dict[str, Any]:
    facts = _Facts(raw, as_of)
    money = facts.currency

    def item(row: dict, tags: list[str], value: float | None = None) -> dict[str, Any]:
        return {
            "value": row["val"] if value is None else value,
            "tags": tags,
            "filed": row["filed"],
            "url": filing_url(facts.cik, row["accn"]),
            "derived": row.get("derived", False),
        }

    def reported(tag: str, unit: str, instant: bool = False, additive: bool = True) -> dict:
        if quarterly:
            return facts.quarterly(tag, unit, instant, additive)
        return facts.annual(tag, unit, instant)

    series: dict[str, dict[str, dict]] = {}
    for names, instant in ((DURATION_TAGS, False), (INSTANT_TAGS, True)):
        for name, tags in names.items():
            series[name] = {}
            for tag in tags:
                for end, row in reported(tag, money, instant).items():
                    series[name].setdefault(end, item(row, [tag]))

    splits = find_splits(facts.rows(SHARES_TAG, "shares"))
    series["epsDiluted"] = {
        end: item(row, [EPS_TAG], row["val"] / _split_factor(row["filed"], splits))
        for end, row in reported(EPS_TAG, f"{money}/shares", additive=False).items()
    }
    series["sharesDiluted"] = {
        end: item(row, [SHARES_TAG], row["val"] * _split_factor(row["filed"], splits))
        for end, row in reported(SHARES_TAG, "shares", additive=False).items()
    }

    def combine(first: dict | None, second: dict | None, sign: int) -> dict | None:
        if not first or not second:
            return None
        newest = max(first, second, key=lambda i: i["filed"])
        return {
            **newest,
            "value": first["value"] + sign * second["value"],
            "tags": first["tags"] + second["tags"],
            "derived": True,
        }

    def instant_item(tag: str, end: str) -> dict | None:
        row = reported(tag, money, instant=True).get(end)
        return item(row, [tag]) if row else None

    def total_debt(end: str) -> dict | None:
        """Finanzschulden ohne Leasing."""
        noncurrent = instant_item("LongTermDebtNoncurrent", end)
        all_current = combine(noncurrent, instant_item("DebtCurrent", end), 1)
        if all_current:
            return all_current
        long_term = (
            combine(noncurrent, instant_item("LongTermDebtCurrent", end), 1)
            or instant_item("LongTermDebt", end)
            or noncurrent
        )
        short = instant_item("ShortTermBorrowings", end) or instant_item("CommercialPaper", end)
        return combine(long_term, short, 1) or long_term

    ends = sorted(set(series["revenue"]) | set(series["netIncome"]))
    if not ends:
        kind = "Quartalsabschlüsse" if quarterly else "Jahresabschlüsse"
        raise NoFundamentals(f"Keine {kind} bei der SEC gefunden")

    periods: list[dict[str, Any]] = []
    # Ein Jahr mehr berechnen, damit auch der älteste gezeigte Zeitraum Wachstumsraten hat.
    for end in ends[-(count + (4 if quarterly else 1)) :]:
        items = {name: values.get(end) for name, values in series.items()}
        if items["grossProfit"] is None:
            items["grossProfit"] = combine(items["revenue"], items["costOfRevenue"], -1)
        items["freeCashFlow"] = combine(
            items["operatingCashFlow"], items["capitalExpenditure"], -1
        )
        items["totalDebt"] = total_debt(end)
        value = {name: entry["value"] if entry else None for name, entry in items.items()}

        # Wachstum immer gegen den gleichen Zeitraum im Vorjahr.
        previous = next((p for p in periods if 350 <= _gap(p["periodEnd"], end) <= 380), None)
        before = (
            {name: entry["value"] if entry else None for name, entry in previous["items"].items()}
            if previous
            else {}
        )
        equity, equity_before = value["equity"], before.get("equity")
        average_equity = (
            (equity + equity_before) / 2
            if equity is not None and equity_before is not None
            and equity > 0 and equity_before > 0
            else None
        )
        if quarterly:
            fiscal_year, fiscal_quarter = _fiscal_quarter(facts, end)
        else:
            fiscal_year, fiscal_quarter = _fiscal_year(facts, end), None
        periods.append(
            {
                "fiscalYear": fiscal_year,
                "fiscalQuarter": fiscal_quarter,
                "periodEnd": end,
                "items": items,
                "ratios": {
                    "revenueGrowth": _growth(value["revenue"], before.get("revenue")),
                    "epsGrowth": _growth(value["epsDiluted"], before.get("epsDiluted")),
                    "grossMargin": _div(value["grossProfit"], value["revenue"]),
                    "operatingMargin": _div(value["operatingIncome"], value["revenue"]),
                    "netMargin": _div(value["netIncome"], value["revenue"]),
                    "freeCashFlowMargin": _div(value["freeCashFlow"], value["revenue"]),
                    # Ein einzelnes Quartal ergäbe eine irreführend kleine Jahresrendite.
                    "returnOnEquity": None
                    if quarterly
                    else _div(value["netIncome"], average_equity),
                    "debtToEquity": _div(value["totalDebt"], equity),
                    "currentRatio": _div(value["currentAssets"], value["currentLiabilities"]),
                },
            }
        )
    return {
        "currency": money,
        "period": "quarterly" if quarterly else "annual",
        "splitAdjusted": True,
        "periods": periods[-count:][::-1],
    }


def _fiscal_year(facts: _Facts, end: str) -> int:
    """Geschäftsjahr laut Firma: das `fy` der ersten Meldung, die mit diesem Stichtag endet."""
    year = int(end[:4])
    rows = [
        r
        for r in facts.rows("Assets", facts.currency)
        if r["end"] == end and r["form"] in ANNUAL_FORMS and r.get("fy")
    ]
    if rows:
        reported = min(rows, key=lambda r: r["filed"])["fy"]
        if reported in (year - 1, year):
            return reported
    return year


def _fiscal_quarter(facts: _Facts, end: str) -> tuple[int | None, int | None]:
    """Geschäftsjahr und Quartal laut der ersten Meldung zu diesem Stichtag."""
    rows = [
        r
        for r in facts.rows("Assets", facts.currency)
        if r["end"] == end and r["form"] in QUARTERLY_FORMS and r.get("fy")
    ]
    first = min(rows, key=lambda r: r["filed"], default=None)
    # Steht der Stichtag nur als Vergleichswert in einer späteren Meldung, passt `fp` nicht.
    if first is None or _gap(end, first["filed"]) > 120:
        return None, None
    if first["form"] in ANNUAL_FORMS:
        return _fiscal_year(facts, end), 4
    quarter = {"Q1": 1, "Q2": 2, "Q3": 3}.get(first.get("fp"))
    return (first["fy"], quarter) if quarter else (None, None)
