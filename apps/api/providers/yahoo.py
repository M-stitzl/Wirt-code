"""Kurshistorie über yfinance. Inoffiziell, nur für persönliche Nutzung."""

import asyncio
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pandas as pd
import yfinance as yf

from providers.cache import TTLCache
from providers.errors import MarketError

yf.config.debug.hide_exceptions = False

RANGE_DAYS = {"1mo": 31, "3mo": 92, "6mo": 183, "1y": 366, "2y": 731, "5y": 1827, "10y": 3653}
# Vorlauf in Kalendertagen, damit der SMA 200 schon am linken Rand stimmt.
WARMUP_DAYS = {"1d": 310, "1wk": 1450}
# Kerzenlänge in Minuten und Kalendertage, die geladen werden. Genug für Wochenende und Feiertage.
# Yahoo liefert 1-Minuten-Kerzen nur für 7 Tage, 5 bis 30 Minuten für 60 Tage.
INTRADAY = {"1h": (1, 6), "1d": (5, 6), "5d": (15, 12), "1mo": (60, 31)}


def load_history(symbol: str, interval: str, start: date) -> tuple[pd.DataFrame, datetime]:
    """Kerzen, dazu der Zeitpunkt des letzten Kurses."""
    ticker = yf.Ticker(symbol.replace("/", "-").replace(".", "-"))
    frame = ticker.history(start=start.isoformat(), interval=interval, auto_adjust=True)
    moment = ticker.get_history_metadata().get("regularMarketTime")
    return frame, pd.Timestamp(moment).to_pydatetime() if moment else datetime.now(UTC)


def load_latest(ticker: str) -> tuple[pd.Series, float, datetime]:
    """Schlusskurse der letzten Tage, dazu letzter Kurs mit Zeitpunkt in Börsenzeit."""
    source = yf.Ticker(ticker)
    closes = source.history(period="5d", interval="1d", auto_adjust=False)["Close"]
    meta = source.get_history_metadata()
    moment = pd.Timestamp(meta["regularMarketTime"]).to_pydatetime()
    return closes, float(meta["regularMarketPrice"]), moment


def load_outlook(symbol: str) -> dict[str, Any]:
    """Nächster Quartalstermin, Gewinnüberraschungen und Analystenmeinungen."""
    ticker = yf.Ticker(symbol.replace(".", "-"))
    info = ticker.info
    moment = info.get("earningsTimestampStart")
    history, opinions = ticker.earnings_history, ticker.recommendations
    surprises = [] if history is None or history.empty else history["surprisePercent"].dropna()
    rows = [] if opinions is None or opinions.empty else opinions.to_dict("records")
    return {
        "nextEarnings": {
            "date": pd.Timestamp(moment, unit="s", tz="America/New_York").date(),
            # Ohne Angabe gilt ein Termin als geschätzt.
            "estimated": info.get("isEarningsDateEstimate") is not False,
        }
        if moment
        else None,
        "surprises": [float(value) for value in surprises],
        "recommendations": {row["period"]: row for row in rows},
    }


class YahooClient:
    def __init__(
        self,
        load: Callable[[str, str, date], tuple[pd.DataFrame, datetime]] = load_history,
        latest: Callable[[str], tuple[pd.Series, float, datetime]] = load_latest,
        outlook: Callable[[str], dict[str, Any]] = load_outlook,
    ) -> None:
        self._load = load
        self._latest = latest
        self._outlook = outlook
        self._outlook_gate = asyncio.Semaphore(6)
        self._cache = TTLCache(192)

    async def history(
        self, symbol: str, interval: str, span: str
    ) -> tuple[pd.DataFrame, datetime, date]:
        """Kurse inklusive Vorlauf, Zeitpunkt des letzten Kurses, erster gewünschter Tag."""
        first = datetime.now(UTC).date() - timedelta(days=RANGE_DAYS[span])
        start = first - timedelta(days=WARMUP_DAYS[interval])
        if interval == "1wk":
            # Yahoo zählt Wochen ab dem Startdatum: nur ab Montag sind es Handelswochen.
            start -= timedelta(days=start.weekday())

        async def load() -> tuple[pd.DataFrame, datetime]:
            frame, moment = await self._call(symbol, self._load, symbol, interval, start)
            if frame is None or frame.empty:
                raise MarketError(404, f"Keine Kurshistorie für {symbol} gefunden")
            return frame, moment

        frame, moment = await self._cache.get(f"{symbol}:{interval}:{start}", 300, load)
        return frame, moment, first

    async def intraday(self, symbol: str, span: str) -> tuple[pd.DataFrame, datetime]:
        """Kerzen innerhalb des Tages, dazu der Zeitpunkt des letzten Kurses."""
        minutes, days = INTRADAY[span]
        start = datetime.now(UTC).date() - timedelta(days=days)

        async def load() -> tuple[pd.DataFrame, datetime]:
            frame, moment = await self._call(symbol, self._load, symbol, f"{minutes}m", start)
            if frame is None or frame.empty:
                raise MarketError(404, f"Keine Kurse innerhalb des Tages für {symbol} gefunden")
            return frame, moment

        return await self._cache.get(f"{symbol}:{minutes}m:{start}", 60, load)

    async def latest(self, ticker: str) -> tuple[pd.Series, float, datetime]:
        return await self._cache.get(
            f"latest:{ticker}", 60, lambda: self._call(ticker, self._latest, ticker)
        )

    async def outlook(self, symbol: str) -> dict[str, Any]:
        async def load() -> dict[str, Any]:
            async with self._outlook_gate:
                return await self._call(symbol, self._outlook, symbol)

        return await self._cache.get(f"outlook:{symbol}", 6 * 3600, load)

    async def _call(self, symbol: str, load: Callable[..., Any], *args: Any) -> Any:
        try:
            return await asyncio.wait_for(asyncio.to_thread(load, *args), 30)
        except TimeoutError as error:
            raise MarketError(504, "Yahoo antwortet nicht rechtzeitig") from error
        except Exception as error:  # yfinance wirft je nach Lage sehr verschiedene Fehler
            name = type(error).__name__
            if "RateLimit" in name:
                raise MarketError(429, "Yahoo begrenzt gerade die Abrufe, kurz warten") from error
            if "Missing" in name or "Invalid" in name:
                raise MarketError(404, f"Keine Kurshistorie für {symbol} gefunden") from error
            raise MarketError(502, f"Yahoo-Abruf fehlgeschlagen ({name})") from error
