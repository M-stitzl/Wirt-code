import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from analytics.backtest import _simulate, month_ends, price_table, run_backtest
from main import app
from providers.errors import MarketError
from routers.market import get_yahoo

NAMES = [f"S{i}" for i in range(8)]
SETTINGS = {"lookback": 6, "top": 3, "hold": 2, "cost": 0.001}


def market(days=1300, drifts=None, seed=1):
    """Erfundene Kurse; `drifts` gibt einzelnen Aktien einen dauerhaften Trend."""
    rng = np.random.default_rng(seed)
    steps = rng.normal(0.0003, 0.012, (days, len(NAMES) + 1))
    for column, drift in (drifts or {}).items():
        steps[:, column] += drift
    index = [d.date() for d in pd.bdate_range("2020-01-01", periods=days)]
    return pd.DataFrame(100 * np.exp(steps.cumsum(axis=0)), index=index, columns=[*NAMES, "ETF"])


def test_future_prices_never_change_the_past():
    table = market()
    cut = 900
    changed = table.copy()
    changed.iloc[cut:] = changed.iloc[cut:] * np.linspace(1, 5, len(NAMES) + 1)
    before, after = (run_backtest(t, NAMES, "ETF", **SETTINGS)["series"] for t in (table, changed))
    past = [i for i, day in enumerate(before["dates"]) if day < table.index[cut].isoformat()]
    assert len(past) > 20
    assert [before["strategy"][i] for i in past] == [after["strategy"][i] for i in past]


def test_matches_a_separate_calculation():
    """Dieselbe Regel mit pandas-Tagesrenditen statt Stückzahlen, ohne Kosten."""
    table = market()
    prices, daily = table[NAMES], table[NAMES].pct_change()
    ends = [i for i in month_ends(table) if i >= 126]
    growth, weights = 1.0, None
    for day in range(ends[0] + 1, len(table)):
        if weights is not None:
            moved = weights * (1 + daily.iloc[day])
            growth *= moved.sum()
            weights = moved / moved.sum()
        if day - 1 in ends:
            best = (prices.iloc[day - 1] / prices.iloc[day - 1 - 126]).nlargest(3).index
            weights = pd.Series(0.0, index=NAMES)
            weights[best] = 1 / 3
    result = run_backtest(table, NAMES, "ETF", lookback=6, top=3, hold=1, cost=0)
    assert result["strategy"]["totalReturn"] == pytest.approx(growth - 1, abs=1e-4)


def test_costs_are_charged_on_every_trade():
    prices = np.array([[10.0, 10.0]] * 4)
    values, turnover = _simulate(prices, {0: np.array([0]), 2: np.array([1])}, 0, 0.01)
    # Kauf 1 %, danach Verkauf und Kauf zusammen 2 %.
    assert values == pytest.approx([0.99, 0.99, 0.99 * 0.98, 0.99 * 0.98])
    assert turnover == pytest.approx(1.5)


def test_a_vanished_stock_keeps_its_last_price():
    prices = np.array([[10.0, 10.0], [20.0, 10.0], [np.nan, 10.0], [np.nan, 10.0]])
    values, _ = _simulate(prices, {0: np.array([0]), 3: np.array([1])}, 0, 0)
    assert values == pytest.approx([1, 2, 2, 2])


def test_real_trend_is_approved_and_noise_is_not():
    strong = run_backtest(
        market(drifts={0: 0.002, 1: 0.002, 2: 0.002}), NAMES, "ETF", **SETTINGS)
    assert strong["approved"]
    assert {r["symbol"] for r in strong["ranking"] if r["selected"]} == {"S0", "S1", "S2"}
    passed = sum(
        run_backtest(market(seed=s), NAMES, "ETF", **SETTINGS)["approved"] for s in range(12))
    assert passed <= 1


def test_young_stocks_join_later_and_short_history_is_refused():
    table = market()
    table.loc[table.index[:700], "S7"] = np.nan
    assert run_backtest(table, NAMES, "ETF", **SETTINGS)["months"] > 40
    assert run_backtest(table.iloc[:400], NAMES, "ETF", **SETTINGS) is None


def test_running_month_gives_no_signal():
    table = market(days=30)
    assert [table.index[i].isoformat() for i in month_ends(table)] == ["2020-01-31"]


class FakeYahoo:
    broken: tuple = ()

    async def history(self, symbol, interval, span):
        if symbol in self.broken:
            raise MarketError(404, "unbekannt")
        table = market(seed=sum(map(ord, symbol)))
        index = pd.DatetimeIndex(table.index).tz_localize("America/New_York")
        frame = pd.DataFrame({"Close": table["S0"].to_numpy()}, index=index)
        return frame, index[-1].to_pydatetime(), None


@pytest.fixture
def client():
    fake = FakeYahoo()
    app.dependency_overrides[get_yahoo] = lambda: fake
    with TestClient(app) as test_client:
        yield test_client, fake
    app.dependency_overrides.clear()


def test_endpoint(client):
    http, fake = client
    fake.broken = ("PFE",)
    body = http.get("/api/backtest/momentum?sector=pharma").json()
    assert (body["source"], body["delayed"]) == ("yfinance", True)
    data = body["data"]
    assert data["missing"] == ["PFE"]
    assert "PFE" not in data["symbols"]
    assert data["approved"] == all(data["checks"].values())
    assert len(data["series"]["dates"]) == len(data["series"]["benchmark"])
    fake.broken = ("PPH",)
    assert http.get("/api/backtest/momentum?sector=pharma").status_code == 404


@pytest.mark.parametrize("query", ["sector=oil", "sector=ai&top=1", "sector=ai&lookback=13", ""])
def test_bad_input(client, query):
    assert client[0].get(f"/api/backtest/momentum?{query}").status_code == 422


def test_price_table_uses_the_trading_days_of_the_etf():
    def frame(days):
        return pd.DataFrame({"Close": range(len(days))}, index=pd.DatetimeIndex(days))

    table = price_table({"A": frame(["2026-01-02", "2026-01-03", "2026-01-05"]),
                         "ETF": frame(["2026-01-02", "2026-01-05"])}, "ETF")
    assert table["A"].tolist() == [0, 2]
