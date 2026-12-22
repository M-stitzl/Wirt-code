"""Live-Kurse: eine Verbindung je Quelle, verteilt an alle offenen Browser.

Aktien kommen von Finnhub, Symbole mit Schraegstrich (BTC/USD) von Kraken.
"""
import asyncio
import json
import logging
import time

import websockets
from fastapi import WebSocket

from .common import ApiError, clean_symbol, iso
from .config import FINNHUB_API_KEY
from .providers import finnhub

log = logging.getLogger("terminal.live")
MAX_STOCKS = 50  # Grenze im Finnhub-Gratisplan
SEND_INTERVAL = 0.25  # hoechstens vier Updates pro Sekunde und Symbol


def is_crypto(symbol: str) -> bool:
    return "/" in symbol


class Hub:
    def __init__(self):
        self.clients: dict[WebSocket, set[str]] = {}
        self.last: dict[str, dict] = {}
        self.prev_close: dict[str, float] = {}
        self.sent_at: dict[str, float] = {}
        self.upstream: dict[str, object] = {}
        self.tasks: list[asyncio.Task] = []
        self.background: set[asyncio.Task] = set()

    def start(self):
        self.tasks = [asyncio.create_task(self._run("kraken"))]
        if FINNHUB_API_KEY:
            self.tasks.append(asyncio.create_task(self._run("finnhub")))
        else:
            log.warning("FINNHUB_API_KEY fehlt: keine Live-Kurse fuer Aktien")

    async def stop(self):
        for t in [*self.tasks, *self.background]:
            t.cancel()
        await asyncio.gather(*self.tasks, *self.background, return_exceptions=True)

    def wanted(self, source: str) -> set[str]:
        every = set().union(*self.clients.values()) if self.clients else set()
        return {s for s in every if is_crypto(s) == (source == "kraken")}

    # --- Browser ---------------------------------------------------------
    async def subscribe(self, ws: WebSocket, raw: list):
        for item in raw[:100]:
            try:
                symbol = clean_symbol(str(item))
            except ApiError as e:
                await self._send(ws, {"type": "error", "symbol": str(item)[:20], "message": e.message})
                continue
            if symbol in self.clients[ws]:
                continue
            source = "kraken" if is_crypto(symbol) else "finnhub"
            wanted = self.wanted(source)
            is_new = symbol not in wanted
            if source == "finnhub" and is_new and len(wanted) >= MAX_STOCKS:
                await self._send(ws, {"type": "error", "symbol": symbol,
                                      "message": f"Höchstens {MAX_STOCKS} Live-Aktien gleichzeitig"})
                continue
            self.clients[ws].add(symbol)
            if is_new:
                await self._upstream(source, "subscribe", [symbol])
            if symbol in self.last:
                await self._send(ws, self.last[symbol])
            if source == "finnhub":
                self._spawn(self._snapshot(ws, symbol))

    async def unsubscribe(self, ws: WebSocket, symbols: set[str]):
        gone = {str(s).strip().upper() for s in symbols} & self.clients.get(ws, set())
        self.clients.get(ws, set()).difference_update(gone)
        await self._release(gone)

    async def leave(self, ws: WebSocket):
        await self._release(self.clients.pop(ws, set()))

    async def _release(self, symbols: set[str]):
        for source in ("finnhub", "kraken"):
            unused = {s for s in symbols if is_crypto(s) == (source == "kraken")} - self.wanted(source)
            for s in unused:
                self.last.pop(s, None)
            if unused:
                await self._upstream(source, "unsubscribe", sorted(unused))

    def _spawn(self, coro):
        t = asyncio.create_task(coro)
        self.background.add(t)
        t.add_done_callback(self.background.discard)

    async def _snapshot(self, ws: WebSocket, symbol: str):
        """Letzter Kurs per REST, damit auch nach Boersenschluss etwas dasteht."""
        try:
            q = await finnhub.quote(symbol)
        except ApiError as e:
            await self._send(ws, {"type": "error", "symbol": symbol, "message": e.message})
            return
        if q.get("pc"):
            self.prev_close[symbol] = q["pc"]
        known = self.last.get(symbol)
        if known and known["asOf"] >= iso(q["t"]):
            await self.publish(symbol, known["price"], known["asOf"], "finnhub", force=True)
        else:
            await self.publish(symbol, q["c"], iso(q["t"]), "finnhub", force=True)

    async def _send(self, ws: WebSocket, msg: dict):
        try:
            await ws.send_json(msg)
        except Exception:
            pass  # Browser ist weg; leave() raeumt auf

    async def publish(self, symbol, price, as_of, source, change=None, pct=None, force=False):
        if change is None and self.prev_close.get(symbol):
            pc = self.prev_close[symbol]
            change, pct = price - pc, (price / pc - 1) * 100
        msg = {"type": "quote", "symbol": symbol, "price": price, "change": change,
               "changePercent": pct, "source": source, "asOf": as_of, "delayed": False}
        self.last[symbol] = msg
        now = time.monotonic()
        if not force and now - self.sent_at.get(symbol, 0) < SEND_INTERVAL:
            return
        self.sent_at[symbol] = now
        targets = [ws for ws, subs in list(self.clients.items()) if symbol in subs]
        await asyncio.gather(*(self._send(ws, msg) for ws in targets))

    # --- Quellen ---------------------------------------------------------
    async def _upstream(self, source: str, action: str, symbols: list[str]):
        conn = self.upstream.get(source)
        if conn is None or not symbols:
            return  # beim naechsten Verbinden wird alles neu abonniert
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
               else f"wss://ws.finnhub.io?token={FINNHUB_API_KEY}")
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
            except Exception as e:
                # Nur den Typ loggen: die Finnhub-URL enthaelt den Key.
                log.warning("%s getrennt (%s), neuer Versuch in %ss", source, type(e).__name__, delay)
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
            await self.publish(symbol, t["p"], iso(t["t"] / 1000), "finnhub")

    async def _on_kraken(self, msg: dict):
        if msg.get("method") == "subscribe" and msg.get("success") is False:
            symbol = msg.get("symbol", "")
            for ws, subs in list(self.clients.items()):
                if symbol in subs:
                    await self._send(ws, {"type": "error", "symbol": symbol,
                                          "message": "Kraken kennt dieses Paar nicht"})
        if msg.get("channel") == "ticker":
            for t in msg.get("data") or []:
                await self.publish(t["symbol"], t["last"], iso(), "kraken",
                                   t.get("change"), t.get("change_pct"))


hub = Hub()
