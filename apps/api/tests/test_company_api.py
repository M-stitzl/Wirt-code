import httpx
import pytest
from fastapi.testclient import TestClient

from main import app
from providers.sec import SecClient
from routers.company import get_sec
from tests.test_fundamentals import raw, year

TICKERS = {"0": {"cik_str": 1, "ticker": "BRK-B", "title": "Test"}}


@pytest.fixture
def api(tmp_path):
    calls = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if "tickers" in request.url.path:
            return httpx.Response(200, json=TICKERS)
        if "companyfacts" in request.url.path and not api_down:
            return httpx.Response(200, json=raw(Revenues=[year(2023, 120, "2024-02-01")]))
        return httpx.Response(503)

    api_down = []
    sec = SecClient("Test test@example.com", tmp_path, httpx.MockTransport(answer))
    app.dependency_overrides[get_sec] = lambda: sec
    yield TestClient(app), calls, api_down
    app.dependency_overrides.clear()


def test_envelope_symbol_and_cache(api):
    client, calls, _ = api
    body = client.get("/api/fundamentals/brk.b").json()
    assert set(body) == {"data", "source", "asOf", "delayed"}
    assert body["data"]["symbol"] == "BRK-B"
    client.get("/api/fundamentals/BRK-B")
    assert len(calls) == 2  # Ticker und Abschlüsse je einmal, danach Cache


def test_errors(api):
    client, _, down = api
    assert client.get("/api/fundamentals/NOPE").status_code == 404
    assert client.get("/api/fundamentals/BRK-B?period=monthly").status_code == 422
    down.append(True)
    assert client.get("/api/fundamentals/BRK-B").status_code == 502


def test_query_parameters_reach_the_calculation(api):
    client, _, _ = api
    path = "/api/fundamentals/BRK-B"
    assert client.get(f"{path}?asOf=2024-01-31").status_code == 404  # noch nichts gemeldet
    data = client.get(f"{path}?asOf=2024-02-01").json()["data"]
    assert (data["knownAsOf"], len(data["periods"])) == ("2024-02-01", 1)
    assert client.get(path).json()["data"]["knownAsOf"] is None
    assert client.get(f"{path}?asof=2024-01-31").status_code == 422
