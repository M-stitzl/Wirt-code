"""Echte Quellen. Aufruf: pytest -m live"""
import time

import pytest
from fastapi.testclient import TestClient

from app.main import app

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize("path", [
    "/api/search?q=apple", "/api/profile/AAPL", "/api/bars/AAPL", "/api/bars/BTC/USD?range=3mo",
    "/api/fundamentals/AAPL", "/api/fundamentals/MSFT?period=quarterly", "/api/news/AAPL"])
def test_envelope(client, path):
    r = client.get(path)
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"data", "source", "asOf", "delayed"}
    assert body["data"]


def test_unknown_symbol_is_404(client):
    assert client.get("/api/bars/ZZZZQQ").status_code == 404
    assert client.get("/api/fundamentals/ZZZZQQ").status_code == 404


def test_bad_parameter_uses_error_format(client):
    r = client.get("/api/bars/AAPL?range=9y")
    assert r.status_code == 422 and set(r.json()) == {"error"}


def test_btc_moves(client):
    with client.websocket_connect("/ws/quotes") as ws:
        ws.send_json({"subscribe": ["BTC/USD", "AAPL"]})
        seen, end = {}, time.time() + 30
        while time.time() < end and not (len(seen.get("BTC/USD", [])) >= 2 and seen.get("AAPL")):
            m = ws.receive_json()
            assert m["type"] == "quote", m
            seen.setdefault(m["symbol"], []).append(m["price"])
    assert len(seen["BTC/USD"]) >= 2 and seen["AAPL"]
