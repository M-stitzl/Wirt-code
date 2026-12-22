from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from .common import ApiError
from .config import WEB_ORIGINS
from .live import hub
from .routers import market


@asynccontextmanager
async def lifespan(_: FastAPI):
    hub.start()
    yield
    await hub.stop()


app = FastAPI(title="Finanzterminal API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=WEB_ORIGINS, allow_methods=["GET"])
app.include_router(market.router)


@app.exception_handler(ApiError)
async def api_error(_: Request, e: ApiError):
    return JSONResponse({"error": e.message}, status_code=e.status)


@app.exception_handler(HTTPException)
async def http_error(_: Request, e: HTTPException):
    message = "Adresse nicht gefunden" if e.status_code == 404 else str(e.detail)
    return JSONResponse({"error": message}, status_code=e.status_code, headers=e.headers)


@app.exception_handler(RequestValidationError)
async def bad_params(_: Request, e: RequestValidationError):
    fields = ", ".join(str(x["loc"][-1]) for x in e.errors())
    return JSONResponse({"error": f"Ungültiger Parameter: {fields}"}, status_code=422)


@app.get("/api/health")
async def health():
    return {"ok": True}


@app.websocket("/ws/quotes")
async def quotes(ws: WebSocket):
    origin = ws.headers.get("origin")
    if origin and origin not in WEB_ORIGINS:
        await ws.close(code=1008)
        return
    await ws.accept()
    hub.clients[ws] = set()
    try:
        while True:
            try:
                msg = await ws.receive_json()
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            if isinstance(msg.get("subscribe"), list):
                await hub.subscribe(ws, msg["subscribe"])
            if isinstance(msg.get("unsubscribe"), list):
                await hub.unsubscribe(ws, msg["unsubscribe"])
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        await hub.leave(ws)
