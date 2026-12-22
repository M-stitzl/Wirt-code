from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from analytics.indices import INDICES, index_row
from main import app
from providers.errors import MarketError
from providers.yahoo import YahooClient
from routers.market import get_yahoo

NEW_YORK = ZoneInfo("America/New_York")


def latest(price=110.0, moment=datetime(2026, 12, 22, 16, 30, tzinfo=NEW_YORK)):
    days = pd.DatetimeIndex(["2026-12-18", "2026-12-21", "2026-12-22"], tz=NEW_YORK)
    return pd.Series([90.0, 100.0, 110.0], index=days), price, moment


@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


def use(source):
    client = YahooClient(latest=source)
    app.dependency_overrides[get_yahoo] = lambda: client


def test_change_is_against_previous_trading_day():
    row = index_row("SPX", latest())
    assert (row["previousClose"], row["change"], row["changePercent"]) == (100, 10, 10)
    assert row["asOf"] == "2026-12-22T21:30:00Z"


def test_before_the_open_yesterday_is_compared_with_the_day_before():
    row = index_row("SPX", latest(100.0, datetime(2026, 12, 21, 16, 30, tzinfo=NEW_YORK)))
    assert row["previousClose"] == 90


def test_all_entries_and_oldest_time(client):
    old = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    use(lambda t: latest(moment=old) if t == "^VIX" else latest())
    body = client.get("/api/indices").json()
    assert [r["id"] for r in body["data"]] == list(INDICES)
    assert (body["asOf"], body["delayed"]) == ("2026-12-22T12:00:00Z", True)


def test_one_failure_leaves_a_gap_but_all_failing_is_an_error(client):
    def broken(ticker):
        if ticker == "^VIX":
            raise ValueError
        return latest()

    use(broken)
    rows = {r["id"]: r for r in client.get("/api/indices").json()["data"]}
    assert rows["VIX"]["price"] is None
    assert rows["SPX"]["price"] == 110

    def dead(_):
        raise MarketError(429, "Limit")

    use(dead)
    assert client.get("/api/indices").status_code == 502
