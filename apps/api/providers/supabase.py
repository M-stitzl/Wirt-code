"""Speicher in Supabase: Einstellungen (`preferences`) und Papierdepot (`idea_snapshots`)."""

import os
import re
from datetime import UTC, datetime
from typing import Any

import httpx

from providers.errors import MarketError

# Der Secret Key umgeht alle Zugriffsregeln: nur verschlüsselt oder an den eigenen Rechner senden.
SAFE_URL = re.compile(r"^(https://[a-z0-9.-]+|http://127\.0\.0\.1(:\d+)?)/?$")
PROFILE = re.compile(r"^[a-z0-9_-]{1,30}$")


class SupabaseClient:
    def __init__(
        self,
        url: str | None = None,
        key: str | None = None,
        profile: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        env = os.environ
        self.url = (env.get("SUPABASE_URL", "") if url is None else url).strip().rstrip("/")
        self.key = (env.get("SUPABASE_SECRET_KEY", "") if key is None else key).strip()
        self.profile = (env.get("TERMINAL_PROFILE", "") if profile is None else profile).strip()
        self._http = httpx.AsyncClient(timeout=10, transport=transport)

    async def close(self) -> None:
        await self._http.aclose()

    async def load(self) -> tuple[dict[str, Any], datetime] | None:
        """Gespeicherte Daten dieses Profils, `None` beim ersten Start."""
        self._check_profile()
        rows = await self._request(
            "GET",
            "preferences",
            params={"profile": f"eq.{self.profile}", "select": "data,updated_at"},
        )
        return self._row(rows[0]) if rows else None

    async def save(self, data: dict[str, Any]) -> tuple[dict[str, Any], datetime]:
        self._check_profile()
        rows = await self._request(
            "POST",
            "preferences",
            params={"select": "data,updated_at"},
            headers={"Prefer": "resolution=merge-duplicates,return=representation"},
            json={
                "profile": self.profile,
                "data": data,
                "updated_at": datetime.now(UTC).isoformat(),
            },
        )
        if not rows:
            raise MarketError(502, "Supabase hat das Speichern nicht bestätigt")
        return self._row(rows[0])

    async def snapshots(self) -> list[dict[str, Any]]:
        """Alle festgehaltenen Ranglisten, neueste zuerst. Gelten für alle Profile."""
        return await self._request(
            "GET",
            "idea_snapshots",
            params={"select": "week,sector,day,data,created_at", "order": "week.desc,sector"},
        )

    async def add_snapshot(self, row: dict[str, Any]) -> bool:
        """`False`, wenn es für Woche und Sektor schon einen Eintrag gibt; der bleibt bestehen."""
        added = await self._request(
            "POST",
            "idea_snapshots",
            params={"select": "week"},
            headers={"Prefer": "resolution=ignore-duplicates,return=representation"},
            json=row,
        )
        return bool(added)

    @staticmethod
    def _row(row: dict[str, Any]) -> tuple[dict[str, Any], datetime]:
        return row["data"], datetime.fromisoformat(row["updated_at"])

    def _check_settings(self) -> None:
        names = {
            "SUPABASE_URL": self.url,
            "SUPABASE_SECRET_KEY": self.key,
        }
        missing = [name for name, value in names.items() if not value]
        if missing:
            raise MarketError(503, f"In .env fehlt: {', '.join(missing)}")
        if not SAFE_URL.match(self.url):
            raise MarketError(503, "SUPABASE_URL muss wie https://<projekt>.supabase.co aussehen")

    def _check_profile(self) -> None:
        if not self.profile:
            raise MarketError(503, "In .env fehlt: TERMINAL_PROFILE")
        if not PROFILE.match(self.profile):
            raise MarketError(503, "TERMINAL_PROFILE: nur a-z, 0-9, _ und -, höchstens 30 Zeichen")

    async def _request(
        self, method: str, table: str, headers: dict[str, str] | None = None, **options: Any
    ) -> list[dict[str, Any]]:
        self._check_settings()
        try:
            response = await self._http.request(
                method,
                f"{self.url}/rest/v1/{table}",
                headers={"apikey": self.key} | (headers or {}),
                **options,
            )
        except httpx.HTTPError as error:
            raise MarketError(502, "Supabase ist nicht erreichbar") from error
        if response.status_code in (401, 403):
            raise MarketError(502, "Supabase lehnt den Zugriff ab. Stimmt SUPABASE_SECRET_KEY?")
        if response.status_code == 404:
            raise MarketError(502, f"Die Tabelle {table} fehlt, siehe supabase/migrations")
        if not response.is_success:
            raise MarketError(502, f"Supabase antwortet mit Status {response.status_code}")
        try:
            rows = response.json()
        except ValueError as error:
            raise MarketError(502, "Supabase liefert keine gültige Antwort") from error
        if not isinstance(rows, list):
            raise MarketError(502, "Supabase liefert keine gültige Antwort")
        return rows
