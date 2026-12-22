"""Jede Kennzahl einzeln, mit Zahlen, bei denen ein vertauschter Bruch sofort auffällt."""

import pytest

from analytics.fundamentals import annual_fundamentals
from analytics.splits import find_share_basis
from tests.test_fundamentals import at, raw, year

F = "2024-02-01"


def company(**changes):
    tags = {
        "Revenues": [year(2022, 800, F), year(2023, 1000, F)],
        "CostOfRevenue": [year(2023, 600, F)],
        "OperatingIncomeLoss": [year(2023, 250, F)],
        "NetIncomeLoss": [year(2023, 150, F)],
        "EarningsPerShareDiluted": [year(2022, 2, F), year(2023, 3, F)],
        "NetCashProvidedByUsedInOperatingActivities": [year(2023, 220, F)],
        "PaymentsToAcquirePropertyPlantAndEquipment": [year(2023, 20, F)],
        "AssetsCurrent": [at(2023, 300, F)],
        "LiabilitiesCurrent": [at(2023, 200, F)],
        "StockholdersEquity": [at(2022, 400, F), at(2023, 600, F)],
        "LongTermDebtNoncurrent": [at(2023, 80, F)],
        "DebtCurrent": [at(2023, 40, F)],
        **changes,
    }
    return annual_fundamentals(raw(**tags))["periods"][0]


def test_every_ratio():
    assert company()["ratios"] == pytest.approx({
        "revenueGrowth": 0.25, "epsGrowth": 0.5, "grossMargin": 0.4, "operatingMargin": 0.25,
        "netMargin": 0.15, "freeCashFlowMargin": 0.2, "returnOnEquity": 0.3,
        "debtToEquity": 0.2, "currentRatio": 1.5})


def test_ratios_without_meaning_stay_empty():
    ratios = company(StockholdersEquity=[at(2022, 400, F), at(2023, -50, F)],
                     EarningsPerShareDiluted=[year(2022, -2, F), year(2023, 3, F)])["ratios"]
    assert ratios["returnOnEquity"] is ratios["debtToEquity"] is ratios["epsGrowth"] is None


def test_growth_needs_both_years_in_one_report():
    old = year(2022, 800, "2023-02-01")
    assert company(Revenues=[old, year(2023, 1000, F)])["ratios"]["revenueGrowth"] is None


def test_newer_report_beats_tag_order():
    period = company(Revenues=[year(2023, 1000, F)],
                     SalesRevenueNet=[year(2023, 1100, "2025-02-01")])
    assert period["items"]["revenue"]["value"] == 1100


def test_conflicting_gross_profit_stays_empty():
    assert company(GrossProfit=[year(2023, 300, F)])["items"]["grossProfit"] is None


def test_unclear_debt_stays_empty():
    debt = {"LongTermDebtNoncurrent": [], "LongTermDebt": [at(2023, 80, F)]}
    assert company(**debt)["items"]["totalDebt"] is None
    total = {"DebtInstrumentCarryingAmount": [at(2023, 121, F)]}
    assert company(**debt, **total)["items"]["totalDebt"]["value"] == 120
    total = {"DebtInstrumentCarryingAmount": [at(2023, 80, F)]}
    assert company(**debt, **total)["items"]["totalDebt"]["value"] == 80


def test_minority_share_is_removed():
    period = company(
        NetIncomeLoss=[], ProfitLoss=[year(2023, 170, F)],
        NetIncomeLossAttributableToNoncontrollingInterest=[year(2023, 20, F)],
        StockholdersEquity=[], MinorityInterest=[at(2023, 50, F)],
        StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest=[at(2023, 650, F)])
    assert period["items"]["netIncome"]["value"] == 150
    assert period["items"]["equity"]["value"] == 600


def quarter(start, end, val, filed, form="10-Q"):
    return {"start": start, "end": end, "val": val, "filed": filed, "accn": filed, "form": form}


def factor(filed, shares, eps=()):
    return find_share_basis([(shares, list(eps))]).factor(filed)


@pytest.mark.parametrize("ratio", [20, 5, 1.5, 1.25, 0.125, 0.01])
def test_split_ratios(ratio):
    shares = [quarter("2023-01-01", "2023-03-31", 1e6, "2023-05-01"),
              quarter("2023-01-01", "2023-03-31", 1e6 * ratio, "2024-05-01")]
    assert factor("2023-05-01", shares) == pytest.approx(ratio)
    assert factor("2024-05-01", shares) == 1


def test_two_splits_in_one_year_are_not_counted_twice():
    # 2:1 im März und August 2020: Zeiträume zeigen den Faktor 2, 4, 4 und 2.
    rows = []
    for start, end, first, again, ratio in [
        ("2019-01-01", "2019-03-31", "2019-05-01", "2020-05-01", 2),
        ("2019-04-01", "2019-06-30", "2019-08-01", "2020-09-01", 4),
        ("2019-07-01", "2019-09-30", "2019-11-01", "2020-11-01", 4),
        ("2020-01-01", "2020-03-31", "2020-05-01", "2021-05-01", 2)]:
        rows += [quarter(start, end, 1000, first), quarter(start, end, 1000 * ratio, again)]
    assert factor("2019-05-01", rows) == 4
    assert factor("2020-05-01", rows) == 2


def test_corrected_share_count_is_no_split():
    period = ("2023-01-01", "2023-03-31")
    shares = [quarter(*period, 1000, "2023-05-01"), quarter(*period, 100, "2024-05-01")]
    eps = [quarter(*period, 2.5, "2023-05-01"), quarter(*period, 2.5, "2024-05-01")]
    assert factor("2023-05-01", shares, eps) == 1


def test_amendment_on_old_basis_does_not_repeat_the_split():
    period = ("2020-01-01", "2020-03-31")
    rows = [quarter("2019-01-01", "2019-03-31", 100, "2019-05-01"),
            quarter("2019-01-01", "2019-03-31", 400, "2020-08-01"),
            quarter("2019-01-01", "2019-03-31", 100, "2020-09-01", "10-K/A"),
            quarter("2019-01-01", "2019-03-31", 400, "2020-11-01"),
            quarter(*period, 100, "2020-05-01")]
    assert factor("2019-05-01", rows) == 4


def test_split_and_merger_together_leave_the_basis_unknown():
    period, other = ("2023-01-01", "2023-03-31"), ("2023-04-01", "2023-06-30")
    shares = [quarter(*period, 1000, "2023-05-01"), quarter(*period, 92, "2024-05-01"),
              quarter(*other, 1000, "2023-08-01"), quarter(*other, 100, "2024-08-01")]
    assert factor("2023-05-01", shares) is None


def test_single_corrected_eps_is_no_split():
    period = ("2009-01-01", "2009-12-31")
    eps = [quarter(*period, 5.65, "2010-02-01"), quarter(*period, 11.3, "2010-08-01")]
    assert factor("2010-02-01", [], eps) == 1


def test_share_count_in_thousands_is_dropped():
    shares = {"WeightedAverageNumberOfDilutedSharesOutstanding": [year(2023, 50, F)]}
    assert company(**shares)["items"]["sharesDiluted"]["value"] == 50
    shares = {"WeightedAverageNumberOfDilutedSharesOutstanding": [year(2023, 0.05, F)]}
    assert company(**shares)["items"]["sharesDiluted"] is None


def test_interest_reveals_incomplete_debt():
    assert company(InterestExpense=[year(2023, 10, F)])["items"]["totalDebt"]["value"] == 120
    assert company(InterestExpense=[year(2023, 70, F)])["items"]["totalDebt"] is None


def test_profit_including_minorities_is_not_used():
    hidden = {"NetIncomeLoss": [], "ProfitLoss": [year(2023, 170, F)]}
    assert company(**hidden)["items"]["netIncome"]["value"] == 170
    assert company(**hidden, MinorityInterest=[at(2023, 50, F)])["items"]["netIncome"] is None
