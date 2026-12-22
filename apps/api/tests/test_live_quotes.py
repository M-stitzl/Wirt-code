"""Verhalten der Live-Kurse, ohne Netz."""

import asyncio
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from live import Hub
from providers.errors import MarketError

NEW_YORK = ZoneInfo("America/New_York")


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=NEW_YORK).timestamp()


class Finnhub:
    api_key = "test"

    def __init__(self, **quote):
        self.answer, self.calls = quote, 0

    async def quote(self, _):
        self.calls += 1
        if not self.answer:
            raise MarketError(429, "Limit")
        return self.answer


class Browser:
    def __init__(self):
        self.got = []

    async def send_json(self, message):
        self.got.append(message)


@pytest.fixture
def clock(monkeypatch):
    now = [at(21, 12)]
    monkeypatch.setattr(time, "time", lambda: now[0])
    return now


def trades(*items):
    return {"type": "trade", "data": [{"s": "AAPL", "p": p, "t": t * 1000} for p, t in items]}


async def settle(seconds=0.02):
    await asyncio.sleep(seconds)


async def watching(finnhub):
    hub, browser = Hub(finnhub), Browser()
    hub.join(browser)
    await hub.subscribe(browser, ["AAPL"])
    await settle()
    return hub, browser


def test_last_price_of_a_burst_arrives(clock):
    async def run():
        hub, browser = await watching(Finnhub(c=100, pc=90, t=at(21, 11)))
        await settle(0.3)
        for i, price in enumerate((101, 102, 103)):
            await hub._on_finnhub(trades((price, at(21, 12) + i)))
        await settle(0.4)
        return [m["price"] for m in browser.got]

    prices = asyncio.run(run())
    assert prices[-1] == 103
    assert 102 not in prices  # gebremst wird weiterhin


def test_late_trades_do_not_replace_newer_ones(clock):
    async def run():
        hub, browser = await watching(Finnhub(c=100, pc=90, t=at(21, 11)))
        await settle(0.3)
        await hub._on_finnhub(trades((105, at(21, 12) + 0.5)))
        await settle(0.3)
        await hub._on_finnhub(trades((95, at(21, 12) + 0.2)))  # gleiche Sekunde, aber älter
        await settle(0.4)
        return hub.last["AAPL"]["price"], browser.got[-1]["price"]

    assert asyncio.run(run()) == (105, 105)


def test_change_uses_new_close_on_the_next_trading_day(clock):
    async def run():
        # Mittags abonniert: 100 ist noch nicht der Schlusskurs.
        finnhub = Finnhub(c=100, pc=90, t=at(21, 11))
        hub, browser = await watching(finnhub)
        clock[0] = at(22, 8)
        finnhub.answer = {"c": 110, "pc": 90, "t": at(21, 16)}
        await hub._on_finnhub(trades((121, at(22, 8))))  # vor Börsenbeginn
        first = browser.got[-1]
        await settle(0.4)
        await hub._on_finnhub(trades((132, at(22, 10))))
        await settle(0.4)
        return first, browser.got[-1], finnhub.calls

    first, last, calls = asyncio.run(run())
    assert first["change"] != 31  # nie gegen den vorletzten Schlusskurs
    assert (last["price"], last["change"]) == (132, 22)
    assert last["changePercent"] == pytest.approx(20)
    assert calls == 2


def test_after_hours_trade_keeps_the_same_reference(clock):
    async def run():
        clock[0] = at(21, 18)
        hub, browser = await watching(Finnhub(c=110, pc=90, t=at(21, 16)))
        await settle(0.3)
        await hub._on_finnhub(trades((99, at(21, 18))))
        await settle(0.4)
        return browser.got[-1]["change"]

    assert asyncio.run(run()) == 9


def test_failed_refresh_shows_no_change_and_is_not_repeated_per_trade(clock):
    async def run():
        finnhub = Finnhub(c=100, pc=90, t=at(21, 11))
        hub, browser = await watching(finnhub)
        clock[0], finnhub.answer = at(22, 10), {}
        for i in range(5):
            await hub._on_finnhub(trades((120 + i, at(22, 10) + i)))
            await settle()
        await settle(0.4)
        return browser.got[-1], finnhub.calls

    last, calls = asyncio.run(run())
    assert (last["price"], last["change"], last["changePercent"]) == (124, None, None)
    assert calls == 2
