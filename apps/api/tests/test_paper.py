import asyncio
import json
from datetime import UTC, date, datetime, timedelta

import httpx
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import recorder
from analytics.paper import evaluate, summary
from analytics.universe import SECTORS
from main import app
from providers.supabase import SupabaseClient
from recorder import Recorder, entry, monday
from routers.market import get_yahoo
from routers.preferences import get_store
from tests.test_backtest import FakeYahoo

NAMES = [f"S{i}" for i in range(8)]


def snapshot(day="2026-03-04", created="2026-03-04T22:00:00+00:00", names=NAMES, sector="pharma"):
    ideas = [{"symbol": s, "rank": i + 1, "score": 90 - i, "coverage": 1, "scores": {}}
             for i, s in enumerate(names)]
    return {"week": monday(date.fromisoformat(day)).isoformat(), "sector": sector, "day": day,
            "created_at": created, "data": {"weights": {}, "ideas": ideas}}


def table(days=80, start="2026-03-02"):
    """S0 steigt täglich am stärksten, S7 am wenigsten; der ETF steht still."""
    index = [d.date() for d in pd.bdate_range(start, periods=days)]
    steps = np.arange(days)
    frame = {s: 100 * (1.008 - 0.001 * i) ** steps for i, s in enumerate(NAMES)}
    return pd.DataFrame(frame | {"ETF": 50.0}, index=index)


def test_finished_snapshot_matches_hand_calculation():
    result = evaluate(snapshot(), table(), "ETF")
    assert (result["status"], result["entryDate"], result["daysHeld"]) == (
        "finished", "2026-03-05", 40)
    gross = np.mean([(1.008 - 0.001 * i) ** 40 for i in range(5)])
    assert result["top"] == pytest.approx(gross * 0.999**2 - 1, abs=1e-4)
    assert result["benchmark"] == 0
    assert result["excessVsBenchmark"] == result["top"]
    assert result["excessVsWholeList"] > 0
    assert result["rankCorrelation"] == 1


def test_prices_after_the_end_change_nothing():
    prices = table()
    changed = prices.copy()
    changed.iloc[44:] *= 3  # Kauf an Position 3, Verkauf an Position 43
    assert evaluate(snapshot(), prices, "ETF") == evaluate(snapshot(), changed, "ETF")


@pytest.mark.parametrize(("created", "bought"), [
    ("2026-03-04T12:00:00+00:00", "2026-03-05"),
    ("2026-03-07T12:00:00+00:00", "2026-03-09"),  # Samstag: Kauf erst am Montag
    ("2026-03-06T03:00:00+00:00", "2026-03-06"),  # in New York noch der 5. März
])
def test_purchase_always_follows_the_recording(created, bought):
    assert evaluate(snapshot(created=created), table(), "ETF")["entryDate"] == bought


def test_waiting_and_running():
    waiting = evaluate(snapshot(), table(days=3), "ETF")
    assert (waiting["status"], waiting["top"]) == ("waiting", None)
    assert [evaluate(snapshot(), table(days=n), "ETF")["status"] for n in (4, 44, 45)] == [
        "running", "running", "finished"]


def test_vanished_and_unknown_stocks():
    prices = table()
    prices.loc[prices.index[10:], "S0"] = np.nan
    result = evaluate(snapshot(names=[*NAMES, "WEG"]), prices, "ETF")
    assert result["picks"][0]["return"] == pytest.approx(1.008**6 - 1, abs=1e-4)
    assert result["withoutPrices"] == ["WEG"]


def test_summary_counts_only_finished():
    done = evaluate(snapshot(), table(), "ETF")
    running = evaluate(snapshot(), table(days=20), "ETF")
    result = summary([done, running])
    assert (result["recorded"], result["finished"], result["enough"]) == (2, 1, False)
    assert result["averageExcessVsBenchmark"] == done["excessVsBenchmark"]
    assert summary([])["averageExcessVsBenchmark"] is None
    assert summary([done] * 8)["enough"] is True


class Database:
    """Verhält sich wie Supabase mit dem Schlüssel (week, sector)."""

    def __init__(self):
        self.rows = {}

    def __call__(self, request):
        assert request.url.path == "/rest/v1/idea_snapshots"
        if request.method == "GET":
            return httpx.Response(200, json=list(self.rows.values()))
        assert "ignore-duplicates" in request.headers["Prefer"]
        row = json.loads(request.content)
        key = (row["week"], row["sector"])
        if key in self.rows:
            return httpx.Response(200, json=[])
        self.rows[key] = row | {"created_at": datetime.now(UTC).isoformat()}
        return httpx.Response(201, json=[{"week": row["week"]}])

    def client(self):
        return SupabaseClient("https://x.supabase.co", "geheim", "", httpx.MockTransport(self))


def ideas(day, score=50, ranked=15):
    return {"pricesUntil": day.isoformat(), "weights": {"momentum": 1}, "ideas": [
        {"symbol": f"A{i}", "rank": i + 1 if i < ranked else None, "score": score, "coverage": 1,
         "scores": {"momentum": 5}, "price": 123.45} for i in range(15)]}


def test_first_ranking_of_the_week_stays(monkeypatch):
    now = datetime(2026, 3, 4, 12, tzinfo=UTC)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(recorder, "datetime", Clock)
    database, calls = Database(), []

    async def rank(sector, score=50):
        calls.append(sector)
        return ideas(date(2026, 3, 4), score)

    writer = Recorder(database.client(), rank)
    assert asyncio.run(writer.record_missing()) == list(SECTORS)
    assert asyncio.run(Recorder(database.client(), rank).record_missing()) == []
    assert calls == list(SECTORS)  # beim zweiten Mal wird nichts mehr geladen
    row = database.rows["2026-03-02", "pharma"]
    assert "123.45" not in json.dumps(row)  # keine Kurse speichern


def test_second_writer_does_not_overwrite():
    database = Database()
    row = entry("ai", ideas(date(2026, 3, 4)), date(2026, 3, 4))
    other = entry("ai", ideas(date(2026, 3, 5), score=99), date(2026, 3, 5))

    async def both():
        store = database.client()
        return await store.add_snapshot(row), await store.add_snapshot(other)

    assert asyncio.run(both()) == (True, False)
    assert database.rows["2026-03-02", "ai"]["data"]["ideas"][0]["score"] == 50


def test_incomplete_or_old_rankings_are_not_recorded():
    today = date(2026, 3, 9)
    assert entry("ai", ideas(today), today) is not None
    assert entry("ai", ideas(today - timedelta(days=3)), today) is None
    assert entry("ai", ideas(today, ranked=11), today) is None
    thin = ideas(today)
    for row in thin["ideas"]:
        row["coverage"] = 0.75
    assert entry("ai", thin, today) is None


def test_recorder_needs_credentials():
    writer = Recorder(SupabaseClient("", "", ""), None)
    writer.start()
    assert writer.task is None


@pytest.fixture
def api():
    database = Database()
    app.dependency_overrides[get_store] = database.client
    app.dependency_overrides[get_yahoo] = FakeYahoo
    yield TestClient(app), database
    app.dependency_overrides.clear()


def test_endpoint(api):
    http, database = api
    empty = http.get("/api/paper?sector=pharma").json()
    assert (empty["data"]["snapshots"], empty["source"]) == ([], "supabase")
    row = snapshot("2021-03-03", "2021-03-03T22:00:00+00:00", ["LLY", "JNJ", "MRK", "PFE", "ALT"])
    database.rows = {1: row, 2: snapshot(sector="ai")}
    body = http.get("/api/paper?sector=pharma").json()
    assert body["source"] == "supabase, yfinance"
    [result] = body["data"]["snapshots"]
    assert (result["status"], result["recordedAt"]) == ("finished", "2021-03-03T22:00:00Z")
    assert {p["symbol"] for p in result["picks"]} >= {"LLY", "ALT"}
    assert http.get("/api/paper?sector=oil").status_code == 422


def test_without_supabase_the_reason_is_shown(api):
    app.dependency_overrides[get_store] = lambda: SupabaseClient("", "", "")
    answer = api[0].get("/api/paper?sector=ai")
    assert answer.status_code == 503
    assert "SUPABASE_URL" in answer.json()["detail"]
