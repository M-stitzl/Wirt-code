from datetime import date

import pytest

from analytics.fundamentals import annual_fundamentals, quarterly_fundamentals
from tests.test_fundamentals import raw, values, year

ENDS = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}
FILED = {1: "05-01", 2: "08-01", 3: "11-01"}


def report(y, q, val, start="01-01", filed=None):
    """Meldung zum Ende von Quartal q; ohne `start` kumuliert seit Jahresbeginn."""
    filed = filed or (f"{y + 1}-02-01" if q == 4 else f"{y}-{FILED[q]}")
    return {"start": f"{y}-{start}", "end": f"{y}-{ENDS[q]}", "val": val, "filed": filed,
            "form": "10-K" if q == 4 else "10-Q", "fy": y, "fp": "FY" if q == 4 else f"Q{q}",
            "accn": "0000000001-24-000001"}


def assets(*years):
    rows = [report(y, q, 500) for y in years for q in ENDS]
    for row in rows:
        del row["start"]
    return rows


def by_quarter(result, name):
    return {(p["fiscalYear"], p["fiscalQuarter"]): p["items"][name] for p in result["periods"]}


def test_quarters_come_from_cumulative_reports():
    ytd = [report(2024, q, v) for q, v in ((1, 10), (2, 25), (3, 45), (4, 70))]
    result = quarterly_fundamentals(raw(Revenues=ytd, Assets=assets(2024)))
    found = by_quarter(result, "revenue")
    assert {k: v["value"] for k, v in found.items()} == {
        (2024, 1): 10, (2024, 2): 15, (2024, 3): 20, (2024, 4): 25}
    assert [found[2024, q]["derived"] for q in ENDS] == [False, True, True, True]
    assert result["periods"][0]["periodEnd"] == "2024-12-31"


def test_reported_quarter_beats_difference():
    data = raw(Revenues=[report(2024, 1, 10), report(2024, 2, 25), report(2024, 2, 16, "04-01")],
               Assets=assets(2024))
    q2 = by_quarter(quarterly_fundamentals(data), "revenue")[2024, 2]
    assert (q2["value"], q2["derived"]) == (16, False)


def test_later_restatement_is_not_mixed_into_fourth_quarter():
    data = raw(Revenues=[report(2024, 3, 45), report(2024, 4, 70),
                         report(2024, 4, 50, filed="2026-02-01")], Assets=assets(2024))
    assert by_quarter(quarterly_fundamentals(data), "revenue")[2024, 4]["value"] == 25


def test_growth_compares_with_same_quarter_last_year():
    rows = [report(y, q, v * q) for y, v in ((2023, 10), (2024, 15)) for q in ENDS]
    latest = quarterly_fundamentals(raw(Revenues=rows, Assets=assets(2023, 2024)), 1)["periods"]
    assert len(latest) == 1
    assert latest[0]["ratios"]["revenueGrowth"] == pytest.approx(0.5)


def test_eps_is_never_derived():
    data = raw(Revenues=[report(2024, 3, 45), report(2024, 4, 70)],
               EarningsPerShareDiluted=[report(2024, 3, 3), report(2024, 4, 4)],
               Assets=assets(2024))
    assert by_quarter(quarterly_fundamentals(data), "epsDiluted")[2024, 4] is None


def test_as_of_hides_unpublished_quarters():
    data = raw(Revenues=[report(2024, q, 10 * q) for q in ENDS], Assets=assets(2024))
    result = quarterly_fundamentals(data, as_of=date(2024, 9, 1))
    assert set(by_quarter(result, "revenue")) == {(2024, 1), (2024, 2)}


def test_annual_marks_derived_values():
    f = "2024-02-01"
    data = raw(Revenues=[year(2023, 100, f)], CostOfRevenue=[year(2023, 60, f)])
    items = annual_fundamentals(data)["periods"][0]["items"]
    assert (items["revenue"]["derived"], items["grossProfit"]["derived"]) == (False, True)
    assert values(annual_fundamentals(data), "grossProfit") == {2023: 40}
