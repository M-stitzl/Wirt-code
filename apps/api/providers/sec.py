"""Adapter für SEC EDGAR: lädt Rohdaten, begrenzt die Abrufrate und cacht auf der Platte.

Fällt die SEC aus, liefert der Adapter die letzte gespeicherte Antwort. `fetched_at` zeigt dann
das alte Abrufdatum. Das Abruflimit gilt je Prozess, also nur einen Uvicorn-Worker starten.
"""

import asyncio
import json
import os
import time
import uuid
from collections.abc import Callable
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
PAUSE_AFTER_ERROR = 30  # Sekunden, in denen ein fehlgeschlagener Abruf nicht wiederholt wird
PAUSE_WHEN_BLOCKED = 60  # nach HTTP 403 oder 429, falls die SEC keine Wartezeit nennt


class SecError(Exception):
    """Die SEC ist nicht erreichbar oder lehnt den Abruf ab."""


class SecNotFound(SecError):
    """Symbol oder Daten existieren bei der SEC nicht."""


def _check_tickers(data: Any) -> bool:
    return isinstance(data, dict) and bool(data) and all(
        isinstance(row, dict) and "ticker" in row and "cik_str" in row for row in data.values()
    )


def _check_facts(data: Any) -> bool:
    return isinstance(data, dict) and "cik" in data and isinstance(data.get("facts"), dict)


def _check_submissions(data: Any) -> bool:
    return isinstance(data, dict) and "cik" in data and "recent" in data.get("filings", {})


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
        self._http = httpx.AsyncClient(timeout=10, transport=transport)
        self._rate_lock = asyncio.Lock()
        self._last_request = 0.0
        self._blocked_until = 0.0
        self._file_locks: dict[str, asyncio.Lock] = {}
        self._failures: dict[str, tuple[float, SecError]] = {}
        self._tickers: tuple[datetime, dict[str, int]] | None = None

    async def close(self) -> None:
        await self._http.aclose()

    async def cik(self, symbol: str) -> int:
        wanted = symbol.strip().upper().replace(".", "-")
        if self._tickers is None or _age(self._tickers[0]) > 24 * HOUR:
            try:
                found = await self._get(TICKERS_URL, "tickers.json", 24 * HOUR, _check_tickers)
            except SecNotFound as error:
                raise SecError("Die Tickerliste der SEC ist nicht verfügbar") from error
            numbers: dict[str, int] = {}
            for row in found.data.values():
                numbers.setdefault(row["ticker"], row["cik_str"])
            self._tickers = (found.fetched_at, numbers)
        if wanted not in self._tickers[1]:
            raise SecNotFound(f"{symbol.upper()} ist bei der SEC nicht als Ticker gelistet")
        return self._tickers[1][wanted]

    async def company_facts(self, cik: int) -> Fetched:
        url = FACTS_URL.format(cik=cik)
        return await self._get(url, f"facts-{cik}.json", 6 * HOUR, _check_facts)

    async def submissions(self, cik: int) -> Fetched:
        url = SUBMISSIONS_URL.format(cik=cik)
        return await self._get(url, f"submissions-{cik}.json", HOUR, _check_submissions)

    async def _get(
        self, url: str, name: str, max_age: float, valid: Callable[[Any], bool]
    ) -> Fetched:
        path = self._cache_dir / name
        async with self._file_locks.setdefault(name, asyncio.Lock()):
            # Dateien haben bis zu 8 MB: im Thread lesen, damit Live-Kurse nicht stocken.
            cached = await asyncio.to_thread(_read, path, valid)
            if cached and _age(cached.fetched_at) < max_age:
                return cached
            try:
                return await self._refresh(url, path, valid)
            except SecNotFound:
                raise
            except SecError:
                if cached:
                    return cached
                raise

    async def _refresh(self, url: str, path: Path, valid: Callable[[Any], bool]) -> Fetched:
        until, error = self._failures.get(url, (0.0, None))
        if error and time.monotonic() < until:
            raise error
        try:
            content = await self._download(url)
            data = await asyncio.to_thread(_parse, content, valid)
        except SecError as failure:
            self._failures[url] = (time.monotonic() + PAUSE_AFTER_ERROR, failure)
            raise
        self._failures.pop(url, None)
        await asyncio.to_thread(_write, path, content)
        return Fetched(data, datetime.now(UTC))

    async def _download(self, url: str) -> bytes:
        if "@" not in self._user_agent:
            raise SecError('SEC_USER_AGENT fehlt in .env, Format: "Name email@example.com"')
        if not self._user_agent.isascii():
            raise SecError("SEC_USER_AGENT darf keine Umlaute enthalten (ü als ue schreiben)")
        async with self._rate_lock:
            if time.monotonic() < self._blocked_until:
                raise SecError("Die SEC begrenzt gerade die Abrufe, kurz warten")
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
        if response.status_code in (403, 429):
            wanted = response.headers.get("Retry-After", "")
            pause = min(int(wanted), 600) if wanted.isdigit() else PAUSE_WHEN_BLOCKED
            self._blocked_until = time.monotonic() + pause
        if response.status_code != 200:
            raise SecError(f"SEC antwortet mit HTTP {response.status_code}")
        return response.content


def _age(moment: datetime) -> float:
    # abs: Eine verstellte Uhr darf den Cache nicht dauerhaft frisch erscheinen lassen.
    return abs((datetime.now(UTC) - moment).total_seconds())


def _parse(content: bytes, valid: Callable[[Any], bool]) -> Any:
    try:
        data = json.loads(content)
    except ValueError as error:
        raise SecError("Die SEC liefert gerade keine lesbaren Daten") from error
    if not valid(data):
        raise SecError("Die SEC liefert Daten in unerwartetem Format")
    return data


def _read(path: Path, valid: Callable[[Any], bool]) -> Fetched | None:
    """Gespeicherte Antwort, None wenn sie fehlt oder beschädigt ist."""
    try:
        fetched_at = datetime.fromtimestamp(path.stat().st_mtime, UTC)
        return Fetched(_parse(path.read_bytes(), valid), fetched_at)
    except (OSError, SecError):
        return None


def _write(path: Path, content: bytes) -> None:
    partial = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        partial.write_bytes(content)
        partial.replace(path)
    except OSError:
        # Unter Windows kann die Datei gesperrt sein. Die Antwort gilt trotzdem.
        partial.unlink(missing_ok=True)
