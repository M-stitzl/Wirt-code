"""Schnelle Tests ohne Netz."""
from datetime import datetime, timezone

import pandas as pd
import pytest

from app.analytics.bars import build_bars
from app.analytics.fundamentals import build_fundamentals
from app.common import ApiError, clean_symbol


def fact(start, end, val, form="10-K", filed="2025-02-01"):
    return {"start": start, "end": end, "val": val, "form": form, "filed": filed, "accn": "0001-25-000001"}


def facts(**tags):
    return {"facts": {"us-gaap": {t: {"units": {"USD": f}} for t, f in tags.items()}}}


def test_annual_uses_latest_filing_and_tag_fallback():
    data = facts(
        Revenues=[fact("2024-01-01", "2024-12-31", 100), fact("2024-01-01", "2024-12-31", 110, filed="2026-02-01")],
        SalesRevenueNet=[fact("2023-01-01", "2023-12-31", 90)],
        NetIncomeLoss=[fact("2024-01-01", "2024-12-31", 11)],
        NetCashProvidedByUsedInOperatingActivities=[fact("2024-01-01", "2024-12-31", 30)],
        PaymentsToAcquirePropertyPlantAndEquipment=[fact("2024-01-01", "2024-12-31", 5)])
    rows, _ = build_fundamentals(data, 1, "annual", 5)
    assert [r["revenue"] for r in rows] == [110, 90]
    assert rows[0]["netMargin"] == 0.1
    assert rows[0]["freeCashFlow"] == 25
    assert rows[1]["freeCashFlow"] is None


def test_gross_profit_is_derived_from_cost():
    year = ("2024-01-01", "2024-12-31")
    data = facts(Revenues=[fact(*year, 100)], CostOfGoodsAndServicesSold=[fact(*year, 30)])
    row = build_fundamentals(data, 1, "annual", 1)[0][0]
    assert (row["grossProfit"], row["grossMargin"], row["grossProfitDerived"]) == (70, 0.7, True)


def test_quarters_are_derived_from_cumulative_values():
    ytd = [("2024-03-31", 10), ("2024-06-30", 25), ("2024-09-30", 45), ("2024-12-31", 70)]
    data = facts(Revenues=[fact("2024-01-01", e, v, "10-Q") for e, v in ytd])
    rows, _ = build_fundamentals(data, 1, "quarterly", 8)
    assert [r["revenue"] for r in rows] == [25, 20, 15, 10]


def test_sma_uses_warmup_but_only_range_is_returned():
    idx = pd.date_range("2025-01-01", periods=30, tz="UTC")
    df = pd.DataFrame({c: range(1, 31) for c in ["Open", "High", "Low", "Close", "Volume"]}, index=idx, dtype=float)
    rows = build_bars(df, datetime(2025, 1, 25, tzinfo=timezone.utc))
    assert len(rows) == 6
    assert rows[0]["sma20"] == sum(range(6, 26)) / 20
    assert rows[0]["sma200"] is None


@pytest.mark.parametrize("bad", ["", "../x", "A B", "AAPL?x=1", "A" * 30])
def test_bad_symbols_are_rejected(bad):
    with pytest.raises(ApiError):
        clean_symbol(bad)


def test_good_symbols():
    assert [clean_symbol(s) for s in ("aapl", "BRK.B", "btc/usd")] == ["AAPL", "BRK.B", "BTC/USD"]


def test_unknown_path_uses_error_format():
    from fastapi.testclient import TestClient
    from app.main import app
    r = TestClient(app).get("/api/profile/BTC/USD")
    assert r.status_code == 404 and set(r.json()) == {"error"}
