"""Endpunkte für Kursleiste, Suche, GP (Kurshistorie), COMP, PORT, CN (News) und W (Live-Kurse)."""

import asyncio
import re
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

import pandas as pd
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Path,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)

from analytics.bars import bars_as_of, build_bars, build_intraday
from analytics.compare import compare
from analytics.indices import INDICES, index_row
from analytics.portfolio import evaluate
from contract import envelope, stamp
from providers.errors import MarketError
from providers.finnhub import FinnhubClient
from providers.yahoo import INTRADAY, YahooClient

router = APIRouter()

WEB_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000"]

Stock = Annotated[str, Path(pattern=r"^[A-Za-z][A-Za-z0-9.\-]{0,9}$")]
PAIR_PATTERN = r"^[A-Za-z][A-Za-z0-9.\-]{0,9}(/[A-Za-z]{3,5})?$"
StockOrPair = Annotated[str, Path(pattern=PAIR_PATTERN)]
Span = Annotated[Literal["1mo", "3mo", "6mo", "1y", "2y", "5y"], Query(alias="range")]

MAX_COMPARED = 6
# Unsere Aktienkurse enthalten Dividenden, also muss es der Vergleichsindex auch.
BENCHMARK, BENCHMARK_TICKER = "SPX", "^SP500TR"

MAX_POSITIONS = 20
# Nur US-Dollar: Beträge in verschiedenen Währungen darf man nicht addieren.
POSITION = re.compile(r"^(?P<symbol>[A-Z][A-Z0-9.\-]{0,9}(/USD)?):(?P<shares>\d{1,10}(\.\d{1,10})?)$")


def get_finnhub(request: Request) -> FinnhubClient:
    return request.app.state.finnhub


def get_yahoo(request: Request) -> YahooClient:
    return request.app.state.yahoo


Finnhub = Annotated[FinnhubClient, Depends(get_finnhub)]
Yahoo = Annotated[YahooClient, Depends(get_yahoo)]


@router.get("/api/search")
async def search(
    finnhub: Finnhub, q: Annotated[str, Query(min_length=1, max_length=60)]
) -> dict[str, Any]:
    rows = [
        {"symbol": r["symbol"], "name": r["description"], "type": r.get("type") or None}
        for r in (await finnhub.search(q.strip()))[:10]
    ]
    return envelope(rows, "finnhub", datetime.now(UTC))


@router.get("/api/indices")
async def indices(yahoo: Yahoo) -> dict[str, Any]:
    results = await asyncio.gather(
        *(yahoo.latest(ticker) for _, ticker in INDICES.values()), return_exceptions=True
    )
    failed = [r for r in results if isinstance(r, BaseException)]
    unexpected = next((r for r in failed if not isinstance(r, MarketError)), None)
    if unexpected or len(failed) == len(results):
        raise unexpected or failed[0]
    rows = [
        index_row(key, None if isinstance(result, BaseException) else result)
        for key, result in zip(INDICES, results, strict=True)
    ]
    # Der älteste Kurs bestimmt den Stand der ganzen Leiste.
    oldest = min(r[2] for r in results if not isinstance(r, BaseException))
    return envelope(rows, "yfinance", oldest, delayed=True)


@router.get("/api/bars/{symbol:path}")
async def bars(
    symbol: StockOrPair,
    yahoo: Yahoo,
    interval: Literal["1d", "1wk"] = "1d",
    span: Span = "1y",
) -> dict[str, Any]:
    frame, moment, first = await yahoo.history(symbol.upper(), interval, span)
    rows = build_bars(frame, first)
    if not rows:
        raise MarketError(404, "Keine Kurse in diesem Zeitraum")
    as_of = bars_as_of(rows[-1]["time"], interval == "1wk", frame.index.tz, moment)
    return envelope(rows, "yfinance", as_of, delayed=True)


@router.get("/api/intraday/{symbol:path}")
async def intraday(
    symbol: StockOrPair,
    yahoo: Yahoo,
    span: Annotated[Literal["1h", "1d", "5d", "1mo"], Query(alias="range")] = "1d",
) -> dict[str, Any]:
    frame, moment = await yahoo.intraday(symbol.upper(), span)
    rows = build_intraday(frame, span, "/" in symbol)
    if not rows:
        raise MarketError(404, "Keine Kurse in diesem Zeitraum")
    # Nie später als das Ende der letzten Kerze.
    end = datetime.fromisoformat(rows[-1]["time"]) + timedelta(minutes=INTRADAY[span][0])
    return envelope(rows, "yfinance", min(moment, end), delayed=True)


Loaded = dict[str, tuple[pd.DataFrame, datetime, date]]


async def _histories(
    yahoo: YahooClient, symbols: list[str], span: str, benchmark: bool
) -> tuple[Loaded, dict[str, MarketError]]:
    """Lädt alle Kurse gleichzeitig und trennt Ergebnisse von Fehlern."""
    tickers = {symbol: symbol for symbol in symbols}
    if benchmark:
        tickers[BENCHMARK] = BENCHMARK_TICKER
    results = await asyncio.gather(
        *(yahoo.history(ticker, "1d", span) for ticker in tickers.values()),
        return_exceptions=True,
    )
    loaded, failed = {}, {}
    for symbol, result in zip(tickers, results, strict=True):
        if isinstance(result, MarketError):
            failed[symbol] = result
        elif isinstance(result, BaseException):
            raise result
        elif result[0]["Close"].dropna().empty or result[0].index[-1].date() < result[2]:
            failed[symbol] = MarketError(404, "Keine Kurse in diesem Zeitraum")
        else:
            loaded[symbol] = result
    return loaded, failed


def _joint_envelope(data: dict[str, Any], loaded: Loaded) -> dict[str, Any]:
    """Der älteste Kurs bestimmt den Stand der gemeinsamen Auswertung."""
    moment = min(moment for _, moment, _ in loaded.values())
    zone = next(iter(loaded.values()))[0].index.tz
    return envelope(data, "yfinance", bars_as_of(data["end"], False, zone, moment), delayed=True)


@router.get("/api/compare")
async def comparison(
    yahoo: Yahoo,
    symbols: Annotated[str, Query(max_length=120)],
    span: Span = "1y",
    benchmark: bool = True,
) -> dict[str, Any]:
    wanted = list(dict.fromkeys(s.strip().upper() for s in symbols.split(",") if s.strip()))
    if not 1 <= len(wanted) <= MAX_COMPARED or not all(re.match(PAIR_PATTERN, s) for s in wanted):
        raise HTTPException(422, f"symbols braucht 1 bis {MAX_COMPARED} gültige Symbole")
    loaded, failed = await _histories(yahoo, wanted, span, benchmark)
    if not any(symbol in loaded for symbol in wanted):
        raise failed[wanted[0]]

    first = next(iter(loaded.values()))[2]
    frames = {symbol: frame for symbol, (frame, _, _) in loaded.items()}
    data = await asyncio.to_thread(compare, frames, first, BENCHMARK if benchmark else None)
    if data is None:
        raise MarketError(404, "Diese Werte haben zu wenige gemeinsame Handelstage")
    data["missing"] = [{"symbol": s, "message": str(error)} for s, error in failed.items()]
    return _joint_envelope(data, loaded)


def _parse_positions(raw: str) -> dict[str, float]:
    shares: dict[str, float] = {}
    for part in filter(None, (p.strip().upper() for p in raw.split(","))):
        match = POSITION.match(part)
        amount = float(match["shares"]) if match else 0
        if not 0 < amount <= 1e9:
            raise HTTPException(422, f"Ungültige Position: {part[:30]}. Format: AAPL:10,MSFT:2.5")
        shares[match["symbol"]] = shares.get(match["symbol"], 0) + amount
    if not 1 <= len(shares) <= MAX_POSITIONS:
        raise HTTPException(422, f"positions braucht 1 bis {MAX_POSITIONS} Positionen")
    return shares


@router.get("/api/portfolio")
async def portfolio(
    yahoo: Yahoo, positions: Annotated[str, Query(max_length=800)], span: Span = "1y"
) -> dict[str, Any]:
    shares = _parse_positions(positions)
    loaded, failed = await _histories(yahoo, list(shares), span, benchmark=True)
    # Ohne eine Position wäre der Depotwert falsch, also lieber gar kein Ergebnis.
    broken = [symbol for symbol in shares if symbol in failed]
    if broken:
        error = failed[broken[0]]
        raise MarketError(error.status, f"{', '.join(broken)}: {error}")

    first = next(iter(loaded.values()))[2]
    frames = {symbol: frame for symbol, (frame, _, _) in loaded.items()}
    data = await asyncio.to_thread(evaluate, frames, shares, first, BENCHMARK)
    if data is None:
        raise MarketError(404, "Diese Werte haben zu wenige gemeinsame Handelstage")
    return _joint_envelope(data, loaded)


@router.get("/api/news/{symbol}")
async def news(
    symbol: Stock, finnhub: Finnhub, limit: Annotated[int, Query(ge=1, le=200)] = 40
) -> dict[str, Any]:
    items = [
        n
        for n in await finnhub.news(symbol.upper())
        if str(n.get("url")).startswith(("https://", "http://"))
    ]
    items.sort(key=lambda n: n["datetime"], reverse=True)
    rows = [
        {
            "id": n["id"],
            "headline": n["headline"],
            "summary": n.get("summary") or None,
            "publisher": n.get("source") or None,
            "url": n["url"],
            "publishedAt": stamp(datetime.fromtimestamp(n["datetime"], UTC)),
        }
        for n in items[:limit]
    ]
    return envelope(rows, "finnhub", datetime.now(UTC))


@router.websocket("/ws/quotes")
async def quotes(ws: WebSocket) -> None:
    # CORS gilt nicht für WebSockets, deshalb fremde Webseiten hier abweisen.
    origin = ws.headers.get("origin")
    if origin and origin not in WEB_ORIGINS:
        await ws.close(code=1008)
        return
    await ws.accept()
    hub = ws.app.state.hub
    hub.join(ws)
    try:
        while True:
            try:
                message = await ws.receive_json()
            except ValueError:
                continue
            if not isinstance(message, dict):
                continue
            if isinstance(message.get("subscribe"), list):
                await hub.subscribe(ws, message["subscribe"])
            if isinstance(message.get("unsubscribe"), list):
                await hub.unsubscribe(ws, message["unsubscribe"])
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        await hub.leave(ws)
