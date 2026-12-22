from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from analytics.fundamentals import NoFundamentals
from providers.sec import SecClient, SecError, SecNotFound
from routers import company

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.sec = SecClient()
    yield
    await app.state.sec.close()


app = FastAPI(title="Finanzterminal API", lifespan=lifespan)
app.include_router(company.router)


@app.exception_handler(SecNotFound)
@app.exception_handler(NoFundamentals)
async def not_found(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=404)


@app.exception_handler(SecError)
async def sec_failed(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=502)
