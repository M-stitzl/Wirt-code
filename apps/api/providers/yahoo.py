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

RANGE_DAYS = {"1mo": 31, "3mo": 92, "6mo": 183, "1y": 366, "2y": 731, "5y": 1827}
# Vorlauf in Kalendertagen, damit der SMA 200 schon am linken Rand stimmt.
WARMUP_DAYS = {"1d": 310, "1wk": 1450}


def load_history(symbol: str, interval: str, start: date) -> pd.DataFrame:
    ticker = yf.Ticker(symbol.replace("/", "-").replace(".", "-"))
    return ticker.history(start=start.isoformat(), interval=interval, auto_adjust=True)


def load_latest(ticker: str) -> tuple[pd.Series, float, datetime]:
    """Schlusskurse der letzten Tage, dazu letzter Kurs mit Zeitpunkt in Börsenzeit."""
    source = yf.Ticker(ticker)
    closes = source.history(period="5d", interval="1d", auto_adjust=False)["Close"]
    meta = source.get_history_metadata()
    moment = pd.Timestamp(meta["regularMarketTime"]).to_pydatetime()
    return closes, float(meta["regularMarketPrice"]), moment


class YahooClient:
    def __init__(
        self,
        load: Callable[[str, str, date], pd.DataFrame] = load_history,
        latest: Callable[[str], tuple[pd.Series, float, datetime]] = load_latest,
    ) -> None:
        self._load = load
        self._latest = latest
        self._cache = TTLCache(64)

    async def history(self, symbol: str, interval: str, span: str) -> tuple[pd.DataFrame, date]:
        """Kurse inklusive Vorlauf, dazu der erste Tag des gewünschten Zeitraums."""
        first = datetime.now(UTC).date() - timedelta(days=RANGE_DAYS[span])
        start = first - timedelta(days=WARMUP_DAYS[interval])

        async def load() -> pd.DataFrame:
            frame = await self._call(symbol, self._load, symbol, interval, start)
            if frame is None or frame.empty:
                raise MarketError(404, f"Keine Kurshistorie für {symbol} gefunden")
            return frame

        return await self._cache.get(f"{symbol}:{interval}:{start}", 300, load), first

    async def latest(self, ticker: str) -> tuple[pd.Series, float, datetime]:
        return await self._cache.get(
            f"latest:{ticker}", 60, lambda: self._call(ticker, self._latest, ticker)
        )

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
