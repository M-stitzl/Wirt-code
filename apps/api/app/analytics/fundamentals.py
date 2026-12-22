"""Mehrjahresabschluesse aus den XBRL-Fakten der SEC.

Firmen wechseln ihre XBRL-Tags ueber die Jahre. Deshalb hat jede Zeile eine
Liste von Tags; pro Periode gewinnt der erste Tag, der einen Wert liefert.
Bei mehrfach gemeldeten Perioden zaehlt die juengste Einreichung.
"""
from datetime import date

FLOWS = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
                "RevenuesNetOfInterestExpense"],
    "grossProfit": ["GrossProfit"],
    "operatingIncome": ["OperatingIncomeLoss"],
    "netIncome": ["NetIncomeLoss", "ProfitLoss"],
    "operatingCashFlow": ["NetCashProvidedByUsedInOperatingActivities",
                          "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
              "PaymentsToAcquireOtherPropertyPlantAndEquipment"],
    "costOfRevenue": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"],
}
EPS_TAGS = ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"]
FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A", "10-KT"}


def _days(f) -> int:
    return (date.fromisoformat(f["end"]) - date.fromisoformat(f["start"])).days


def _facts(gaap: dict, tag: str, unit: str) -> dict[tuple[str, str], dict]:
    """(start, end) -> juengster gemeldeter Fakt."""
    best: dict[tuple[str, str], dict] = {}
    for f in gaap.get(tag, {}).get("units", {}).get(unit, []):
        if "start" not in f or f.get("form") not in FORMS:
            continue
        key = (f["start"], f["end"])
        if key not in best or f["filed"] >= best[key]["filed"]:
            best[key] = f
    return best


def _annual(facts: dict) -> dict[str, dict]:
    return {end: {"val": f["val"], "filed": f["filed"], "accn": f["accn"]}
            for (_, end), f in facts.items() if 350 <= _days(f) <= 380}


def _quarterly(facts: dict, derive: bool) -> dict[str, dict]:
    out = {end: {"val": f["val"], "filed": f["filed"], "accn": f["accn"]}
           for (_, end), f in facts.items() if 75 <= _days(f) <= 105}
    if not derive:
        return out
    # Cashflows werden kumuliert gemeldet und Q4 fehlt: Differenzen bilden.
    by_start: dict[str, list[dict]] = {}
    for f in facts.values():
        by_start.setdefault(f["start"], []).append(f)
    for group in by_start.values():
        group.sort(key=lambda f: f["end"])
        for prev, cur in zip(group, group[1:]):
            gap = (date.fromisoformat(cur["end"]) - date.fromisoformat(prev["end"])).days
            if 75 <= gap <= 105 and cur["end"] not in out:
                out[cur["end"]] = {"val": cur["val"] - prev["val"], "filed": cur["filed"],
                                   "accn": cur["accn"]}
    return out


def _merge(gaap: dict, tags: list[str], unit: str, period: str, derive: bool) -> dict[str, dict]:
    merged: dict[str, dict] = {}
    for tag in tags:
        facts = _facts(gaap, tag, unit)
        series = _annual(facts) if period == "annual" else _quarterly(facts, derive)
        for end, item in series.items():
            merged.setdefault(end, item)
    return merged


def _ratio(a, b):
    return None if a is None or not b else round(a / b, 4)


def build_fundamentals(facts: dict, cik: int, period: str, limit: int) -> tuple[list[dict], str | None]:
    gaap = facts.get("facts", {}).get("us-gaap", {})
    series = {k: _merge(gaap, tags, "USD", period, True) for k, tags in FLOWS.items()}
    eps = _merge(gaap, EPS_TAGS, "USD/shares", period, False)
    ends = sorted(set(series["revenue"]) | set(series["netIncome"]), reverse=True)[:limit]
    rows = []
    for end in ends:
        v = {k: s[end]["val"] if end in s else None for k, s in series.items()}
        # Viele Firmen (z. B. Pharma) melden nur Herstellungskosten, keinen Rohertrag.
        derived = v["grossProfit"] is None and None not in (v["revenue"], v["costOfRevenue"])
        if derived:
            v["grossProfit"] = v["revenue"] - v["costOfRevenue"]
        src = series["netIncome"].get(end) or series["revenue"].get(end)
        ocf, capex = v["operatingCashFlow"], v["capex"]
        rows.append({
            "periodEnd": end, **v, "grossProfitDerived": derived,
            "epsDiluted": eps[end]["val"] if end in eps else None,
            "freeCashFlow": ocf - capex if ocf is not None and capex is not None else None,
            "grossMargin": _ratio(v["grossProfit"], v["revenue"]),
            "operatingMargin": _ratio(v["operatingIncome"], v["revenue"]),
            "netMargin": _ratio(v["netIncome"], v["revenue"]),
            "filed": src["filed"],
            "filingUrl": f"https://www.sec.gov/Archives/edgar/data/{cik}/{src['accn'].replace('-', '')}/",
        })
    return rows, max((r["filed"] for r in rows), default=None)
