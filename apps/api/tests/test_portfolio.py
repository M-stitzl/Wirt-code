from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from analytics.portfolio import evaluate
from main import app
from providers.errors import MarketError
from providers.yahoo import YahooClient
from routers.market import get_yahoo
from tests.test_compare import FIRST, frame


def prices(daily, start=100.0):
    result = [start]
    for change in daily:
        result.append(result[-1] * (1 + change))
    return result


def test_value_weights_and_contributions():
    data = evaluate({"A": frame([10, 20]), "B": frame([100, 90]), "SPX": frame([1, 1.1])},
                    {"A": 10, "B": 2}, FIRST, "SPX")
    a, b = data["positions"]
    assert data["value"] == 380
    assert (a["value"], b["value"]) == (200, 180)
    assert a["weight"] + b["weight"] == pytest.approx(1)
    total = data["performance"]["totalReturn"]
    assert total == pytest.approx(380 / 300 - 1, abs=1e-6)
    assert a["contribution"] + b["contribution"] == pytest.approx(total, abs=2e-6)
    assert data["performance"]["excessReturn"] == pytest.approx(total - 0.1, abs=1e-6)


def test_beta_is_two_for_a_doubled_index():
    moves = [0.01, -0.02, 0.005, 0.015, -0.01] * 10
    data = evaluate({"A": frame(prices([2 * m for m in moves])), "SPX": frame(prices(moves))},
                    {"A": 1}, FIRST, "SPX")
    assert data["risk"]["beta"] == pytest.approx(2)
    assert data["risk"]["var95"] is None  # nur 50 Tage


def test_value_at_risk_counts_real_days():
    # 300 Tage: 3 mit -10 %, 12 mit -5 %, sonst +1 %.
    moves = [-0.10] * 3 + [-0.05] * 12 + [0.01] * 285
    data = evaluate({"A": frame(prices(moves))}, {"A": 1}, FIRST, "SPX")
    risk, value = data["risk"], data["value"]
    assert risk["var95"]["percent"] == pytest.approx(0.05)
    assert risk["var95"]["amount"] == pytest.approx(0.05 * value, abs=0.01)
    assert risk["var99"]["percent"] == pytest.approx(0.10)
    assert risk["expectedShortfall95"]["percent"] == pytest.approx((3 * 0.10 + 12 * 0.05) / 15)
    assert (risk["beta"], data["benchmarkReturns"]) == (None, None)


def test_risk_uses_todays_weights():
    # A ist erst stark gestiegen und danach ruhig, macht also heute fast alles aus.
    calm, wild = [0.0] * 30, [0.05, -0.05] * 15
    data = evaluate({"A": frame(prices(calm, 1000)), "B": frame(prices(wild, 1))},
                    {"A": 1, "B": 1}, FIRST, "SPX")
    assert data["risk"]["volatility"] < 0.01


def test_no_loss_is_zero_not_negative():
    data = evaluate({"A": frame(prices([0.001] * 120))}, {"A": 1}, FIRST, "SPX")
    assert data["risk"]["var95"] == {"percent": 0, "amount": 0}


@pytest.fixture
def client():
    def load(symbol, _interval, _start):
        if symbol == "NOPE":
            raise MarketError(404, "unbekannt")
        begin = datetime.now(UTC).date() - timedelta(days=399)
        return frame(range(100, 500), start=begin, tz="UTC"), datetime.now(UTC)

    source = YahooClient(load)
    app.dependency_overrides[get_yahoo] = lambda: source
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_endpoint_adds_up_duplicates(client):
    body = client.get("/api/portfolio?positions=aapl:10, BTC/USD:0.5,AAPL:5").json()
    assert [(p["symbol"], p["shares"]) for p in body["data"]["positions"]] == [
        ("AAPL", 15), ("BTC/USD", 0.5)]
    assert body["data"]["value"] == pytest.approx(15.5 * 499)
    assert body["data"]["risk"]["beta"] == pytest.approx(1)


def test_missing_position_is_an_error_not_a_smaller_portfolio(client):
    response = client.get("/api/portfolio?positions=AAPL:10,NOPE:1")
    assert response.status_code in (404, 502)
    assert "NOPE" in response.json()["detail"]


@pytest.mark.parametrize("positions", [
    "", "AAPL", "AAPL:0", "AAPL:-5", "AAPL:1e5", "AAPL:nan", "BTC/EUR:1", "^GSPC:1",
    ",".join(f"A{i}:1" for i in range(21))])
def test_bad_positions(client, positions):
    assert client.get("/api/portfolio", params={"positions": positions}).status_code == 422
