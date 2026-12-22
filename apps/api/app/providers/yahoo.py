"""Kurshistorie ueber yfinance. Inoffiziell, nur persoenliche Nutzung."""
import asyncio
from datetime import datetime, timedelta, timezone

import yfinance as yf

from ..common import ApiError, cache

yf.config.debug.hide_exceptions = False

RANGE_DAYS = {"1mo": 31, "3mo": 92, "6mo": 183, "1y": 366, "2y": 731, "5y": 1827}
# Vorlauf in Kalendertagen, damit der SMA 200 schon am linken Rand stimmt.
WARMUP_DAYS = {"1d": 310, "1wk": 1450}


def to_yahoo(symbol: str) -> str:
    if "/" in symbol:
        return symbol.replace("/", "-")
    return symbol.replace(".", "-")


def _load(symbol: str, interval: str, start: datetime):
    return yf.Ticker(to_yahoo(symbol)).history(start=start.date().isoformat(), interval=interval,
                                               auto_adjust=True)


async def history(symbol: str, interval: str, range_: str):
    """DataFrame inklusive Vorlauf, dazu der eigentliche Startzeitpunkt."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=RANGE_DAYS[range_])
    start = cutoff - timedelta(days=WARMUP_DAYS[interval])

    async def load():
        try:
            return await asyncio.wait_for(asyncio.to_thread(_load, symbol, interval, start), 30)
        except TimeoutError as e:
            raise ApiError(504, "Yahoo antwortet nicht rechtzeitig") from e
        except Exception as e:
            name = type(e).__name__
            if "RateLimit" in name:
                raise ApiError(429, "Yahoo begrenzt gerade die Abrufe, kurz warten") from e
            if "Missing" in name or "Invalid" in name:
                raise ApiError(404, f"Keine Kurshistorie für {symbol} gefunden") from e
            raise ApiError(502, f"Yahoo-Abruf fehlgeschlagen ({name})") from e

    df = await cache.get(f"yf:{symbol}:{interval}:{range_}", 300, load)
    if df is None or df.empty:
        raise ApiError(404, f"Keine Kurshistorie für {symbol} gefunden")
    return df, cutoff
