"""Macht aus den XBRL-Rohdaten der SEC vergleichbare Jahres- und Quartalsabschlüsse und Kennzahlen.

Grundsätze:
- Je Posten gilt der zuletzt gemeldete Wert, damit spätere Korrekturen enthalten sind.
- Wachstum und Differenzen nutzen nur Werte aus derselben Meldung. Sonst vergleicht man
  zum Beispiel einen Konzern vor und nach einer Abspaltung.
- Mit `as_of` zählt nur, was an diesem Tag schon veröffentlicht war (für Backtests).
- Fehlt ein Posten oder ist er nicht eindeutig, bleibt er None. Es wird nichts geschätzt.
- `derived` markiert Werte, die wir aus gemeldeten Werten berechnet haben.
"""

from collections import Counter, defaultdict
from datetime import date, timedelta
from functools import cache
from typing import Any

from analytics.splits import find_share_basis
from providers.sec import filing_url

ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"}
QUARTERLY_FORMS = ANNUAL_FORMS | {"10-Q", "10-Q/A"}

# Bei gleichem Meldedatum gilt die Reihenfolge. "Revenues" steht vorn, weil es die Gesamtsumme
# ist; bei Pfizer enthält "RevenueFromContract..." zum Beispiel nur einen Teil des Umsatzes.
DURATION_TAGS = {
    "revenue": [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
        "RevenuesNetOfInterestExpense",
    ],
    "costOfRevenue": ["CostOfRevenue", "CostOfGoodsAndServicesSold"],
    "researchAndDevelopment": [
        "ResearchAndDevelopmentExpense",
        "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost",
    ],
    "operatingIncome": ["OperatingIncomeLoss"],
    "netIncome": ["NetIncomeLoss"],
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
}
EPS_TAG = "EarningsPerShareDiluted"
SHARES_TAG = "WeightedAverageNumberOfDilutedSharesOutstanding"
BASIC_EPS_TAG = "EarningsPerShareBasic"
BASIC_SHARES_TAG = "WeightedAverageNumberOfSharesOutstandingBasic"
EQUITY_TAG = "StockholdersEquity"
EQUITY_WITH_MINORITY_TAG = "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"
CONTINUING_CASH_FLOW_TAG = "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"
MINORITY_INCOME_TAG = "NetIncomeLossAttributableToNoncontrollingInterest"
# Diese Posten gelten für einen Zeitraum. Zeilen ohne Beginn sind dort Fehler der Firma.
FLOW_TAGS = {tag for tags in DURATION_TAGS.values() for tag in tags} | {
    "GrossProfit",
    "ProfitLoss",
    CONTINUING_CASH_FLOW_TAG,
    MINORITY_INCOME_TAG,
}


class NoFundamentals(Exception):
    """Für diese Firma gibt es keine auswertbaren Abschlüsse."""


def _gap(earlier: str, later: str) -> int:
    return (date.fromisoformat(later) - date.fromisoformat(earlier)).days


def _is_year(days: int) -> bool:
    return 350 <= days <= 380


def _is_quarter(days: int) -> bool:
    # Bei Costco dauert das vierte Quartal 16 bis 17 Wochen.
    return 75 <= days <= 125


def _close(a: float, b: float, tolerance: float) -> bool:
    return abs(a - b) <= tolerance * abs(b)


def _div(a: float | None, b: float | None) -> float | None:
    return a / b if a is not None and b is not None and b > 0 else None


class _Facts:
    """Zugriff auf die Meldungen einer Firma, begrenzt auf den Stand von `as_of`.

    Jede Zeile bekommt `basis`: die Meldungen, aus denen sie stammt. Nur Werte mit gleicher
    Basis sind miteinander vergleichbar.
    """

    def __init__(self, raw: dict, as_of: date | None, quarterly: bool) -> None:
        self.cik = int(raw["cik"])
        self.quarterly = quarterly
        self._gaap = raw.get("facts", {}).get("us-gaap", {})
        self._cutoff = as_of.isoformat() if as_of else "9999-12-31"
        self.currency = self._find_currency()
        self.reports = cache(self._reports)

    def _find_currency(self) -> str:
        units = self._gaap.get("Assets", {}).get("units", {})
        known = {
            unit: [r["end"] for r in rows if r["filed"] <= self._cutoff]
            for unit, rows in units.items()
        }
        known = {unit: ends for unit, ends in known.items() if ends}
        if not known:
            raise NoFundamentals("Keine Abschlüsse nach US-GAAP bei der SEC gefunden")
        # Alibaba bilanziert in CNY und ergänzt je Bericht nur eine Spalte in USD. Die
        # Berichtswährung ist deshalb die mit mehr Einträgen.
        return max(known, key=lambda unit: (max(known[unit]), len(known[unit])))

    def rows(self, tag: str, unit: str | None = None) -> list[dict]:
        rows = self._gaap.get(tag, {}).get("units", {}).get(unit or self.currency, [])
        return sorted((r for r in rows if r["filed"] <= self._cutoff), key=lambda r: r["filed"])

    def _reports(self, tag: str, unit: str | None = None) -> dict[str, list[dict]]:
        """Alle Meldungen je Stichtag, älteste zuerst."""
        forms = QUARTERLY_FORMS if self.quarterly else ANNUAL_FORMS
        fits = _is_quarter if self.quarterly else _is_year
        found: dict[str, list[dict]] = defaultdict(list)
        spans: list[dict] = []
        rows = self.rows(tag, unit)
        if tag in FLOW_TAGS:
            rows = _relabel_year_totals(rows)
        for row in rows:
            if row["form"] not in forms or ("start" not in row and tag in FLOW_TAGS):
                continue
            if "start" not in row or fits(_gap(row["start"], row["end"])):
                found[row["end"]].append({**row, "tag": tag, "basis": (row["accn"],)})
            if "start" in row:
                spans.append(row)
        if self.quarterly and tag in FLOW_TAGS:
            differences = _quarters_from_totals(tag, spans)
            years = {
                (row["end"], row["val"])
                for row in spans
                if _is_year(_gap(row["start"], row["end"])) and row["val"]
            }
            for end in found.keys() | differences.keys():
                # L3Harris hat Jahreswerte versehentlich als Quartal gekennzeichnet.
                direct = [row for row in found[end] if (end, row["val"]) not in years]
                computed = differences.get(end, [])
                if direct and computed and any(end == year_end for year_end, _ in years):
                    a, b = _choose(direct)["val"], _choose(computed)["val"]
                    if abs(a - b) > 0.5 * max(abs(a), abs(b)):
                        direct = computed = []  # Widerspruch, zum Beispiel GE Ende 2016
                found[end] = direct or computed
        return {end: rows for end, rows in found.items() if rows}

    def candidates(self, tags: list[str], end: str) -> list[dict]:
        return [row for tag in tags for row in self.reports(tag).get(end, [])]

    def pick(self, tags: list[str], end: str) -> dict | None:
        return _choose(self.candidates(tags, end))

    def value(self, tag: str, end: str) -> float | None:
        row = self.pick([tag], end)
        return row["val"] if row else None

    def difference(self, tags: list[str], minus: list[str], end: str) -> dict | None:
        """Differenz zweier Posten aus derselben Meldung."""
        others = self.candidates(minus, end)
        # Ein Quartal kann bei einem Posten direkt und beim anderen kumuliert gemeldet sein.
        # Dann genügt es, wenn beide aus demselben Bericht stammen.
        for key in (lambda r: r["basis"], lambda r: r["basis"][0]):
            rows = []
            for row in self.candidates(tags, end):
                other = _choose([o for o in others if key(o) == key(row)], first_tag=True)
                if other:
                    rows.append(
                        {
                            **row,
                            "val": row["val"] - other["val"],
                            "tags": [row["tag"], other["tag"]],
                            "derived": True,
                        }
                    )
            if rows:
                return _choose(rows)
        return None

    def growth(self, tags: list[str], end: str, before: str) -> float | None:
        """Wachstum aus der neuesten Meldung, die beide Zeiträume enthält."""
        rows = []
        for tag in tags:
            old = {row["basis"]: row["val"] for row in self.reports(tag).get(before, [])}
            rows += [
                {**row, "val": row["val"] / old[row["basis"]] - 1}
                for row in self.reports(tag).get(end, [])
                if old.get(row["basis"], 0) > 0
            ]
        best = _choose(rows)
        return best["val"] if best else None

    def per_share(self, tag: str, unit: str, end: str) -> list[dict]:
        """Ohne Differenzen: Je-Aktie-Werte und Aktienzahlen sind nicht additiv."""
        return [r for r in self.reports(tag, unit).get(end, []) if not r.get("derived")]

    def eps_growth(self, end: str, before: str) -> float | None:
        unit = f"{self.currency}/shares"
        old = {row["basis"]: row["val"] for row in self.per_share(EPS_TAG, unit, before)}
        pairs = [
            (row["val"], old[row["basis"]])
            for row in self.per_share(EPS_TAG, unit, end)
            if row["basis"] in old
        ]
        if not pairs or pairs[-1][1] <= 0.005:
            return None
        new_eps, old_eps = pairs[-1]
        growth = new_eps / old_eps - 1
        # Nach einem Split sind die Werte gröber gerundet. Passt eine ältere Meldung in diesen
        # Rundungsbereich, ist sie genauer (Nvidia 2024: 11,93 / 1,74 statt 1,19 / 0,17).
        low = min((new_eps - 0.005) / (old_eps + d) - 1 for d in (0.005, -0.005))
        high = max((new_eps + 0.005) / (old_eps + d) - 1 for d in (0.005, -0.005))
        for new_value, old_value in sorted(pairs, key=lambda pair: -pair[1]):
            if old_value > old_eps and low <= new_value / old_value - 1 <= high:
                return new_value / old_value - 1
        return growth

    def has_minority(self, end: str) -> bool:
        return bool(self.value("MinorityInterest", end))


def _relabel_year_totals(rows: list[dict]) -> list[dict]:
    """L3Harris hat Jahressummen im 10-K als viertes Quartal gekennzeichnet.

    Erkennbar daran, dass der Wert zu den neun Monaten davor plus einem üblichen Quartal passt.
    """
    nine_months = {
        r["end"]: r for r in rows if "start" in r and 250 <= _gap(r["start"], r["end"]) <= 290
    }

    def fixed(row: dict) -> dict:
        if "start" not in row or row["form"] not in ANNUAL_FORMS:
            return row
        if not _is_quarter(_gap(row["start"], row["end"])):
            return row
        before = next(
            (r for end, r in nine_months.items() if abs(_gap(end, row["start"])) <= 5), None
        )
        if before is None or before["val"] <= 0:
            return row
        usual = before["val"] / 3
        if abs(row["val"] - before["val"] - usual) < 0.5 * usual:
            return {**row, "start": before["start"]}
        return row

    return [fixed(row) for row in rows]


def _quarters_from_totals(tag: str, rows: list[dict]) -> dict[str, list[dict]]:
    """Q4 und Cashflows werden meist nur kumuliert gemeldet: Differenzen bilden.

    Beide Werte müssen auf demselben Stand sein. Pfizers Jahresbericht 2020 zeigt den Umsatz
    ohne die abgespaltene Sparte Upjohn, die neun Monate davor enthalten sie noch.
    """
    by_period: dict[tuple[str, str], list[dict]] = defaultdict(list)
    by_report: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_period[row["start"], row["end"]].append(row)
        by_report[row["filed"]].append(row)

    def change(row: dict) -> float:
        """Änderung gegenüber der vorigen Meldung, notfalls am Vergleichswert des Vorjahres."""
        days = _gap(row["start"], row["end"])
        same_length = [
            r
            for r in by_report[row["filed"]]
            if abs(_gap(r["start"], r["end"]) - days) <= 10 and r["end"] <= row["end"]
        ]
        for current in sorted(same_length, key=lambda r: r["end"], reverse=True):
            earlier = [
                r["val"]
                for r in by_period[current["start"], current["end"]]
                if r["filed"] < row["filed"]
            ]
            if earlier:
                return current["val"] / earlier[-1] if earlier[-1] else 1.0
        return 1.0

    found: dict[str, list[dict]] = defaultdict(list)
    by_start: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_start[row["start"]].append(row)
    for group in by_start.values():
        for total in group:
            for before in group:
                if not _is_quarter(_gap(before["end"], total["end"])):
                    continue
                # Nur aufeinanderfolgende Berichte, keine Meldungen aus verschiedenen Jahren.
                if not 0 <= _gap(before["filed"], total["filed"]) <= 200:
                    continue
                total_change = change(total)
                if abs(total_change - 1) > 0.005 and not _close(
                    total_change, change(before), 0.05
                ):
                    continue
                found[total["end"]].append(
                    {
                        **total,
                        "val": total["val"] - before["val"],
                        "tag": tag,
                        "basis": (total["accn"], before["accn"]),
                        "before": before["filed"],
                        "derived": True,
                    }
                )
    return found


def _choose(rows: list[dict], first_tag: bool = False) -> dict | None:
    """Neueste Meldung, bei gleichem Datum die zuerst genannte Bezeichnung.

    Gemeldete Werte gehen berechneten Quartalen vor.
    """
    if not rows:
        return None
    if first_tag:
        rows = [r for r in rows if r["tag"] == rows[0]["tag"]]
    direct = [r for r in rows if "before" not in r]
    if direct:
        return max(direct, key=lambda r: r["filed"])
    return max(rows, key=lambda r: (r["filed"], r["before"]))


def _gross_profit(facts: _Facts, end: str) -> dict | None:
    reported = facts.pick(["GrossProfit"], end)
    computed = facts.difference(DURATION_TAGS["revenue"], DURATION_TAGS["costOfRevenue"], end)
    # Costco 2019: gemeldet ohne Mitgliedsbeiträge, die aber im Umsatz stecken.
    if reported and computed and not _close(reported["val"], computed["val"], 0.01):
        return None
    return reported or computed


def _cash_flow_tags(facts: _Facts, end: str) -> list[str]:
    """Disney meldet zeitweise nur den Cashflow der fortgeführten Geschäfte."""
    total = DURATION_TAGS["operatingCashFlow"]
    return total if facts.candidates(total, end) else [CONTINUING_CASH_FLOW_TAG]


def _net_income(facts: _Facts, end: str) -> dict | None:
    """Gewinn der Aktionäre. `ProfitLoss` enthält auch den Anteil der Minderheiten."""
    row = facts.pick(DURATION_TAGS["netIncome"], end)
    if row:
        return row
    row = facts.difference(["ProfitLoss"], [MINORITY_INCOME_TAG], end)
    if row is None and not facts.has_minority(end):
        row = facts.pick(["ProfitLoss"], end)
    return row


def _equity(facts: _Facts, end: str) -> dict | None:
    """Eigenkapital der Aktionäre, ohne Minderheiten."""
    row = facts.pick([EQUITY_TAG], end)
    if row:
        return row
    if facts.value("MinorityInterest", end) is not None:
        return facts.difference([EQUITY_WITH_MINORITY_TAG], ["MinorityInterest"], end)
    return facts.pick([EQUITY_WITH_MINORITY_TAG], end)


def _add(*rows: dict | None) -> dict | None:
    parts = [row for row in rows if row]
    if not parts:
        return None
    newest = max(parts, key=lambda r: r["filed"])
    tags = [tag for row in parts for tag in row.get("tags", [row["tag"]])]
    return {**newest, "val": sum(r["val"] for r in parts), "tags": tags, "derived": True}


def _total_debt(facts: _Facts, end: str) -> dict | None:
    """Finanzschulden. Ist unklar, was ein Posten umfasst, bleibt es bei None.

    Leasing ist nur enthalten, wenn die Firma es nicht trennt, erkennbar an den `tags`.
    """

    def get(tag: str) -> dict | None:
        return facts.pick([tag], end)

    noncurrent, current = get("LongTermDebtNoncurrent"), get("LongTermDebtCurrent")
    all_current, long_term = get("DebtCurrent"), get("LongTermDebt")
    if not current:
        current = get("LongTermDebtAndCapitalLeaseObligationsCurrent")
    if not noncurrent and not long_term and (current or all_current):
        noncurrent = get("LongTermDebtAndCapitalLeaseObligations")

    short = get("ShortTermBorrowings")
    if not short:
        paper, other = get("CommercialPaper"), get("OtherShortTermBorrowings")
        # Apple meldet denselben Betrag teils unter beiden Namen.
        short = paper if paper and other and paper["val"] == other["val"] else _add(paper, other)
    if short and current and short["val"] == current["val"]:
        short = None  # AMD: derselbe Betrag unter zwei Namen

    if noncurrent and all_current:
        debt = _add(noncurrent, all_current)
    elif noncurrent and current:
        debt = _add(noncurrent, current, short)
    elif noncurrent:
        # Ohne Angabe zum kurzfristigen Teil muss die Gesamtsumme dazu passen, falls es eine gibt.
        debt = _add(noncurrent, short)
        if long_term and not _close(noncurrent["val"], long_term["val"], 0.02):
            debt = None
    elif long_term and all_current:
        # Tesla meldet als LongTermDebt nur den langfristigen Teil, Boeing die Gesamtsumme.
        includes_current = _long_term_debt_includes_current(facts, end)
        if all_current["val"] <= 0.02 * long_term["val"]:
            includes_current = True
        debt = {True: _add(long_term), False: _add(long_term, all_current)}.get(includes_current)
    else:
        debt = _add(long_term, short) if long_term else None

    # Ford meldet unter diesen Namen nur einen Bruchteil: Die Zinsen verraten es.
    interest = _yearly_interest(facts, end)
    if debt and interest and interest > 0.5 * debt["val"] > 0:
        return None
    return debt


def _yearly_interest(facts: _Facts, end: str) -> float | None:
    rows = [
        row
        for row in facts.rows("InterestExpense")
        if "start" in row
        and _is_year(_gap(row["start"], row["end"]))
        and 0 <= _gap(row["end"], end) < 350
    ]
    return max(rows, key=lambda r: (r["end"], r["filed"]))["val"] if rows else None


def _long_term_debt_includes_current(facts: _Facts, end: str) -> bool | None:
    """Vergleicht beide Lesarten mit einer unabhängig gemeldeten Gesamtsumme.

    Quartalsberichte nennen sie oft nicht. Dann gilt, was zuletzt davor belegt war.
    """
    stands = [e for e in facts.reports("LongTermDebt") if e <= end and _gap(e, end) < 400]
    for stand in sorted(stands, reverse=True):
        long_term, current = facts.value("LongTermDebt", stand), facts.value("DebtCurrent", stand)
        totals = [facts.value("DebtInstrumentCarryingAmount", stand)]
        with_leases = facts.value("DebtAndCapitalLeaseObligations", stand)
        if with_leases:
            leases = facts.value("FinanceLeaseLiability", stand) or 0
            totals += [with_leases, with_leases - leases]
        totals = [t for t in totals if t]
        if not totals or not long_term or not current:
            continue
        alone = min(abs(long_term / t - 1) for t in totals)
        summed = min(abs((long_term + current) / t - 1) for t in totals)
        if min(alone, summed) <= 0.035 and max(alone, summed) >= 2.5 * min(alone, summed):
            return alone < summed
    return None


def annual_fundamentals(raw: dict, years: int = 5, as_of: date | None = None) -> dict[str, Any]:
    return _fundamentals(raw, years, as_of, quarterly=False)


def quarterly_fundamentals(
    raw: dict, quarters: int = 8, as_of: date | None = None
) -> dict[str, Any]:
    return _fundamentals(raw, quarters, as_of, quarterly=True)


def _fundamentals(raw: dict, count: int, as_of: date | None, quarterly: bool) -> dict[str, Any]:
    facts = _Facts(raw, as_of, quarterly)
    eps_unit = f"{facts.currency}/shares"
    basis = find_share_basis(
        [
            (facts.rows(SHARES_TAG, "shares"), facts.rows(EPS_TAG, eps_unit)),
            (facts.rows(BASIC_SHARES_TAG, "shares"), facts.rows(BASIC_EPS_TAG, eps_unit)),
        ]
    )

    def item(row: dict | None, factor: float | None = 1.0) -> dict[str, Any] | None:
        if row is None or factor is None:
            return None
        return {
            "value": row["val"] if factor == 1 else row["val"] * factor,
            "tags": row.get("tags", [row["tag"]]),
            "filed": row["filed"],
            "url": filing_url(facts.cik, row["accn"]),
            "derived": row.get("derived", False),
        }

    def per_share_items(end: str, net_income: dict | None) -> dict[str, dict | None]:
        eps, shares = (
            _choose(facts.per_share(tag, unit, end))
            for tag, unit in ((EPS_TAG, eps_unit), (SHARES_TAG, "shares"))
        )
        eps_factor = basis.factor(eps["filed"]) if eps else None
        eps_item = item(eps, 1 / eps_factor if eps_factor else None)
        share_item = item(shares, basis.factor(shares["filed"]) if shares else None)
        if eps_item and share_item and net_income and abs(eps_item["value"]) >= 0.05:
            # Ältere Meldungen nennen die Aktienzahl teils in Tausend statt in Stück.
            scale = net_income["val"] / (eps_item["value"] * share_item["value"] or 1)
            if abs(scale) > 20:
                share_item = None
        return {"epsDiluted": eps_item, "sharesDiluted": share_item}

    ends = sorted(
        {
            end
            for tag in [*DURATION_TAGS["revenue"], *DURATION_TAGS["netIncome"], "ProfitLoss"]
            for end in facts.reports(tag)
        }
    )
    if not ends:
        kind = "Quartalsabschlüsse" if quarterly else "Jahresabschlüsse"
        raise NoFundamentals(f"Keine {kind} bei der SEC gefunden")
    calendar = _FiscalCalendar(facts)

    periods: list[dict[str, Any]] = []
    for end in ends[-count:]:
        net_income = _net_income(facts, end)
        equity = _equity(facts, end)
        items = {name: item(facts.pick(tags, end)) for name, tags in DURATION_TAGS.items()}
        items |= {name: item(facts.pick(tags, end)) for name, tags in INSTANT_TAGS.items()}
        cash_flow_tags = _cash_flow_tags(facts, end)
        items |= {
            "operatingCashFlow": item(facts.pick(cash_flow_tags, end)),
            "netIncome": item(net_income),
            "equity": item(equity),
            "grossProfit": item(_gross_profit(facts, end)),
            "freeCashFlow": item(
                facts.difference(cash_flow_tags, DURATION_TAGS["capitalExpenditure"], end)
            ),
            "totalDebt": item(_total_debt(facts, end)),
            **per_share_items(end, net_income),
        }
        value = {name: entry["value"] if entry else None for name, entry in items.items()}

        # Wachstum immer gegen den gleichen Zeitraum im Vorjahr.
        before = next((e for e in ends if _is_year(_gap(e, end))), None)
        equity_before = _equity(facts, before) if before else None
        average_equity = (
            (equity["val"] + equity_before["val"]) / 2
            if equity and equity_before and equity["val"] > 0 and equity_before["val"] > 0
            else None
        )
        fiscal_year, fiscal_quarter = calendar.label(end)
        periods.append(
            {
                "fiscalYear": fiscal_year,
                "fiscalQuarter": fiscal_quarter if quarterly else None,
                "periodEnd": end,
                "items": items,
                "ratios": {
                    "revenueGrowth": facts.growth(DURATION_TAGS["revenue"], end, before)
                    if before
                    else None,
                    "epsGrowth": facts.eps_growth(end, before) if before else None,
                    "grossMargin": _div(value["grossProfit"], value["revenue"]),
                    "operatingMargin": _div(value["operatingIncome"], value["revenue"]),
                    "netMargin": _div(value["netIncome"], value["revenue"]),
                    "freeCashFlowMargin": _div(value["freeCashFlow"], value["revenue"]),
                    # Ein einzelnes Quartal ergäbe eine irreführend kleine Jahresrendite.
                    "returnOnEquity": None
                    if quarterly
                    else _div(value["netIncome"], average_equity),
                    "debtToEquity": _div(value["totalDebt"], value["equity"]),
                    "currentRatio": _div(value["currentAssets"], value["currentLiabilities"]),
                },
            }
        )
    return {
        "currency": facts.currency,
        "period": "quarterly" if quarterly else "annual",
        "knownAsOf": as_of.isoformat() if as_of else None,
        "splitAdjusted": True,
        "periods": periods[::-1],
    }


class _FiscalCalendar:
    """Ordnet Stichtage dem Geschäftsjahr und Quartal zu.

    Das Feld `fy` der SEC ist bei einzelnen Meldungen falsch (Salesforce, Shopify, Walmart).
    Verlässlich ist erst der Abstand zum Kalenderjahr, den die meisten Meldungen zeigen.
    """

    def __init__(self, facts: _Facts) -> None:
        self._facts = facts
        first: dict[str, dict] = {}
        for tag in ("NetIncomeLoss", "ProfitLoss", *DURATION_TAGS["revenue"]):
            for row in facts.rows(tag):
                if (
                    row["form"] in ANNUAL_FORMS
                    and "start" in row
                    and _is_year(_gap(row["start"], row["end"]))
                    and (row["end"] not in first or row["filed"] < first[row["end"]]["filed"])
                ):
                    first[row["end"]] = row
        self._year_ends = sorted(first)
        votes = Counter(
            self._year(end) - row["fy"]
            for end, row in first.items()
            # Vergleichswerte aus späteren Berichten tragen deren Geschäftsjahr.
            if row.get("fy") and _gap(end, row["filed"]) < 300
        )
        offset = votes.most_common(1)[0][0] if votes else 0
        self._offset = offset if offset in (0, 1) else 0

    @staticmethod
    def _year(end: str) -> int:
        # 52/53-Wochen-Jahre enden teils erst Anfang Januar.
        return (date.fromisoformat(end) - timedelta(days=10)).year

    def label(self, end: str) -> tuple[int | None, int | None]:
        """Geschäftsjahr und Quartal, (None, None) wenn das Geschäftsjahr unbekannt ist."""
        if not self._year_ends:
            return self._reported(end)
        year_end = next((e for e in self._year_ends if e >= end), None)
        if year_end is None:
            last = date.fromisoformat(self._year_ends[-1])
            years = -(-(date.fromisoformat(end) - last).days // 372)
            year_end = (last + timedelta(days=round(365.25 * years))).isoformat()
        quarters_left = round(_gap(end, year_end) / 91.3)
        if not 0 <= quarters_left <= 3:
            return None, None
        return self._year(year_end) - self._offset, 4 - quarters_left

    def _reported(self, end: str) -> tuple[int | None, int | None]:
        """Junge Firmen ohne Jahresbericht: Angabe der ersten Meldung zu diesem Stichtag."""
        rows = [r for r in self._facts.rows("Assets") if r["end"] == end and r.get("fy")]
        quarter = {"Q1": 1, "Q2": 2, "Q3": 3}.get(rows[0].get("fp")) if rows else None
        # Als Vergleichswert in einer späteren Meldung passt die Angabe nicht zum Stichtag.
        if quarter is None or _gap(end, rows[0]["filed"]) > 120:
            return None, None
        return rows[0]["fy"], quarter
