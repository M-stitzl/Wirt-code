"""Adapter für Finnhub: Suche, Kurs, Kennzahlen und News. Im Gratisplan nur US-Aktien."""

import os
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from providers.cache import TTLCache
from providers.errors import MarketError

BASE_URL = "https://finnhub.io/api/v1/"
HOUR = 3600


class FinnhubClient:
    def __init__(
        self, api_key: str | None = None, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.api_key = os.environ.get("FINNHUB_API_KEY", "") if api_key is None else api_key
        self._http = httpx.AsyncClient(base_url=BASE_URL, timeout=15, transport=transport)
        self._cache = TTLCache()

    async def close(self) -> None:
        await self._http.aclose()

    async def search(self, query: str) -> list[dict[str, Any]]:
        found = await self._get(HOUR, "search", q=query, exchange="US")
        return found.get("result") or []

    async def quote(self, symbol: str) -> dict[str, Any]:
        quote = await self._get(10, "quote", symbol=symbol)
        if not quote.get("t"):
            raise MarketError(404, f"Kein Kurs für {symbol} gefunden")
        return quote

    async def metrics(self, symbol: str) -> dict[str, Any]:
        found = await self._get(HOUR, "stock/metric", symbol=symbol, metric="all")
        return found.get("metric") or {}

    async def peers(self, symbol: str) -> list[str]:
        """Firmen derselben Teilbranche, oft auch die Firma selbst."""
        found = await self._get(24 * HOUR, "stock/peers", symbol=symbol, grouping="subIndustry")
        return [name for name in found or [] if isinstance(name, str)]

    async def news(self, symbol: str, days: int = 14) -> list[dict[str, Any]]:
        today = datetime.now(UTC).date()
        span = {"from": str(today - timedelta(days=days)), "to": str(today)}
        return await self._get(300, "company-news", symbol=symbol, **span)

    async def _get(self, ttl: float, path: str, **params: str) -> Any:
        key = f"{path}?{sorted(params.items())}"
        return await self._cache.get(key, ttl, lambda: self._download(path, params))

    async def _download(self, path: str, params: dict[str, str]) -> Any:
        if not self.api_key:
            raise MarketError(503, "FINNHUB_API_KEY fehlt in .env")
        try:
            response = await self._http.get(
                path, params=params, headers={"X-Finnhub-Token": self.api_key}
            )
        except httpx.HTTPError as error:
            raise MarketError(502, f"Finnhub nicht erreichbar ({type(error).__name__})") from error
        if response.status_code == 401:
            raise MarketError(502, "Finnhub lehnt den API-Key ab")
        if response.status_code == 403:
            raise MarketError(403, "Im Finnhub-Gratisplan nicht enthalten (nur US-Aktien)")
        if response.status_code == 429:
            raise MarketError(429, "Finnhub-Limit erreicht (60 Abrufe/Minute), kurz warten")
        if response.status_code != 200:
            raise MarketError(502, f"Finnhub antwortet mit HTTP {response.status_code}")
        return response.json()
