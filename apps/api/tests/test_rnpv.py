from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from analytics.rnpv import Drug, cost_present_value, sales, success_present_value, value_pipeline
from tests.test_valuation import client  # noqa: F401 - gemeinsame Testfirma

NEW_YEAR = date(2027, 1, 1)
DRUG = Drug("X", 0.5, 1000, 2028, 2032, 2, 0.4, 0)


def pipeline(*drugs, **changes):
    arguments = {"today": NEW_YEAR, "rate": 0.1, "overhead": 0, "net_debt": 0, "shares": 10,
                 "price": 50}
    return value_pipeline(list(drugs), **arguments | changes)


def test_sales_curve():
    assert [sales(DRUG, y) for y in range(2027, 2035)] == pytest.approx(
        [0, 500, 1000, 1000, 1000, 1000, 400, 160])
    assert sales(DRUG, 2043) == 0


def test_present_value_matches_hand_calculation():
    flows = {y: sales(DRUG, y) * 0.4 for y in range(2027, 2043)}
    expected = sum(v / 1.1 ** (y - 2027 + 0.5) for y, v in flows.items())
    assert success_present_value(DRUG, NEW_YEAR, 0.1) == pytest.approx(expected, rel=1e-3)


def test_only_the_rest_of_this_year_counts():
    sold = replace(DRUG, launch_year=2020, patent_expiry=2027, probability=1.0)
    early = success_present_value(sold, date(2027, 1, 1), 0.1)
    late = success_present_value(sold, date(2027, 12, 1), 0.1)
    assert early - late > 1000 * 0.4 * 0.8


def test_costs_add_up_and_do_not_depend_on_success():
    costly = replace(DRUG, launch_year=2030, development_costs=300)
    assert cost_present_value(costly, NEW_YEAR, 0.0) == pytest.approx(300)
    assert cost_present_value(costly, date(2027, 7, 1), 0.0) == pytest.approx(300)
    hopeless = pipeline(replace(costly, probability=0.0))
    assert hopeless["drugs"][0]["rnpv"] < 0
    assert hopeless["perShare"] == 0  # eine Aktie kann nicht weniger als nichts wert sein


def test_probability_weighted_outcomes_equal_the_value():
    result = pipeline(DRUG, replace(DRUG, name="Y", probability=0.2), net_debt=-500)
    for row in result["drugs"]:
        p = row["probability"]
        mixed = p * row["sharePriceIfApproved"] + (1 - p) * row["sharePriceIfFailed"]
        assert mixed == pytest.approx(result["perShare"], abs=0.02)
    assert result["low"] < result["perShare"] < result["high"]


def test_overhead_and_debt_reduce_the_value():
    base = pipeline(DRUG)["equityValue"]
    assert pipeline(DRUG, net_debt=100)["equityValue"] == pytest.approx(base - 100, abs=1)
    assert pipeline(DRUG, overhead=10)["equityValue"] < base - 40


YEAR = datetime.now(UTC).year
BODY = {"name": "X", "phase": "phase3", "peakSales": 100, "launchYear": YEAR + 1,
        "patentExpiry": YEAR + 10}


def post(client, *drugs, **extra):  # noqa: F811
    return client.post("/api/valuation/AAA/rnpv", json={"drugs": list(drugs), **extra})


def test_endpoint(client):  # noqa: F811
    data = post(client, BODY, netDebt=-50).json()["data"]
    assert (data["drugs"][0]["probability"], data["drugs"][0]["probabilitySource"]) == (
        0.524, "average")
    assert data["inputs"]["netDebt"] == {"value": -50, "source": "user"}
    assert len(data["notes"]) == 2
    own = post(client, BODY | {"probability": 0.9}, netDebt=-50, overheadPerYear=1).json()["data"]
    assert own["notes"] == []
    assert own["perShare"] > data["perShare"]


@pytest.mark.parametrize("change", [
    {"phase": "phase9"}, {"probability": 1.5}, {"peakSales": 0}, {"patentExpiry": YEAR - 1},
    {"launchYear": YEAR - 2}, {"peaksales": 5}, {"launchYear": YEAR + 20}])
def test_bad_input(client, change):  # noqa: F811
    assert post(client, BODY | change).status_code == 422


def test_names_must_differ(client):  # noqa: F811
    assert post(client, BODY, BODY).status_code == 422
    assert post(client).status_code == 422


def test_browser_may_post(client):  # noqa: F811
    answer = client.options("/api/valuation/AAA/rnpv", headers={
        "Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type"})
    assert answer.status_code == 200
