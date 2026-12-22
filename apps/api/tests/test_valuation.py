import httpx
import pytest
from fastapi.testclient import TestClient

from analytics.capital import net_debt, securities, share_count
from analytics.valuation import (
    discounted_cash_flow,
    enterprise_value,
    past_growth,
    peer_range,
    trailing_year,
    value_company,
)
from main import app
from providers.finnhub import FinnhubClient
from providers.sec import SecClient
from routers.company import get_sec
from routers.market import get_finnhub
from tests.test_fundamentals import at, raw, year

ENDS = ["2025-12-31", "2025-09-30", "2025-06-30", "2025-03-31"]


def period(end, **items):
    return {"periodEnd": end, "items": {k: {"value": v} for k, v in items.items()}}


def quarters(**items):
    return [period(end, **items) for end in ENDS]


def test_constant_growth_matches_gordon_formula():
    total, _ = enterprise_value(1000, 0.1, 0.03, 0.08, 0.03)
    assert total == pytest.approx(1000 * 1.03 * 0.1 / (0.08 - 0.03))


def test_implied_growth_reproduces_the_price():
    base = {"revenue": 1000, "fcfMargin": 0.2, "growth": 0.12, "discountRate": 0.09,
            "terminalGrowth": 0.025}
    price = discounted_cash_flow(base, 100, 10, 50)["perShare"]
    result = discounted_cash_flow(base | {"growth": 0.0}, 100, 10, price)
    assert result["impliedGrowth"] == pytest.approx(0.12, abs=1e-3)
    assert result["low"] < result["perShare"] < result["high"]
    assert discounted_cash_flow(base, 100, 10, 1e9)["impliedGrowth"] is None


def test_trailing_year_needs_four_connected_quarters():
    assert trailing_year(quarters(revenue=10), [], "revenue")["value"] == 40
    gap = quarters(revenue=10)
    gap[3]["periodEnd"] = "2024-12-31"
    result = trailing_year(gap, [period("2024-12-31", revenue=35)], "revenue")
    assert (result["value"], result["basis"]) == (35, "annual")


def test_past_growth_over_three_years():
    annual = [period(f"{y}-12-31", revenue=v) for y, v in ((2025, 133.1), (2024, 1), (2022, 100))]
    assert past_growth(annual) == pytest.approx(0.1, abs=1e-3)
    assert past_growth(annual[:1]) is None


def test_share_count_is_checked_against_market_value():
    rows = quarters(sharesDiluted=100)
    assert share_count(rows, None, 10, 1000)["basis"] == "diluted"
    # Berkshire: Die Meldung zählt A-Aktien, der Kurs gilt für B-Aktien.
    assert share_count(rows, None, 10, 1_500_000) == {"value": 150_000, "basis": "marketCap"}
    assert share_count([], None, 10, None) is None


def test_securities_count_once_per_maturity():
    def row(val, end="2025-12-31", filed="2026-02-01"):
        return {"units": {"USD": [{"end": end, "val": val, "filed": filed}]}}

    facts = {"facts": {"us-gaap": {
        "MarketableSecuritiesCurrent": row(10), "ShortTermInvestments": row(10),
        "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent": row(5),
        "MarketableSecuritiesNoncurrent": row(99, end="2024-12-31")}}}
    assert securities(facts, "2025-12-31")["value"] == 15
    assert securities(facts, "2020-12-31") is None


def test_debt_from_an_earlier_quarter_is_dated():
    rows = [period(ENDS[0], cash=20), period(ENDS[1], cash=5, totalDebt=50)]
    assert net_debt(rows, {}) == {"value": 30, "source": "sec", "debtAsOf": ENDS[1]}
    assert net_debt([period(ENDS[0], cash=20)], {}) is None


def test_cash_including_restricted_amounts_is_the_fallback():
    tag = "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
    facts = {"facts": {"us-gaap": {tag: {"units": {"USD": [
        {"end": ENDS[0], "val": 7, "filed": "2026-02-01"}]}}}}}
    assert net_debt([period(ENDS[0], totalDebt=26)], facts)["value"] == 19


def test_peer_range_ignores_losses_and_needs_three():
    assert peer_range([10, -5, None, 20]) is None
    assert peer_range([10, 20, 30, -1])["mid"] == 20


PEERS = {n: {"peTTM": pe, "evRevenueTTM": 2, "evEbitdaTTM": 10}
         for n, pe in (("A", 10), ("B", 20), ("C", 30))}
METRICS = {"marketCapitalization": 0.001, "enterpriseValue": 0.0011, "evEbitdaTTM": 11,
           "52WeekLow": 5, "52WeekHigh": 15}


def company(**changes):
    items = {"revenue": 100, "netIncome": 10, "freeCashFlow": 15, "operatingIncome": 12,
             "sharesDiluted": 100}
    arguments = {
        "quarters": quarters(**items | changes.pop("items", {})),
        "annual": [period("2025-12-31", revenue=400), period("2024-12-31", revenue=380)],
        "cover_shares": None, "price": 10, "metrics": METRICS, "peers": PEERS,
        "financial": False, "chosen": {},
        "net_debt": {"value": 100, "source": "sec", "debtAsOf": ENDS[0]},
    }
    result = value_company(**arguments | changes)
    return result, {m["method"]: m for m in result["footballField"]}


def test_multiples_subtract_net_debt():
    _, methods = company()
    assert methods["pe"]["mid"] == 20 * 40 / 100
    assert methods["evRevenue"]["mid"] == (2 * 400 - 100) / 100
    assert methods["evEbitda"]["mid"] == (10 * 100 - 100) / 100
    assert methods["pe"]["upside"] == pytest.approx(-0.2)
    assert methods["range52Week"]["mid"] is None


def test_unknown_debt_gives_no_dcf_instead_of_a_guess():
    result, methods = company(net_debt=None)
    assert set(methods) == {"pe", "range52Week"}
    assert "netDebt" in result["dcfUnavailable"]


def test_securities_raise_only_the_dcf():
    plain, before = company()
    rich, after = company(securities={"value": 200, "tags": []})
    assert rich["dcf"]["perShare"] == pytest.approx(plain["dcf"]["perShare"] + 2, abs=0.01)
    assert after["evRevenue"] == before["evRevenue"]


def test_assumptions_name_their_source():
    result, _ = company(chosen={"growth": 0.08})
    assert result["assumptions"]["growth"] == {"value": 0.08, "source": "user"}
    assert result["assumptions"]["fcfMargin"] == {"value": 0.15, "source": "reported"}
    assert result["assumptions"]["discountRate"]["source"] == "default"


def test_unusual_margin_is_pointed_out():
    annual = [period(f"{y}-12-31", revenue=400, freeCashFlow=120) for y in (2025, 2024, 2023)]
    assert any("30%" in note for note in company(annual=annual)[0]["notes"])
    own = company(annual=annual, chosen={"fcfMargin": 0.2})[0]
    assert not any("fcfMargin" in note for note in own["notes"])


def test_banks_only_get_price_earnings():
    result, methods = company(financial=True)
    assert set(methods) == {"pe", "range52Week"}
    assert result["dcf"] is None
    assert "Banken" in result["dcfUnavailable"]


def test_loss_makers_get_no_fake_values():
    loss = {"netIncome": -10, "freeCashFlow": -15, "operatingIncome": -12}
    result, methods = company(items=loss)
    assert set(methods) == {"evRevenue", "range52Week"}
    assert "negativ" in result["dcfUnavailable"]
    assert company(items=loss, chosen={"fcfMargin": 0.2})[0]["dcf"] is not None


def test_range_of_another_share_class_is_dropped():
    _, methods = company(metrics=METRICS | {"52WeekLow": 7000, "52WeekHigh": 9000})
    assert "range52Week" not in methods


@pytest.fixture
def client(tmp_path):
    def finnhub(request):
        symbol = request.url.params.get("symbol")
        if request.url.path.endswith("/peers"):
            return httpx.Response(200, json=["AAA", "AAA.B", "LMT.TO", "P", "Q", "R", "BAD"])
        if request.url.path.endswith("/quote"):
            return httpx.Response(200, json={"c": 10, "pc": 9, "d": 1, "dp": 1, "t": 1797973200})
        if symbol == "BAD":
            return httpx.Response(429)
        return httpx.Response(200, json={"metric": METRICS | {"peTTM": 20, "evRevenueTTM": 2}})

    def sec(request):
        if "tickers" in request.url.path:
            return httpx.Response(200, json={"0": {"cik_str": 1, "ticker": "AAA"}})
        if "submissions" in request.url.path:
            return httpx.Response(200, json={
                "cik": 1, "name": "Test", "sic": "3760", "sicDescription": "Test",
                "filings": {"recent": {}}})
        filed = "2024-02-01"
        return httpx.Response(200, json=raw(
            Revenues=[year(2022, 380, "2023-02-01"), year(2023, 400, filed)],
            NetIncomeLoss=[year(2023, 40, filed)],
            NetCashProvidedByUsedInOperatingActivities=[year(2023, 70, filed)],
            PaymentsToAcquirePropertyPlantAndEquipment=[year(2023, 10, filed)],
            CashAndCashEquivalentsAtCarryingValue=[at(2023, 50, filed)],
            LongTermDebtNoncurrent=[at(2023, 150, filed)],
            Assets=[at(2023, 500, filed)]))

    source = FinnhubClient("test", httpx.MockTransport(finnhub))
    reports = SecClient("Test test@example.com", tmp_path, httpx.MockTransport(sec))
    app.dependency_overrides[get_finnhub] = lambda: source
    app.dependency_overrides[get_sec] = lambda: reports
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_endpoint(client):
    body = client.get("/api/valuation/AAA").json()
    data = body["data"]
    assert [p["symbol"] for p in data["peers"]] == ["P", "Q", "R"]
    assert data["peersSource"] == "finnhub"
    assert any("BAD" in note for note in data["notes"])
    assert data["dcf"]["perShare"] > 0
    assert data["inputs"]["revenue"]["basis"] == "annual"  # keine Quartale gemeldet
    chosen = client.get("/api/valuation/AAA?peers=P,Q,R&growth=0.2").json()["data"]
    assert chosen["peersSource"] == "user"
    assert chosen["dcf"]["perShare"] > data["dcf"]["perShare"]


@pytest.mark.parametrize("query", [
    "discountrate=0.1", "discountRate=9", "discountRate=0.03", "growth=nan", "fcfMargin=-0.1",
    "discountRate=0.05&terminalGrowth=0.04", "peers=A%20B", "peers=A,B,C,D,E,F,G,H,I"])
def test_bad_parameters(client, query):
    assert client.get(f"/api/valuation/AAA?{query}").status_code == 422


def test_smallest_allowed_spread_works(client):
    response = client.get("/api/valuation/AAA?discountRate=0.05&terminalGrowth=0.03")
    assert response.status_code == 200
