"""Adapter für SEC EDGAR: lädt Rohdaten, begrenzt die Abrufrate und cacht auf der Platte."""

import asyncio
import json
import os
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"

CACHE_DIR = Path(__file__).resolve().parents[1] / ".cache" / "sec"
MIN_INTERVAL = 0.125  # höchstens 8 Abrufe pro Sekunde, erlaubt sind 10
HOUR = 3600


class SecError(Exception):
    """Die SEC ist nicht erreichbar oder lehnt den Abruf ab."""


class SecNotFound(SecError):
    """Symbol oder Daten existieren bei der SEC nicht."""


@dataclass(frozen=True)
class Fetched:
    data: Any
    fetched_at: datetime


def filing_url(cik: int, accession: str) -> str:
    folder = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{folder}/{accession}-index.htm"


class SecClient:
    def __init__(
        self,
        user_agent: str | None = None,
        cache_dir: Path = CACHE_DIR,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._user_agent = user_agent or os.environ.get("SEC_USER_AGENT", "")
        self._cache_dir = cache_dir
        self._http = httpx.AsyncClient(timeout=30, transport=transport)
        self._rate_lock = asyncio.Lock()
        self._last_request = 0.0
        self._file_locks: dict[str, asyncio.Lock] = {}

    async def close(self) -> None:
        await self._http.aclose()

    async def cik(self, symbol: str) -> int:
        wanted = symbol.strip().upper().replace(".", "-")
        tickers = await self._get(TICKERS_URL, "tickers.json", 24 * HOUR)
        for row in tickers.data.values():
            if row["ticker"] == wanted:
                return row["cik_str"]
        raise SecNotFound(f"{symbol.upper()} ist bei der SEC nicht als Ticker gelistet")

    async def company_facts(self, cik: int) -> Fetched:
        return await self._get(FACTS_URL.format(cik=cik), f"facts-{cik}.json", 6 * HOUR)

    async def submissions(self, cik: int) -> Fetched:
        return await self._get(SUBMISSIONS_URL.format(cik=cik), f"submissions-{cik}.json", HOUR)

    async def _get(self, url: str, name: str, max_age: float) -> Fetched:
        path = self._cache_dir / name
        async with self._file_locks.setdefault(name, asyncio.Lock()):
            if path.exists() and time.time() - path.stat().st_mtime < max_age:
                return self._read(path)
            content = await self._download(url)
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(".tmp")
            partial.write_bytes(content)
            partial.replace(path)
            return self._read(path)

    @staticmethod
    def _read(path: Path) -> Fetched:
        fetched_at = datetime.fromtimestamp(path.stat().st_mtime, UTC)
        return Fetched(json.loads(path.read_bytes()), fetched_at)

    async def _download(self, url: str) -> bytes:
        if "@" not in self._user_agent:
            raise SecError('SEC_USER_AGENT fehlt in .env, Format: "Name email@example.com"')
        async with self._rate_lock:
            wait = self._last_request + MIN_INTERVAL - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_request = time.monotonic()
        try:
            response = await self._http.get(url, headers={"User-Agent": self._user_agent})
        except httpx.HTTPError as error:
            raise SecError(f"SEC nicht erreichbar ({type(error).__name__})") from error
        if response.status_code == 404:
            raise SecNotFound("Die SEC hat für diese Firma keine Daten")
        if response.status_code != 200:
            raise SecError(f"SEC antwortet mit HTTP {response.status_code}")
        return response.content
