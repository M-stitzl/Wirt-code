"""Live-Kurse für W: eine Verbindung je Quelle, verteilt an alle offenen Browser.

Aktien kommen von Finnhub, Symbole mit Schrägstrich (BTC/USD) von Kraken.
"""
import asyncio
import json
import logging
import re
import time
from contextlib import suppress
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import websockets
from fastapi import WebSocket, WebSocketDisconnect

from contract import stamp
from providers.errors import MarketError
from providers.finnhub import FinnhubClient

log = logging.getLogger("terminal.live")
MAX_STOCKS = 50  # Grenze im Finnhub-Gratisplan
SEND_INTERVAL = 0.25  # höchstens vier Updates pro Sekunde und Symbol
RETRY_SECONDS = 60  # Pause nach dem Laden eines Vortageskurses
EXCHANGE_TIME = ZoneInfo("America/New_York")


SYMBOL = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}(/[A-Z]{3,5})?$")


def iso(seconds: float | None = None) -> str:
    return stamp(datetime.fromtimestamp(seconds, UTC) if seconds else datetime.now(UTC))


def trading_day(seconds: float) -> date:
    return datetime.fromtimestamp(seconds, EXCHANGE_TIME).date()


def is_crypto(symbol: str) -> bool:
    return "/" in symbol


class Hub:
    def __init__(self, finnhub: FinnhubClient) -> None:
        self.finnhub = finnhub
        self.clients: dict[WebSocket, set[str]] = {}
        self.last: dict[str, dict] = {}
        self.traded_at: dict[str, float] = {}  # Zeitpunkt des Kurses in `last`
        self.quotes: dict[str, tuple[dict, float]] = {}  # Finnhub-Kurs und Abrufzeit
        self.refreshed_at: dict[str, float] = {}
        self.waiting: set[str] = set()  # gebremste Symbole, deren letzter Kurs noch folgt
        self.sent_at: dict[str, float] = {}
        self.upstream: dict[str, object] = {}
        self.tasks: list[asyncio.Task] = []
        self.background: set[asyncio.Task] = set()

    def start(self) -> None:
        self.tasks = [asyncio.create_task(self._run("kraken"))]
        if self.finnhub.api_key:
            self.tasks.append(asyncio.create_task(self._run("finnhub")))
        else:
            log.warning("FINNHUB_API_KEY fehlt: keine Live-Kurse für Aktien")

    async def stop(self):
        for t in [*self.tasks, *self.background]:
            t.cancel()
        await asyncio.gather(*self.tasks, *self.background, return_exceptions=True)

    def wanted(self, source: str) -> set[str]:
        every = set().union(*self.clients.values()) if self.clients else set()
        return {s for s in every if is_crypto(s) == (source == "kraken")}

    def join(self, ws: WebSocket) -> None:
        self.clients[ws] = set()

    # --- Browser ---------------------------------------------------------
    async def subscribe(self, ws: WebSocket, raw: list):
        for item in raw[:100]:
            symbol = str(item).strip().upper()
            if not SYMBOL.match(symbol):
                await self._error(ws, symbol[:20], "Ungültiges Symbol")
                continue
            if symbol in self.clients[ws]:
                continue
            source = "kraken" if is_crypto(symbol) else "finnhub"
            wanted = self.wanted(source)
            is_new = symbol not in wanted
            if source == "finnhub" and is_new and len(wanted) >= MAX_STOCKS:
                await self._error(ws, symbol, f"Höchstens {MAX_STOCKS} Live-Aktien gleichzeitig")
                continue
            self.clients[ws].add(symbol)
            if is_new:
                await self._upstream(source, "subscribe", [symbol])
            if symbol in self.last:
                await self._send(ws, self.last[symbol])
            if source == "finnhub":
                self._spawn(self._snapshot(ws, symbol))

    async def unsubscribe(self, ws: WebSocket, symbols: list):
        gone = {str(s).strip().upper() for s in symbols} & self.clients.get(ws, set())
        self.clients.get(ws, set()).difference_update(gone)
        await self._release(gone)

    async def leave(self, ws: WebSocket):
        await self._release(self.clients.pop(ws, set()))

    async def _release(self, symbols: set[str]):
        for source in ("finnhub", "kraken"):
            unused = {s for s in symbols if is_crypto(s) == (source == "kraken")} - self.wanted(source)
            for s in unused:
                for state in (self.last, self.traded_at, self.quotes, self.refreshed_at):
                    state.pop(s, None)
            if unused:
                await self._upstream(source, "unsubscribe", sorted(unused))

    def _spawn(self, coro):
        t = asyncio.create_task(coro)
        self.background.add(t)
        t.add_done_callback(self.background.discard)

    async def _snapshot(self, ws: WebSocket, symbol: str):
        """Letzter Kurs per REST, damit auch nach Börsenschluss etwas dasteht."""
        try:
            await self._load_quote(symbol)
        except MarketError as e:
            await self._error(ws, symbol, str(e))

    async def _load_quote(self, symbol: str):
        self.refreshed_at[symbol] = time.time()
        q = await self.finnhub.quote(symbol)
        if symbol not in self.wanted("finnhub"):
            return  # inzwischen abbestellt
        self.quotes[symbol] = (q, time.time())
        if q["t"] > self.traded_at.get(symbol, 0):
            await self.publish(symbol, q["c"], q["t"], "finnhub", force=True)
        else:  # Der Live-Kurs ist neuer: nur die Tagesveränderung nachtragen.
            known = self.last[symbol]
            await self.publish(
                symbol, known["price"], self.traded_at[symbol], "finnhub", force=True)

    async def _refresh(self, symbol: str):
        with suppress(MarketError):  # Der nächste Versuch folgt nach RETRY_SECONDS.
            await self._load_quote(symbol)

    def _previous_close(self, symbol: str, traded_at: float) -> float | None:
        """Schlusskurs vor dem Handelstag des Kurses; None, solange er nicht bekannt ist."""
        if symbol not in self.quotes:
            return None
        quote, loaded_at = self.quotes[symbol]
        day, quote_day = trading_day(traded_at), trading_day(quote["t"])
        if day == quote_day:
            return quote.get("pc") or None
        # Neuer Handelstag, etwa vor Börsenbeginn: Dann ist der letzte Kurs von Finnhub der
        # gesuchte Schlusskurs, aber nur, wenn er erst an diesem Tag geladen wurde.
        if day > quote_day and trading_day(loaded_at) >= day:
            return quote.get("c") or None
        return None

    async def _error(self, ws: WebSocket, symbol: str, message: str):
        await self._send(ws, {"type": "error", "symbol": symbol, "message": message})

    async def _send(self, ws: WebSocket, msg: dict):
        # Ist der Browser weg, räumt leave() auf.
        with suppress(WebSocketDisconnect, RuntimeError):
            await ws.send_json(msg)

    async def publish(self, symbol, price, traded_at, source, change=None, pct=None, force=False):
        if traded_at < self.traded_at.get(symbol, 0):
            return  # verspätet gemeldeter Handel
        self.traded_at[symbol] = traded_at
        if source == "finnhub":
            pc = self._previous_close(symbol, traded_at)
            if pc:
                change, pct = price - pc, (price / pc - 1) * 100
            elif time.time() - self.refreshed_at.get(symbol, 0) >= RETRY_SECONDS:
                self.refreshed_at[symbol] = time.time()
                self._spawn(self._refresh(symbol))
        msg = {"type": "quote", "symbol": symbol, "price": price, "change": change,
               "changePercent": pct, "source": source, "asOf": iso(traded_at), "delayed": False}
        self.last[symbol] = msg
        wait = self.sent_at.get(symbol, 0) + SEND_INTERVAL - time.monotonic()
        if force or wait <= 0:
            await self._broadcast(symbol)
        elif symbol not in self.waiting:
            self.waiting.add(symbol)
            self._spawn(self._send_later(symbol, wait))

    async def _send_later(self, symbol: str, wait: float):
        await asyncio.sleep(wait)
        self.waiting.discard(symbol)
        await self._broadcast(symbol)

    async def _broadcast(self, symbol: str):
        msg = self.last.get(symbol)
        if msg is None:
            return
        self.sent_at[symbol] = time.monotonic()
        targets = [ws for ws, subs in list(self.clients.items()) if symbol in subs]
        await asyncio.gather(*(self._send(ws, msg) for ws in targets))

    # --- Quellen ---------------------------------------------------------
    async def _upstream(self, source: str, action: str, symbols: list[str]):
        conn = self.upstream.get(source)
        if conn is None or not symbols:
            return  # beim nächsten Verbinden wird alles neu abonniert
        try:
            if source == "kraken":
                await conn.send(json.dumps({"method": action, "params": {
                    "channel": "ticker", "symbol": symbols}}))
            else:
                for s in symbols:
                    await conn.send(json.dumps({"type": action, "symbol": s}))
        except websockets.ConnectionClosed:
            pass

    async def _run(self, source: str):
        url = ("wss://ws.kraken.com/v2" if source == "kraken"
               else f"wss://ws.finnhub.io?token={self.finnhub.api_key}")
        handle = self._on_kraken if source == "kraken" else self._on_finnhub
        delay = 1
        while True:
            try:
                async with websockets.connect(url) as conn:
                    self.upstream[source] = conn
                    await self._upstream(source, "subscribe", sorted(self.wanted(source)))
                    async for raw in conn:
                        delay = 1
                        await handle(json.loads(raw))
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 - die Verbindung muss immer neu starten
                # Nur den Typ loggen: die Finnhub-URL enthält den Key.
                log.warning("%s getrennt (%s), neuer Versuch in %ss",
                            source, type(e).__name__, delay)
            finally:
                self.upstream.pop(source, None)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)

    async def _on_finnhub(self, msg: dict):
        if msg.get("type") != "trade":
            return
        latest = {}
        for t in msg.get("data") or []:
            if t["s"] not in latest or t["t"] >= latest[t["s"]]["t"]:
                latest[t["s"]] = t
        for symbol, t in latest.items():
            await self.publish(symbol, t["p"], t["t"] / 1000, "finnhub")

    async def _on_kraken(self, msg: dict):
        if msg.get("method") == "subscribe" and msg.get("success") is False:
            symbol = msg.get("symbol", "")
            for ws, subs in list(self.clients.items()):
                if symbol in subs:
                    await self._error(ws, symbol, "Kraken kennt dieses Paar nicht")
        if msg.get("channel") == "ticker":
            for t in msg.get("data") or []:
                await self.publish(t["symbol"], t["last"], time.time(), "kraken",
                                   t.get("change"), t.get("change_pct"))
