import asyncio
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from analytics.bars import bars_as_of, build_bars, build_intraday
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
    app.dependency_overrides[get_yahoo] = lambda: YahooClient(lambda *_: (frame(), datetime.now(UTC)))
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


def minutes(start, count, step=5):
    index = pd.date_range(start, periods=count, freq=f"{step}min", tz="America/New_York")
    columns = ["Open", "High", "Low", "Close", "Volume"]
    return pd.DataFrame({c: range(1, count + 1) for c in columns}, index=index, dtype=float)


def test_intraday_shows_trading_days_in_utc():
    friday, monday = minutes("2026-12-18 09:30", 78), minutes("2026-12-21 09:30", 78)
    frame = pd.concat([friday, monday])
    rows = build_intraday(frame, "1d", False)
    assert (len(rows), rows[0]["time"]) == (78, "2026-12-21T14:30:00Z")
    assert len(build_intraday(frame, "5d", False)) == 156
    assert len(build_intraday(frame, "1h", False)) == 12
    # Krypto kennt keinen Börsenschluss: die letzten 24 Stunden, auch über Mitternacht.
    assert len(build_intraday(minutes("2026-12-20 12:00", 400), "1d", True)) == 288


def test_intraday_endpoint(client):
    calls = []

    def load(_symbol, interval, _start):
        calls.append(interval)
        return minutes("2026-12-21 09:30", 78), datetime(2026, 12, 22, tzinfo=UTC)

    yahoo = YahooClient(load)
    app.dependency_overrides[get_yahoo] = lambda: yahoo
    body = client.get("/api/intraday/AAPL?range=1d").json()
    assert set(body) == {"data", "source", "asOf", "delayed"}
    assert body["asOf"] == "2026-12-21T21:00:00Z"
    assert client.get("/api/intraday/btc/usd?range=1mo").status_code == 200
    assert client.get("/api/intraday/AAPL?range=1y").status_code == 422
    assert calls == ["5m", "60m"]


def test_bars_as_of_is_the_last_trade_not_midnight():
    zone = ZoneInfo("America/New_York")
    close = datetime(2026, 12, 22, 16, 0, tzinfo=zone)
    assert bars_as_of("2026-12-22", False, zone, close) == close
    assert bars_as_of("2026-12-21", True, zone, close) == close
    # Fehlt die neueste Kerze, darf der Zeitstempel nicht aktueller sein als die Daten.
    assert bars_as_of("2026-12-21", False, zone, close) == datetime(2026, 12, 22, tzinfo=zone)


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
        hub.quotes["AAPL"] = ({"c": 110, "pc": 100, "t": NOW}, NOW)
        await hub._on_finnhub({"type": "trade", "data": [
            {"s": "AAPL", "p": 121, "t": NOW * 1000 + 1}, {"s": "AAPL", "p": 120, "t": NOW * 1000}]})
        await hub._on_kraken({"channel": "ticker", "data": [
            {"symbol": "BTC/USD", "last": 5, "change": 1, "change_pct": 25}]})
        return a.got, b.got

    stock, crypto = asyncio.run(run())
    assert [(m["symbol"], m["price"], m["change"]) for m in stock] == [("AAPL", 121, 21)]
    assert [(m["symbol"], m["changePercent"]) for m in crypto] == [("BTC/USD", 25)]


@pytest.mark.parametrize("span", ["1mo", "3mo", "6mo", "1y", "2y", "5y"])
def test_weekly_history_starts_on_monday(span):
    starts = []

    def load(_symbol, _interval, start):
        starts.append(start)
        return frame(), datetime.now(UTC)

    asyncio.run(YahooClient(load).history("AAPL", "1wk", span))
    assert starts[0].weekday() == 0
