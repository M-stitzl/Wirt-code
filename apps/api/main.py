from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from analytics.fundamentals import NoFundamentals
from live import Hub
from providers.errors import MarketError
from providers.finnhub import FinnhubClient
from providers.sec import SecClient, SecError, SecNotFound
from providers.supabase import SupabaseClient
from providers.yahoo import YahooClient
from recorder import Recorder
from routers import backtest, company, ideas, market, paper, preferences, valuation

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.sec = SecClient()
    app.state.finnhub = FinnhubClient()
    app.state.yahoo = YahooClient()
    app.state.supabase = SupabaseClient()
    app.state.hub = Hub(app.state.finnhub)
    app.state.hub.start()

    async def rank(sector: str) -> dict[str, Any]:
        state = app.state
        data, _ = await ideas.build_ideas(state.sec, state.finnhub, state.yahoo, sector)
        return data

    recorder = Recorder(app.state.supabase, rank)
    recorder.start()
    yield
    await recorder.stop()
    await app.state.hub.stop()
    await app.state.supabase.close()
    await app.state.finnhub.close()
    await app.state.sec.close()


app = FastAPI(title="Finanzterminal API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=market.WEB_ORIGINS,
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Content-Type"],
)
app.include_router(company.router)
app.include_router(market.router)
app.include_router(valuation.router)
app.include_router(preferences.router)
app.include_router(backtest.router)
app.include_router(ideas.router)
app.include_router(paper.router)


@app.exception_handler(SecNotFound)
@app.exception_handler(NoFundamentals)
async def not_found(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=404)


@app.exception_handler(SecError)
async def sec_failed(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=502)


@app.exception_handler(MarketError)
async def market_failed(_: Request, error: MarketError) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=error.status)
