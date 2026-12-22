from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from analytics.compare import compare
from main import app
from providers.errors import MarketError
from providers.yahoo import YahooClient
from routers.market import get_yahoo

FIRST = date(2025, 1, 1)


def frame(closes, start="2025-01-01", tz="America/New_York", freq="D"):
    index = pd.date_range(start, periods=len(closes), tz=ZoneInfo(tz), freq=freq)
    return pd.DataFrame({"Close": closes}, index=index, dtype=float)


def by_symbol(result):
    return {s["symbol"]: s for s in result["series"]}


def test_returns_drawdown_and_excess():
    data = compare({"A": frame([100, 120, 90, 150]), "SPX": frame([10, 11, 10, 12])}, FIRST, "SPX")
    a, spx = by_symbol(data)["A"], by_symbol(data)["SPX"]
    assert a["returns"] == [0, 0.2, -0.1, 0.5]
    assert (a["totalReturn"], a["maxDrawdown"]) == (0.5, -0.25)
    assert a["excessReturn"] == pytest.approx(0.3)
    assert (spx["isBenchmark"], spx["excessReturn"]) == (True, None)
    assert (a["annualizedReturn"], a["volatility"]) == (None, None)  # zu kurz


def test_annualized_return_and_volatility():
    days = 731
    steady = [100 * 1.21 ** (i / 730.5) for i in range(days)]
    a = by_symbol(compare({"A": frame(steady)}, FIRST, None))["A"]
    assert a["annualizedReturn"] == pytest.approx(0.1, abs=1e-3)
    assert a["volatility"] == pytest.approx(0, abs=1e-6)
    assert a["excessReturn"] is None


def test_only_common_days_count_across_time_zones():
    stock = frame([100, 110], start="2025-01-03", freq="B")  # Freitag und Montag
    coin = frame([1, 2, 3, 4, 5, 6], tz="UTC")
    data = compare({"A": stock, "BTC/USD": coin}, FIRST, None)
    assert data["dates"] == ["2025-01-03", "2025-01-06"]
    assert by_symbol(data)["BTC/USD"]["returns"] == [0, 1]


def test_late_listing_is_named():
    old, new = frame([100] * 60 + [200] * 40), frame([10] * 40, start="2025-03-02")
    data = compare({"OLD": old, "NEW": new}, FIRST, None)
    assert (data["start"], data["limitedBy"]) == ("2025-03-02", "NEW")
    assert by_symbol(data)["OLD"]["totalReturn"] == 0  # der Anstieg lag davor


def test_no_common_days():
    assert compare({"A": frame([1, 2]), "B": frame([1, 2], start="2025-06-01")}, FIRST, None) is None


@pytest.fixture
def client():
    def load(symbol, _interval, _start):
        if symbol == "NOPE":
            raise MarketError(404, "unbekannt")
        begin = datetime.now(UTC).date() - timedelta(days=400)
        if symbol == "OLD":  # vor langer Zeit von der Börse genommen
            begin -= timedelta(days=1000)
        return frame(range(100, 500), start=begin, tz="UTC"), datetime.now(UTC)

    source = YahooClient(load)
    app.dependency_overrides[get_yahoo] = lambda: source
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_endpoint(client):
    body = client.get("/api/compare?symbols=aapl, msft,AAPL,NOPE,OLD").json()
    assert [s["symbol"] for s in body["data"]["series"]] == ["AAPL", "MSFT", "SPX"]
    assert [m["symbol"] for m in body["data"]["missing"]] == ["NOPE", "OLD"]
    assert body["delayed"] is True
    alone = client.get("/api/compare?symbols=BTC/USD&benchmark=false").json()["data"]["series"]
    assert [s["symbol"] for s in alone] == ["BTC/USD"]


@pytest.mark.parametrize("symbols", ["", ",", "A B", "^GSPC", "A,B,C,D,E,F,G"])
def test_bad_symbols(client, symbols):
    assert client.get("/api/compare", params={"symbols": symbols}).status_code == 422


def test_error_when_nothing_can_be_compared(client):
    assert client.get("/api/compare?symbols=OLD").status_code == 404
    assert client.get("/api/compare?symbols=NOPE").status_code in (404, 502)
