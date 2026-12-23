import json
import re
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from main import app
from providers.supabase import SupabaseClient
from routers.preferences import get_store

URL = "https://projekt.supabase.co"
GOOD = {"watchlist": ["AAPL", "BRK.B", "BTC/USD"], "zone": "Europe/Berlin", "range": "6mo",
        "positions": [{"symbol": "AAPL", "shares": 10}, {"symbol": "BTC/USD", "shares": 0.5}]}


class FakeSupabase:
    """Verhält sich wie die REST-Schnittstelle mit einer Tabelle."""

    def __init__(self, status=200):
        self.rows, self.status, self.requests = {}, status, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        assert request.url.path == "/rest/v1/preferences"
        assert request.headers["apikey"] == "geheim"
        assert "geheim" not in str(request.url)
        if self.status != 200:
            return httpx.Response(self.status, json={"message": "geheim"})
        if request.method == "POST":
            assert "resolution=merge-duplicates" in request.headers["Prefer"]
            row = json.loads(request.content)
            self.rows[row["profile"]] = row
            return httpx.Response(201, json=[row])
        row = self.rows.get(request.url.params["profile"].removeprefix("eq."))
        return httpx.Response(200, json=[row] if row else [])


def client(fake, profile="manuel", url=URL, key="geheim"):
    store = SupabaseClient(url, key, profile, httpx.MockTransport(fake))
    app.dependency_overrides[get_store] = lambda: store
    return TestClient(app)


@pytest.fixture(autouse=True)
def clean_up():
    yield
    app.dependency_overrides.clear()


def test_first_start_then_save_and_load():
    fake = FakeSupabase()
    api = client(fake)
    assert api.get("/api/preferences").json()["data"] is None
    saved = api.put("/api/preferences", json=GOOD)
    assert saved.status_code == 200
    loaded = api.get("/api/preferences").json()
    assert loaded == saved.json()
    assert (loaded["data"], loaded["source"]) == (GOOD, "supabase")
    assert loaded["asOf"].endswith("Z")


def test_profiles_are_separate():
    fake = FakeSupabase()
    client(fake).put("/api/preferences", json=GOOD)
    assert client(fake, "stefan").get("/api/preferences").json()["data"] is None


def test_every_range_of_the_page_can_be_saved():
    source = (Path(__file__).parents[2] / "web/lib/types.ts").read_text(encoding="utf-8")
    ranges = re.findall(r'"(\w+)"', source.split("export type Range =")[1].split(";")[0])
    assert "1y" in ranges
    api = client(FakeSupabase())
    for name in ranges:
        assert api.put("/api/preferences", json=GOOD | {"range": name}).status_code == 200


def test_duplicates_are_removed():
    api = client(FakeSupabase())
    answer = api.put("/api/preferences", json=GOOD | {"watchlist": ["AAPL", "MSFT", "AAPL"]})
    assert answer.json()["data"]["watchlist"] == ["AAPL", "MSFT"]


@pytest.mark.parametrize("wrong", [
    {"watchlist": ["<script>"]},
    {"watchlist": ["AAPL"] * 101},
    {"zone": "Mars"},
    {"range": "7y"},
    {"admin": True},
    {"positions": [{"symbol": "AAPL", "shares": 0}]},
    {"positions": [{"symbol": "AAPL", "shares": 1, "price": 5}]},
    {"positions": [{"symbol": "AAPL", "shares": 1}] * 21},
])
def test_invalid_input_is_never_stored(wrong):
    fake = FakeSupabase()
    assert client(fake).put("/api/preferences", json=GOOD | wrong).status_code == 422
    assert fake.requests == []


def test_data_saved_before_positions_existed_still_loads():
    fake = FakeSupabase()
    old = {k: v for k, v in GOOD.items() if k != "positions"}
    fake.rows["manuel"] = {"data": old, "updated_at": "2026-12-23T00:00:00+00:00"}
    assert client(fake).get("/api/preferences").json()["data"] == old | {"positions": []}


def test_unusable_stored_data_counts_as_empty():
    fake = FakeSupabase()
    fake.rows["manuel"] = {"data": {"alt": 1}, "updated_at": "2026-12-23T00:00:00+00:00"}
    assert client(fake).get("/api/preferences").json()["data"] is None


@pytest.mark.parametrize(("settings", "part"), [
    ({"url": ""}, "SUPABASE_URL"),
    ({"key": ""}, "SUPABASE_SECRET_KEY"),
    ({"profile": ""}, "TERMINAL_PROFILE"),
    ({"profile": "Zu Viel"}, "TERMINAL_PROFILE"),
    ({"url": "http://example.com"}, "https"),
])
def test_missing_or_unsafe_settings_send_nothing(settings, part):
    fake = FakeSupabase()
    answer = client(fake, **settings).get("/api/preferences")
    assert answer.status_code == 503
    assert part in answer.json()["detail"]
    assert fake.requests == []


@pytest.mark.parametrize("status", [401, 403, 404, 500])
def test_errors_do_not_leak_the_answer(status):
    answer = client(FakeSupabase(status)).put("/api/preferences", json=GOOD)
    assert answer.status_code == 502
    assert "geheim" not in answer.text


def test_other_websites_may_not_write():
    ask = {"Access-Control-Request-Method": "PUT", "Access-Control-Request-Headers": "content-type"}
    api = client(FakeSupabase())
    own = api.options("/api/preferences", headers=ask | {"Origin": "http://127.0.0.1:3000"})
    other = api.options("/api/preferences", headers=ask | {"Origin": "https://example.com"})
    assert own.status_code == 200
    assert other.status_code == 400
    assert "access-control-allow-origin" not in other.headers
