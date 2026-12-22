from datetime import date

import pytest

from analytics.fundamentals import NoFundamentals, annual_fundamentals


def year(y, val, filed, form="10-K"):
    return {"start": f"{y}-01-01", "end": f"{y}-12-31", "val": val, "filed": filed,
            "form": form, "fy": int(filed[:4]) - 1, "accn": f"0000000001-{filed[2:4]}-000001"}


def at(y, val, filed):
    row = year(y, val, filed)
    del row["start"]
    return row


def raw(**tags):
    tags.setdefault("Assets", [at(2023, 500, "2024-02-01")])
    facts = {}
    for tag, rows in tags.items():
        unit = {"EarningsPerShareDiluted": "USD/shares",
                "WeightedAverageNumberOfDilutedSharesOutstanding": "shares"}.get(tag, "USD")
        facts[tag] = {"units": {unit: rows}}
    return {"cik": 1, "entityName": "Test", "facts": {"us-gaap": facts}}


def values(result, name):
    return {p["fiscalYear"]: p["items"][name] and p["items"][name]["value"]
            for p in result["periods"]}


def test_restatement_wins_but_as_of_shows_what_was_known():
    data = raw(Revenues=[year(2022, 100, "2023-02-01"), year(2022, 90, "2024-02-01"),
                         year(2023, 120, "2024-02-01")],
               Assets=[at(2022, 400, "2023-02-01"), at(2023, 500, "2024-02-01")])
    assert values(annual_fundamentals(data), "revenue") == {2023: 120, 2022: 90}
    assert values(annual_fundamentals(data, as_of=date(2023, 6, 1)), "revenue") == {2022: 100}


def test_quarters_inside_annual_reports_are_ignored():
    quarter = {**year(2023, 30, "2024-02-01"), "start": "2023-10-01"}
    data = raw(Revenues=[year(2023, 120, "2024-02-01"), quarter])
    assert values(annual_fundamentals(data), "revenue") == {2023: 120}


def test_revenue_tags_are_merged_across_years():
    data = raw(SalesRevenueNet=[year(2022, 100, "2023-02-01")],
               Revenues=[year(2023, 120, "2024-02-01")])
    result = annual_fundamentals(data)
    assert values(result, "revenue") == {2023: 120, 2022: 100}
    assert result["periods"][0]["ratios"]["revenueGrowth"] == pytest.approx(0.2)


def test_eps_is_adjusted_for_split_in_years_that_were_never_restated():
    shares = "WeightedAverageNumberOfDilutedSharesOutstanding"
    data = raw(
        Revenues=[year(y, 1, f"{y + 1}-02-01") for y in (2021, 2022, 2023)],
        EarningsPerShareDiluted=[year(2021, 8, "2022-02-01"), year(2022, 10, "2023-02-01"),
                                 year(2022, 1, "2024-02-01"), year(2023, 2, "2024-02-01")],
        **{shares: [year(2021, 100, "2022-02-01"), year(2022, 100, "2023-02-01"),
                    year(2022, 1000, "2024-02-01"), year(2023, 1000, "2024-02-01")]},
    )
    result = annual_fundamentals(data)
    assert values(result, "epsDiluted") == {2023: 2, 2022: 1, 2021: pytest.approx(0.8)}
    assert values(result, "sharesDiluted") == {2023: 1000, 2022: 1000, 2021: 1000}


def test_missing_items_stay_empty():
    period = annual_fundamentals(raw(Revenues=[year(2023, 120, "2024-02-01")]))["periods"][0]
    assert period["items"]["operatingIncome"] is None
    assert period["items"]["freeCashFlow"] is None
    assert period["ratios"]["operatingMargin"] is None
    assert period["ratios"]["revenueGrowth"] is None


def test_derived_items():
    f = "2024-02-01"
    data = raw(Revenues=[year(2023, 100, f)], CostOfRevenue=[year(2023, 60, f)],
               NetCashProvidedByUsedInOperatingActivities=[year(2023, 30, f)],
               PaymentsToAcquirePropertyPlantAndEquipment=[year(2023, 10, f)],
               LongTermDebtNoncurrent=[at(2023, 50, f)], LongTermDebtCurrent=[at(2023, 5, f)],
               CommercialPaper=[at(2023, 2, f)])
    items = annual_fundamentals(data)["periods"][0]["items"]
    assert items["grossProfit"]["value"] == 40
    assert items["freeCashFlow"]["value"] == 20
    assert items["totalDebt"]["value"] == 57


def test_company_without_us_gaap_raises():
    with pytest.raises(NoFundamentals):
        annual_fundamentals({"cik": 1, "facts": {"ifrs-full": {}}})
