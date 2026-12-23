"""Echte Quellen, läuft nicht in der CI. Aufruf: uv run pytest -m live"""

import os
import time

import pytest
from fastapi.testclient import TestClient

from main import app
from providers.yahoo import load_outlook

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize("path", [
    "/api/indices", "/api/compare?symbols=AAPL,BTC/USD",
    "/api/portfolio?positions=AAPL:10,BTC/USD:0.1", "/api/search?q=apple", "/api/bars/AAPL", "/api/bars/BTC/USD?range=3mo", "/api/news/AAPL"])
def test_market(client, path):
    response = client.get(path)
    assert response.status_code == 200, response.text
    assert response.json()["data"]


@pytest.mark.parametrize("path", [
    "/api/valuation/LMT", "/api/profile/AAPL", "/api/fundamentals/AAPL", "/api/fundamentals/MSFT?period=quarterly"])
def test_sec(client, path):
    if not os.environ.get("SEC_USER_AGENT"):
        pytest.skip("SEC_USER_AGENT fehlt in .env")
    response = client.get(path)
    assert response.status_code == 200, response.text


def test_unknown_symbol(client):
    assert client.get("/api/bars/ZZZZQQ").status_code == 404


def test_live_quotes(client):
    with client.websocket_connect("/ws/quotes") as ws:
        ws.send_json({"subscribe": ["BTC/USD", "AAPL"]})
        seen, end = {"BTC/USD": 0, "AAPL": 0}, time.monotonic() + 30
        while time.monotonic() < end and (seen["BTC/USD"] < 2 or not seen["AAPL"]):
            message = ws.receive_json()
            assert message["type"] == "quote", message
            seen[message["symbol"]] += 1
    assert seen["BTC/USD"] >= 2 and seen["AAPL"]


@pytest.mark.live
def test_yahoo_outlook_has_the_fields_for_ideas():
    found = load_outlook("LLY")
    assert found["nextEarnings"]["date"].year >= 2026
    assert isinstance(found["nextEarnings"]["estimated"], bool)
    assert found["surprises"]
    assert {"0m", "-3m"} <= found["recommendations"].keys()
