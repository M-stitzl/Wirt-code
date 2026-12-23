"""Endpunkte für die gespeicherte Watchlist und die Einstellungen."""

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from contract import envelope
from providers.supabase import SupabaseClient

router = APIRouter(prefix="/api")

Pair = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9.\-]{0,9}(/[A-Z]{3,5})?$")]


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: Pair
    shares: Annotated[float, Field(gt=0, le=1e9, allow_inf_nan=False)]


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    watchlist: Annotated[list[Pair], Field(max_length=100)]
    zone: Literal["UTC", "Europe/Berlin", "America/New_York"]
    range: Literal["live", "1d", "5d", "1mo", "3mo", "6mo", "1y", "5y"]
    # Vorgabe, damit vor PORT gespeicherte Einstellungen gültig bleiben.
    positions: Annotated[list[Position], Field(max_length=20)] = []


def get_store(request: Request) -> SupabaseClient:
    return request.app.state.supabase


Store = Annotated[SupabaseClient, Depends(get_store)]


@router.get("/preferences")
async def load_preferences(store: Store) -> dict[str, Any]:
    """`data` ist `null`, solange für das Profil nichts Brauchbares gespeichert ist."""
    found = await store.load()
    if found:
        try:
            return envelope(Preferences(**found[0]).model_dump(), "supabase", found[1])
        except (TypeError, ValidationError):
            pass  # Format einer älteren Version: mit den Startwerten weitermachen
    return envelope(None, "supabase", datetime.now(UTC))


@router.put("/preferences")
async def save_preferences(wanted: Preferences, store: Store) -> dict[str, Any]:
    wanted.watchlist = list(dict.fromkeys(wanted.watchlist))
    data, saved_at = await store.save(wanted.model_dump())
    return envelope(data, "supabase", saved_at)
