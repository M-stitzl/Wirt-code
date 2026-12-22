import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from analytics.bars import build_bars
from live import Hub
from main import app
from providers.finnhub import FinnhubClient
from providers.sec import SecClient
from providers.yahoo import YahooClient
from routers.company import get_sec
from routers.market import get_finnhub, get_yahoo
from tests.test_fundamentals import raw, year

NOW = 1_797_973_200
ANSWERS = {
    "/api/v1/search": {"result": [{"symbol": "AAPL", "description": "Apple Inc.", "type": ""}]},
    "/api/v1/quote": {"c": 110, "d": 10, "dp": 10.0, "pc": 100, "t": NOW},
    "/api/v1/stock/metric": {"metric": {"marketCapitalization": 5, "beta": 1.1}},
    "/api/v1/company-news": [
        {"id": 1, "headline": "alt", "url": "https://example.com/1", "datetime": NOW - 60},
        {"id": 2, "headline": "neu", "url": "https://example.com/2", "datetime": NOW},
        {"id": 3, "headline": "böse", "url": "javascript:alert(1)", "datetime": NOW},
    ],
}


def finnhub(status=200):
    def answer(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-Finnhub-Token"] == "test"
        assert "test" not in str(request.url)  # Key nie in der URL, sonst landet er in Logs
        return httpx.Response(status, json=ANSWERS[request.url.path])

    return FinnhubClient("test", httpx.MockTransport(answer))


def frame(days=300):
    index = pd.date_range(end=datetime.now(UTC).date(), periods=days, tz="UTC")
    columns = ["Open", "High", "Low", "Close", "Volume"]
    return pd.DataFrame({c: range(1, days + 1) for c in columns}, index=index, dtype=float)


@pytest.fixture
def client():
    source = finnhub()
    app.dependency_overrides[get_finnhub] = lambda: source
    app.dependency_overrides[get_yahoo] = lambda: YahooClient(lambda *_: frame())
    app.state.hub = Hub(source)
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_search_bars_and_news(client):
    paths = ("/api/search?q=apple", "/api/bars/AAPL?range=1mo", "/api/bars/btc/usd", "/api/news/aapl")
    for path in paths:
        body = client.get(path).json()
        assert set(body) == {"data", "source", "asOf", "delayed"}, path
        assert body["data"], path
    assert [n["id"] for n in client.get("/api/news/AAPL").json()["data"]] == [2, 1]
    assert client.get("/api/bars/AAPL?range=9y").status_code == 422
    assert client.get("/api/news/A%20B").status_code == 422


@pytest.mark.parametrize(("status", "expected"), [(401, 502), (403, 403), (429, 429), (500, 502)])
def test_finnhub_errors(client, status, expected):
    app.dependency_overrides[get_finnhub] = lambda: finnhub(status)
    response = client.get("/api/search?q=x")
    assert response.status_code == expected
    assert set(response.json()) == {"detail"}


def test_missing_key_is_reported(client):
    app.dependency_overrides[get_finnhub] = lambda: FinnhubClient("")
    assert client.get("/api/search?q=x").status_code == 503


@pytest.mark.parametrize(("status", "price"), [(200, 110), (500, None)])
def test_profile_has_market_data_but_survives_without(client, tmp_path, status, price):
    def answer(request: httpx.Request) -> httpx.Response:
        if "tickers" in request.url.path:
            return httpx.Response(200, json={"0": {"cik_str": 1, "ticker": "AAPL"}})
        if "submissions" in request.url.path:
            recent = {"form": [], "filingDate": [], "accessionNumber": []}
            return httpx.Response(
                200, json={"cik": 1, "name": "Apple", "filings": {"recent": recent}})
        return httpx.Response(200, json=raw(Revenues=[year(2023, 120, "2024-02-01")]))

    sec = SecClient("Test test@example.com", tmp_path, httpx.MockTransport(answer))
    app.dependency_overrides[get_sec] = lambda: sec
    app.dependency_overrides[get_finnhub] = lambda: finnhub(status)
    body = client.get("/api/profile/AAPL").json()
    assert body["data"]["name"] == "Apple"
    market = body["data"]["market"]
    assert (market and market["price"]) == price
    if market:
        assert (market["marketCap"], market["source"]) == (5e6, "finnhub")


def test_sma_uses_warmup():
    first = datetime.now(UTC).date() - timedelta(days=4)
    rows = build_bars(frame(30), first)
    assert len(rows) == 5
    assert rows[-1]["sma20"] == sum(range(11, 31)) / 20
    assert rows[-1]["sma200"] is None


def test_websocket_sends_last_price_and_rejects_strangers(client):
    with client.websocket_connect("/ws/quotes") as ws:
        ws.send_json({"subscribe": ["AAPL", "A B"]})
        messages = {m["type"]: m for m in (ws.receive_json(), ws.receive_json())}
    assert messages["quote"]["price"] == 110
    assert messages["quote"]["changePercent"] == pytest.approx(10)
    assert messages["error"]["symbol"] == "A B"
    stranger = {"origin": "https://evil.example"}
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/ws/quotes", headers=stranger),
    ):
        pass


def test_trades_reach_only_subscribers():
    class Browser:
        def __init__(self):
            self.got = []

        async def send_json(self, message):
            self.got.append(message)

    async def run():
        hub, a, b = Hub(finnhub()), Browser(), Browser()
        hub.clients = {a: {"AAPL"}, b: {"BTC/USD"}}
        hub.prev_close["AAPL"] = 100
        await hub._on_finnhub({"type": "trade", "data": [
            {"s": "AAPL", "p": 121, "t": NOW * 1000 + 1}, {"s": "AAPL", "p": 120, "t": NOW * 1000}]})
        await hub._on_kraken({"channel": "ticker", "data": [
            {"symbol": "BTC/USD", "last": 5, "change": 1, "change_pct": 25}]})
        return a.got, b.got

    stock, crypto = asyncio.run(run())
    assert [(m["symbol"], m["price"], m["change"]) for m in stock] == [("AAPL", 121, 21)]
    assert [(m["symbol"], m["changePercent"]) for m in crypto] == [("BTC/USD", 25)]
