"""Fälle aus dem Review, mit gekürzten Originaldaten der SEC (Stand Dezember 2026)."""

import json
from datetime import date
from pathlib import Path

import pytest

from analytics.fundamentals import annual_fundamentals, quarterly_fundamentals

DATA = Path(__file__).parent / "data"
SYMBOLS = sorted(path.stem for path in DATA.glob("*.json"))


def load(symbol):
    return json.loads((DATA / f"{symbol}.json").read_text(encoding="utf-8"))


def lookup(symbol, end, name, **options):
    result = annual_fundamentals(load(symbol), 10, **options)
    period = next(p for p in result["periods"] if p["periodEnd"] == end)
    if name in period["ratios"]:
        return period["ratios"][name]
    return period["items"][name] and period["items"][name]["value"]


@pytest.mark.parametrize(("symbol", "end", "name", "expected"), [
    # LongTermDebt ohne kurzfristigen Teil (Tesla), mit (Boeing), nur ein Bruchteil (Ford)
    ("TSLA", "2023-12-31", "totalDebt", 4657e6),
    ("BA", "2025-12-31", "totalDebt", 53848e6),
    ("F", "2020-12-31", "totalDebt", None),
    # Vorjahr nach Abspaltung nur teilweise angepasst: 58.100 / 56.469 aus einer Meldung
    ("GE", "2022-12-31", "revenueGrowth", 0.0289),
    ("GE", "2022-12-31", "freeCashFlow", 5255e6),
    # Splits: 20:1 nur am Gewinn je Aktie erkennbar, 1:10 zusammen mit einer Fusion
    ("GOOGL", "2019-12-31", "epsDiluted", 2.458),
    ("GOOGL", "2020-12-31", "epsGrowth", 58.61 / 49.16 - 1),
    ("SIRI", "2022-12-31", "epsGrowth", 0.31 / 0.32 - 1),
    ("SIRI", "2021-12-31", "epsDiluted", None),
    ("SIRI", "2021-12-31", "sharesDiluted", None),
    # Berichtswährung CNY, USD ist nur Umrechnung
    ("BABA", "2023-03-31", "revenueGrowth", 868687 / 853062 - 1),
    # Eigenkapital nur einschließlich Minderheiten gemeldet
    ("AVGO", "2026-11-01", "equity", 112488e6),
    # Gewinn der Aktionäre: ProfitLoss -8.162 abzüglich 20 für Minderheiten
    ("F", "2025-12-31", "netIncome", -8182e6),
])
def test_reviewed_cases(symbol, end, name, expected):
    found = lookup(symbol, end, name)
    assert found == (None if expected is None else pytest.approx(expected, rel=2e-3))


def test_reporting_currency():
    assert annual_fundamentals(load("BABA"))["currency"] == "CNY"


@pytest.mark.parametrize("symbol", SYMBOLS)
def test_fiscal_years_are_unique_and_complete(symbol):
    years = [p["fiscalYear"] for p in annual_fundamentals(load(symbol), 6)["periods"]]
    assert years == list(range(years[0], years[0] - len(years), -1))


def test_salesforce_fiscal_year_despite_wrong_label():
    newest = annual_fundamentals(load("CRM"), 1)["periods"][0]
    assert (newest["periodEnd"], newest["fiscalYear"]) == ("2026-01-31", 2026)


@pytest.mark.parametrize("build", [annual_fundamentals, quarterly_fundamentals])
@pytest.mark.parametrize("symbol", SYMBOLS)
def test_as_of_equals_data_cut_at_that_day(symbol, build):
    """Kein Zukunftswissen: `as_of` muss dasselbe liefern wie Daten, die dort enden."""
    if (symbol, build) == ("BABA", quarterly_fundamentals):
        pytest.skip("Alibaba meldet der SEC keine Quartalsabschlüsse")
    for day in ("2022-07-20", "2023-03-01", "2025-02-03"):
        cut = load(symbol)
        for tag in cut["facts"]["us-gaap"].values():
            tag["units"] = {u: [r for r in rows if r["filed"] <= day]
                            for u, rows in tag["units"].items()}
        full = build(load(symbol), as_of=date.fromisoformat(day))
        assert full["knownAsOf"] == day
        assert full["periods"] == build(cut)["periods"]
        assert all(i["filed"] <= day for p in full["periods"] for i in p["items"].values() if i)
