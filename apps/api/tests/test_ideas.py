from datetime import date, timedelta

import httpx
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from analytics.ideas import catalyst, earnings_facts, percentiles, rank_ideas, scenarios
from main import app
from providers.errors import MarketError
from providers.finnhub import FinnhubClient
from providers.sec import SecNotFound
from routers.company import get_sec
from routers.market import get_finnhub, get_yahoo
from tests.test_backtest import FakeYahoo

TODAY = date(2026, 12, 23)
SOON = {"date": TODAY + timedelta(days=30), "estimated": False}


def outlook(surprise=0.1, event=SOON, before=10, now=10):
    def row(buy):
        return {"strongBuy": 0, "buy": buy, "hold": 10, "sell": 0, "strongSell": 0}

    return {"nextEarnings": event, "surprises": [surprise] * 4,
            "recommendations": {"0m": row(now), "-3m": row(before)}}


def valuation(low, mid, high, price=100):
    return {
        "price": price, "dcf": {"impliedGrowth": 0.05, "perShare": mid},
        "footballField": [{"method": "dcf", "low": low, "mid": mid, "high": high},
                          {"method": "range52Week", "low": 1, "mid": None, "high": 999}],
        "inputs": {"netDebt": {"value": 50}, "securities": {"value": 20}},
    }


def company(**changes):
    return {"name": "X", "valuation": valuation(80, 120, 150), "valuationMissing": None,
            "outlook": outlook(), "marketCap": 100, "dollarVolume": 1e6} | changes


def prices(**ends):
    """Kurse, die in 260 Tagen gleichmäßig von 100 auf den Endwert laufen."""
    days = [d.date() for d in pd.bdate_range(end="2026-12-22", periods=260)]
    return pd.DataFrame({k: np.geomspace(100, v, 260) for k, v in ends.items()}, index=days)


def test_percentiles():
    assert percentiles({"a": 1, "b": 2, "c": 3, "d": None}) == {"a": 0, "b": 50, "c": 100,
                                                                "d": None}
    assert percentiles({"a": 1, "b": 1, "c": 3}) == {"a": 25, "b": 25, "c": 100}
    assert percentiles({"a": 1, "b": 2, "c": None}) == {"a": None, "b": None, "c": None}


def test_break_even_makes_the_expected_return_zero():
    result = scenarios(valuation(80, 120, 150))
    p = result["breakEvenProbability"]
    assert p * result["good"]["return"] + (1 - p) * result["bad"]["return"] == pytest.approx(
        0, abs=1e-4)
    assert result["expectedReturn"] is None
    assert result["good"]["probability"] is None
    assert result["methods"] == ["dcf"]  # die 52-Wochen-Spanne ist kein Wertmaß


@pytest.mark.parametrize("cases", [(110, 120, 150), (50, 60, 90)])
def test_no_break_even_when_price_is_outside(cases):
    assert scenarios(valuation(*cases))["breakEvenProbability"] is None


def test_catalyst_window():
    def on(days, estimated=True):
        event = {"date": TODAY + timedelta(days=days), "estimated": estimated}
        return catalyst(outlook(event=event), TODAY)

    assert on(56)["confirmed"] is False
    assert on(0, estimated=False)["confirmed"] is True
    assert on(57) is None
    assert on(-1) is None


def test_earnings_facts():
    facts = earnings_facts(outlook(surprise=9.0, before=0, now=10))
    assert facts == {"surprise": 0.5, "revision": 0.5}
    assert earnings_facts(None) == {"surprise": None, "revision": None}


def test_ranking_weights_and_arguments():
    table = prices(A=200, B=100, C=60, ETF=110)
    rows = rank_ideas(table, "ETF", {
        "C": company(valuation=valuation(20, 30, 40), outlook=outlook(-0.2, None, 10, 5)),
        "B": company(),
        "A": company(valuation=valuation(90, 150, 200), outlook=outlook(0.3, SOON, 5, 10)),
    }, TODAY)
    assert [(r["rank"], r["symbol"]) for r in rows] == [(1, "A"), (2, "B"), (3, "C")]
    best, _, worst = rows
    s = best["scores"]
    assert best["score"] == pytest.approx(0.25 * s["valuation"] + 0.25 * s["momentum"]
                                          + 0.2 * s["earnings"] + 0.2 * s["catalyst"]
                                          + 0.1 * s["risk"], abs=0.1)
    assert len(best["reasons"]) == 4
    assert [p["type"] for p in best["refutedBy"]] == ["price", "revenueGrowth"]
    assert worst["reasons"] == []
    assert worst["refutedBy"] == []
    assert any("selbst im guten Fall" in text for text in worst["counterarguments"])
    assert best["facts"]["netDebtToMarketCap"] == 0.3


def test_best_of_a_bad_group_gets_no_praise():
    table = prices(A=90, B=80, C=70, ETF=150)
    expensive = company(valuation=valuation(40, 60, 70), outlook=outlook(-0.1))
    rows = rank_ideas(table, "ETF", dict.fromkeys("ABC", expensive), TODAY)
    praise = " ".join(text for row in rows for text in row["reasons"])
    assert "Basiswert" not in praise
    assert "ETF" not in praise
    assert "Erwartung" not in praise


def test_missing_blocks_are_shared_out_or_leave_no_rank():
    table = prices(A=200, B=100, C=60, D=90, E=95, ETF=110)
    empty = company(valuation=None, valuationMissing="fehlt")
    rows = {r["symbol"]: r for r in rank_ideas(table, "ETF", {
        "A": empty, "B": company(), "C": company(), "E": company(),
        "D": company(valuation=None, outlook=None)}, TODAY)}
    assert (rows["A"]["coverage"], rows["B"]["coverage"]) == (0.75, 1)
    assert rows["A"]["score"] is not None
    assert (rows["D"]["score"], rows["D"]["rank"]) == (None, None)
    assert rows["D"]["scores"]["catalyst"] is None
    assert any("Ohne Daten" in text for text in rows["A"]["counterarguments"])


class Outlooks(FakeYahoo):
    async def outlook(self, symbol):
        if symbol == "LMT":
            raise MarketError(502, "weg")
        return outlook(event=None)


class NoReports:
    async def cik(self, symbol):
        raise SecNotFound(f"{symbol} unbekannt")

    async def company_facts(self, cik):
        raise AssertionError("ohne CIK gibt es keinen Abruf")


@pytest.fixture
def client():
    def answer(request):
        return httpx.Response(200, json={"metric": {
            "marketCapitalization": 1000, "3MonthAverageTradingVolume": 2}})

    finnhub, yahoo = FinnhubClient("x", httpx.MockTransport(answer)), Outlooks()
    app.dependency_overrides |= {
        get_finnhub: lambda: finnhub, get_yahoo: lambda: yahoo, get_sec: NoReports}
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_endpoint_survives_missing_sources(client):
    body = client.get("/api/ideas?sector=defense").json()
    data = body["data"]
    assert body["delayed"] is True
    assert data["approved"] is False
    assert sum(data["weights"].values()) == pytest.approx(1)
    assert len(data["ideas"]) == 15
    rows = {r["symbol"]: r for r in data["ideas"]}
    assert rows["GD"]["valuationUnavailable"] == "GD unbekannt"
    assert rows["GD"]["score"] is not None
    assert rows["LMT"]["score"] is None  # ohne Bewertung und Termine fehlt zu viel


def test_unknown_sector(client):
    assert client.get("/api/ideas?sector=oil").status_code == 422
