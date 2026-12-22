"use client";

import { useEffect, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";
import { PriceChart, Sparkline } from "@/components/chart";
import { Icon } from "@/components/icon";
import { barsPath, Insight, Markets, News, NO_FILINGS, Panel, SampleFacts, usePrice } from "@/components/panels";
import { useApi, useQuotes } from "@/lib/api";
import type { Feed } from "@/lib/api";
import { demoName } from "@/lib/demo";
import { change, currencyOf, isCrypto, money, sourceName, stamp, tone, ZoneContext, ZONES } from "@/lib/format";
import type { Zone } from "@/lib/format";
import type { Bar, Quote, Range, SearchHit } from "@/lib/types";
import { useProfile } from "./company/api";
import { FundamentalsPanel, KeyFigures, ProfilePanel } from "./company/panels";

type Command = "GP" | "DES" | "FA" | "CN" | "W";
type View = "Terminal" | "Watchlist" | "Markets" | "News" | "Settings";

const COMMANDS: Record<Command, string> = { GP: "Price chart", DES: "Company profile", FA: "Fundamentals", CN: "Company news", W: "Watchlist" };
const VIEWS: View[] = ["Terminal", "Watchlist", "Markets", "News", "Settings"];
const RANGES: Record<Range, string> = { "1mo": "1M", "3mo": "3M", "6mo": "6M", "1y": "1Y", "5y": "5Y" };
const RANGE_KEYS = Object.keys(RANGES) as Range[];
const ZONE_KEYS = Object.keys(ZONES) as Zone[];
const FEED: Record<Feed["status"], string> = { demo: "Sample data", connecting: "Connecting…", open: "Backend connected", offline: "Backend offline" };

const isCommand = (word: string): word is Command => Object.hasOwn(COMMANDS, word);
/** Krypto heißt im Backend BTC/USD. Gibt null zurück, wenn das kein Symbol sein kann. */
function toSymbol(word: string): string | null {
  const symbol = word === "BTC" ? "BTC/USD" : word.replace(/^(\w+)-USD$/, "$1/USD");
  return /^[A-Z][A-Z0-9.\-]{0,9}(\/[A-Z]{3,5})?$/.test(symbol) ? symbol : null;
}

/** NYSE-Kernhandel Mo–Fr 9:30–16:00 New York, ohne Feiertage. */
function marketOpen(date: Date) {
  const local = new Date(date.toLocaleString("en-US", { timeZone: "America/New_York" }));
  const minutes = local.getHours() * 60 + local.getMinutes();
  return local.getDay() % 6 !== 0 && minutes >= 570 && minutes < 960;
}

/** Wartet beim Tippen kurz, damit nicht jeder Buchstabe das Finnhub-Limit belastet. */
function useSearch(text: string): SearchHit[] {
  const [query, setQuery] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setQuery(text), 250);
    return () => clearTimeout(timer);
  }, [text]);
  const { result } = useApi<SearchHit[]>(query && query === text ? `/api/search?q=${encodeURIComponent(query)}` : null);
  return result?.data ?? [];
}

type Suggestion = { key: string; label: string };

function SuggestionList({ items, selected, onPick }: { items: Suggestion[]; selected: number; onPick: (key: string) => void }) {
  return (
    <div className="list">
      {items.map(({ key, label }, i) => (
        <button key={key} type="button" className={i === selected ? "on" : ""} onMouseDown={(e) => e.preventDefault()} onClick={() => onPick(key)}>
          <b>{key}</b><span className="mute">{label}</span>
        </button>
      ))}
    </div>
  );
}

function StockName({ symbol }: { symbol: string }) {
  const profile = useProfile(symbol);
  return <>{profile.status === "ready" ? `${profile.data.name.toUpperCase()} (${symbol})` : symbol}</>;
}

function AssetHeader({ symbol, live, zone, name }: { symbol: string; live?: Quote; zone: Zone; name?: string }) {
  const { quote, bars } = usePrice(symbol, live);
  const currency = currencyOf(symbol);
  return (
    <header>
      <span className="mono" aria-hidden="true">{symbol[0]}</span>
      <div>
        <h1>{name ? `${name.toUpperCase()} (${symbol})` : isCrypto(symbol) ? symbol : <StockName symbol={symbol} />}</h1>
        <div className="quote n">
          <strong>{quote ? money(quote.price, currency) : "–"}</strong>
          {quote && (
            <span className={tone(quote.changePercent)}>
              {change(quote.changePercent)}
              {quote.change !== null && ` (${quote.change >= 0 ? "+" : "-"}${money(Math.abs(quote.change), currency)})`}
            </span>
          )}
        </div>
      </div>
      <div className="source">
        {quote ? (
          <>Source: <b>{sourceName(quote.source)}</b>{quote.delayed && " (delayed)"}<br /> As of {stamp(quote.asOf, zone)}</>
        ) : (
          bars.error ? "No price available" : "Loading…"
        )}
      </div>
    </header>
  );
}

function WatchRow({ symbol, live, zone, onOpen, onRemove }: { symbol: string; live?: Quote; zone: Zone; onOpen: () => void; onRemove?: () => void }) {
  const { quote, bars } = usePrice(symbol, live);
  return (
    <tr onClick={onOpen}>
      <td><button type="button">{symbol}</button></td>
      <td className="n">
        {quote ? money(quote.price, currencyOf(symbol)) : bars.error ? "–" : "…"}
        <small title={quote && stamp(quote.asOf, zone)}>{quote ? `${sourceName(quote.source)}${quote.delayed ? ", delayed" : ""}` : bars.error?.message}</small>
      </td>
      <td className={`n ${tone(quote?.changePercent)}`}>{change(quote?.changePercent)}</td>
      <td className="right">{bars.result && <Sparkline bars={bars.result.data} />}</td>
      {onRemove && (
        <td className="right">
          <button type="button" className="remove" aria-label={`Remove ${symbol}`} onClick={(e) => { e.stopPropagation(); onRemove(); }}>✕</button>
        </td>
      )}
    </tr>
  );
}

function ChartPanel({ symbol, range, onRange }: { symbol: string; range: Range; onRange: (range: Range) => void }) {
  const state = useApi<Bar[]>(barsPath(symbol, range), 300_000);
  return (
    <div className="body">
      <div className="ranges">
        {RANGE_KEYS.map((r) => (
          <button key={r} type="button" className={r === range ? "on" : ""} aria-pressed={r === range} onClick={() => onRange(r)}>{RANGES[r]}</button>
        ))}
      </div>
      <div className="plot">
        <Panel state={state}>{(bars) => <PriceChart bars={bars} symbol={symbol} range={range} />}</Panel>
      </div>
    </div>
  );
}

export default function Home() {
  const [view, setView] = useState<View>("Terminal");
  const [symbol, setSymbol] = useState("AAPL");
  const [command, setCommand] = useState<Exclude<Command, "W">>("GP");
  const [range, setRange] = useState<Range>("1y");
  const [zone, setZone] = useState<Zone>("UTC");
  const [watchlist, setWatchlist] = useState(["AAPL", "MSFT", "NVDA", "GOOGL", "BTC/USD"]);
  const [input, setInput] = useState("AAPL GP");
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState<"command" | "search" | null>(null);
  const [selected, setSelected] = useState(-1);
  const [history, setHistory] = useState<string[]>([]);
  const [historyIndex, setHistoryIndex] = useState(-1);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const [newSymbol, setNewSymbol] = useState("");
  const [now, setNow] = useState<Date | null>(null);
  const commandRef = useRef<HTMLInputElement>(null);
  const feed = useQuotes([...watchlist, symbol]);

  useEffect(() => {
    const tick = () => setNow(new Date());
    tick();
    const timer = setInterval(tick, 1000);
    const focus = (event: globalThis.KeyboardEvent) => {
      if (event.key === "/" && !(document.activeElement instanceof HTMLInputElement)) {
        event.preventDefault();
        commandRef.current?.focus();
      }
    };
    window.addEventListener("keydown", focus);
    return () => {
      clearInterval(timer);
      window.removeEventListener("keydown", focus);
    };
  }, []);

  const demo = feed.status === "demo";
  const sample = <SampleFacts symbol={symbol} />;
  // FA und DES laden neu, sobald das Backend erreichbar wird.
  const company = feed.status === "open" ? "connected" : "waiting";
  const isOpen = now !== null && marketOpen(now);

  const parts = input.toUpperCase().trimStart().split(/\s+/);
  const current = parts[parts.length - 1];
  const before = parts.slice(0, -1);
  const needsSymbol = !before.some((p) => !isCommand(p));
  const query = open === "search" ? search.trim() : open === "command" && needsSymbol && !isCommand(current) ? current : "";
  const hits: Suggestion[] = useSearch(query).map((hit) => ({ key: hit.symbol, label: hit.name }));
  const commandHits: Suggestion[] =
    before.some(isCommand) || (!current && !before.length)
      ? []
      : (Object.keys(COMMANDS) as Command[]).filter((c) => c.startsWith(current)).map((c) => ({ key: c, label: COMMANDS[c] }));
  const items = open === "search" ? hits.slice(0, 8) : open === "command" ? [...commandHits, ...hits].slice(0, 8) : [];

  /** Versteht beide Reihenfolgen: "AAPL GP" und "GP AAPL". */
  function run(text: string) {
    const words = text.trim().toUpperCase().split(/\s+/).filter(Boolean);
    if (!words.length) return;
    setHistory((h) => [words.join(" "), ...h]);
    setHistoryIndex(-1);
    setOpen(null);
    setSelected(-1);
    const next = words.find(isCommand) ?? command;
    const others = words.filter((w) => !isCommand(w));
    const target = others.length ? toSymbol(others[0]) : symbol;
    if (others.length > 1 || target === null) {
      setError("Enter one symbol and one command, for example AAPL GP or BTC/USD GP.");
      return;
    }
    setError("");
    setSymbol(target);
    setInput(`${target} ${next}`);
    if (next === "W") {
      if (others.length) addToWatchlist(target);
      setView("Watchlist");
    } else {
      setCommand(next);
      setView("Terminal");
    }
  }

  const addToWatchlist = (s: string) => setWatchlist((w) => (w.includes(s) ? w : [...w, s]));

  function pick(key: string) {
    if (open === "search") {
      setSearch("");
      run(key);
      return;
    }
    const words = input.trimStart().split(/\s+/);
    words[words.length - 1] = key;
    if (words.length > 1) run(words.join(" "));
    else {
      setInput(`${key} `);
      setSelected(-1);
      commandRef.current?.focus();
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    const inCommand = event.currentTarget === commandRef.current;
    const count = items.length;
    if (count && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      event.preventDefault();
      const down = event.key === "ArrowDown";
      setSelected((s) => (down ? (s + 1) % count : s <= 0 ? count - 1 : s - 1));
    } else if (count && ((event.key === "Tab" && !event.shiftKey) || (event.key === "Enter" && (selected >= 0 || !inCommand)))) {
      event.preventDefault();
      pick(items[Math.max(selected, 0)].key);
    } else if (inCommand && event.key === "ArrowUp" && history.length) {
      event.preventDefault();
      const next = Math.min(historyIndex + 1, history.length - 1);
      setHistoryIndex(next);
      setInput(history[next]);
    } else if (event.key === "Enter" && !inCommand && search.trim()) {
      run(search);
      setSearch("");
    } else if (event.key === "Escape") setOpen(null);
  }

  function addSymbol(event: FormEvent) {
    event.preventDefault();
    const s = toSymbol(newSymbol.trim().toUpperCase());
    if (!s) {
      setError("That is not a valid symbol. Examples: TSLA, BRK.B, BTC/USD.");
      return;
    }
    setError("");
    addToWatchlist(s);
    setNewSymbol("");
    setAdding(false);
  }

  const feedErrors = [...new Set(watchlist.map((s) => feed.errors[s]).filter(Boolean))];
  const newsSymbols = watchlist.filter((s) => !isCrypto(s));

  const watchPanel = (full: boolean) => (
    <section className="panel">
      <div className="title">
        <h2>Watchlist</h2>
        <button type="button" className="plus" aria-label="Add symbol" aria-expanded={adding} onClick={() => setAdding(!adding)}><Icon name="plus" /></button>
      </div>
      {adding && (
        <form className="add" onSubmit={addSymbol}>
          <input autoFocus value={newSymbol} onChange={(e) => setNewSymbol(e.target.value)} placeholder="Symbol, e.g. TSLA" aria-label="Symbol to add" />
          <button type="submit">Add</button>
        </form>
      )}
      <div className="scroll">
        <table className="watch">
          <thead><tr><th>Symbol</th><th>Price</th><th>1D</th><th className="right">1Y</th>{full && <th />}</tr></thead>
          <tbody>
            {watchlist.map((s) => (
              <WatchRow
                key={s}
                symbol={s}
                live={feed.quotes[s]}
                zone={zone}
                onOpen={() => run(`${s} ${command}`)}
                onRemove={full ? () => setWatchlist((w) => w.filter((x) => x !== s)) : undefined}
              />
            ))}
          </tbody>
        </table>
      </div>
      {!watchlist.length && <p className="mute">Your watchlist is empty. Add a symbol with +.</p>}
      {feedErrors.map((message) => <p key={message} className="hint">No live prices: {message}</p>)}
    </section>
  );

  return (
    <ZoneContext.Provider value={zone}>
      <header className="top">
        <div className="logo">
          <svg width="38" height="38" viewBox="0 0 38 38" aria-hidden="true">
            <defs><linearGradient id="logo" x1="0" y1="1" x2="1" y2="0"><stop stopColor="#2fd37a" /><stop offset="1" stopColor="#3aa0ff" /></linearGradient></defs>
            <path d="M2 25h7v12H2zM12 19h7v18h-7zM22 23h7v14h-7zM31 10h6v27h-6z" fill="url(#logo)" />
            <path d="M2 19L14 9l9 7L35 2" fill="none" stroke="url(#logo)" strokeWidth="2.5" />
          </svg>
          <span>QUANTUM<small>TERMINAL</small></span>
        </div>
        <span className={`status ${isOpen ? "up" : "mute"}`}>{isOpen ? "Market Open" : "Market Closed"}</span>
        <button type="button" className="zone n" title="Switch time zone" onClick={() => setZone(ZONE_KEYS[(ZONE_KEYS.indexOf(zone) + 1) % ZONE_KEYS.length])}>
          {now ? now.toLocaleTimeString("en-GB", { timeZone: zone, hour: "2-digit", minute: "2-digit" }) : "--:--"} {ZONES[zone]}<Icon name="down" />
        </button>
        <div className="search">
          <Icon name="search" />
          <input
            value={search}
            placeholder="Search symbol..."
            aria-label="Search symbol"
            autoComplete="off"
            maxLength={60}
            onChange={(e) => { setSearch(e.target.value); setOpen("search"); setSelected(-1); }}
            onKeyDown={onKeyDown}
            onBlur={() => setOpen(null)}
          />
          {open === "search" && items.length > 0 && <SuggestionList items={items} selected={selected} onPick={pick} />}
        </div>
        <span className={`sample ${feed.status}`} role="status">{FEED[feed.status]}</span>
      </header>

      <div className="shell">
        <nav className="side" aria-label="Main">
          {VIEWS.map((v) => (
            <button key={v} type="button" className={v === view ? "on" : ""} aria-current={v === view ? "page" : undefined} onClick={() => setView(v)}>
              <Icon name={v} />{v}
            </button>
          ))}
        </nav>

        <main className="work">
          <div className="cmd">
            <form autoComplete="off" onSubmit={(e) => { e.preventDefault(); run(input); }}>
              <Icon name="prompt" />
              <input
                ref={commandRef}
                value={input}
                aria-label="Command"
                spellCheck={false}
                maxLength={60}
                onFocus={(e) => e.target.select()}
                onChange={(e) => { setInput(e.target.value); setOpen("command"); setSelected(-1); }}
                onKeyDown={onKeyDown}
                onBlur={() => setOpen(null)}
              />
              <em>Enter command...</em>
              <button type="submit" aria-label="Run command"><Icon name="arrow" /></button>
            </form>
            {open === "command" && items.length > 0 && <SuggestionList items={items} selected={selected} onPick={pick} />}
            {error && <p className="error" role="alert">{error}</p>}
          </div>

          {view === "Terminal" && (
            <>
              <div className="mid">
                <section className="panel asset">
                  <AssetHeader key={company} name={demo ? demoName(symbol) : undefined} symbol={symbol} live={feed.quotes[symbol]} zone={zone} />
                  {command === "GP" ? (
                    <ChartPanel symbol={symbol} range={range} onRange={setRange} />
                  ) : (
                    <div className="body text">
                      {command === "DES" && (isCrypto(symbol) ? NO_FILINGS : <ProfilePanel key={company} symbol={symbol} sample={sample} />)}
                      {command === "FA" && (isCrypto(symbol) ? NO_FILINGS : <FundamentalsPanel key={company} symbol={symbol} sample={sample} />)}
                      {command === "CN" && <News symbol={symbol} count={40} />}
                    </div>
                  )}
                </section>
                {watchPanel(false)}
              </div>
              <div className="low">
                <section className="panel">
                  <div className="title"><Icon name="Markets" /><h2>Key fundamentals</h2></div>
                  {isCrypto(symbol) ? NO_FILINGS : <KeyFigures key={company} symbol={symbol} sample={sample} />}
                </section>
                <section className="panel">
                  <div className="title"><Icon name="News" /><h2>Company news</h2><button type="button" onClick={() => run(`${symbol} CN`)}>Show all →</button></div>
                  <News symbol={symbol} count={3} />
                </section>
                <section className="panel insight">
                  <div className="title"><span className="bulb"><Icon name="bulb" /></span><h2>Key insights</h2></div>
                  <InsightPanel symbol={symbol} />
                </section>
              </div>
            </>
          )}

          {view === "Watchlist" && watchPanel(true)}

          {view === "Markets" && (
            <section className="panel">
              <div className="title"><h2>Markets</h2></div>
              <Markets />
            </section>
          )}

          {view === "News" && (
            <section className="panel">
              <div className="title"><h2>Watchlist news</h2></div>
              {newsSymbols.map((s) => <News key={s} symbol={s} count={4} tagged />)}
              {!newsSymbols.length && <p className="mute">Add stocks to your watchlist to see their news here.</p>}
            </section>
          )}

          {view === "Settings" && (
            <section className="panel">
              <div className="title"><h2>Settings</h2></div>
              <label className="setting">Time zone
                <select value={zone} onChange={(e) => setZone(e.target.value as Zone)}>{ZONE_KEYS.map((z) => <option key={z} value={z}>{ZONES[z]}</option>)}</select>
              </label>
              <label className="setting">Chart range
                <select value={range} onChange={(e) => setRange(e.target.value as Range)}>{RANGE_KEYS.map((r) => <option key={r} value={r}>{RANGES[r]}</option>)}</select>
              </label>
              <p className="hint">
                {demo ? "This page shows made-up sample data. Real data needs the backend, see apps/web/README.md." : "Data comes from your own backend."} Settings reset when you reload the page.
              </p>
            </section>
          )}
        </main>
      </div>
    </ZoneContext.Provider>
  );
}

function InsightPanel({ symbol }: { symbol: string }) {
  return <Insight symbol={symbol} bars={useApi<Bar[]>(barsPath(symbol, "1y"), 300_000)} />;
}
