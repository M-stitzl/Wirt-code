"use client";

import { useEffect, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";
import { Sparkline } from "@/components/chart";
import { ChartPanel, RANGE_KEYS, RANGES } from "@/components/chart-panel";
import { ComparePanel, MAX_COMPARED } from "@/components/compare";
import { Icon } from "@/components/icon";
import { IdeasPanel } from "@/components/ideas";
import type { IdeaMode } from "@/components/ideas";
import { barsPath, Insight, Markets, News, NO_FILINGS, SampleFacts, usePrice } from "@/components/panels";
import { PortfolioPanel } from "@/components/portfolio";
import { ValuationPanel } from "@/components/valuation";
import { useApi, useQuotes } from "@/lib/api";
import type { Feed } from "@/lib/api";
import { demoName } from "@/lib/demo";
import { EXCHANGES, usMarketOpen } from "@/lib/exchanges";
import { change, currencyOf, isCrypto, money, sourceName, stamp, tone, ZoneContext, ZONES } from "@/lib/format";
import type { Zone } from "@/lib/format";
import { usePreferences } from "@/lib/preferences";
import type { Bar, Position, Quote, Range, SearchHit, Sector } from "@/lib/types";
import { useProfile } from "./company/api";
import { FundamentalsPanel, KeyFigures, ProfilePanel } from "./company/panels";

/** Befehle, die als Reiter beim Wertpapier stehen. */
type Tab = "GP" | "DES" | "FA" | "VAL" | "CN";
type Command = Tab | "COMP" | "PORT" | "IDEA" | "BT" | "W";
type View = "Terminal" | "Watchlist" | "Compare" | "Portfolio" | "Ideas" | "Markets" | "News" | "Settings";

const COMMANDS: Record<Command, string> = { GP: "Chart", DES: "Profile", FA: "Fundamentals", VAL: "Valuation", CN: "News", COMP: "Compare returns", PORT: "Portfolio", IDEA: "Ideas", BT: "Backtest", W: "Watchlist" };
const FUNCTIONS: Tab[] = ["GP", "DES", "FA", "VAL", "CN"];
const VIEWS: View[] = ["Terminal", "Watchlist", "Compare", "Portfolio", "Ideas", "Markets", "News", "Settings"];
const ZONE_KEYS = Object.keys(ZONES) as Zone[];
const FEED: Record<Feed["status"], string> = { demo: "Sample data", connecting: "Connecting…", open: "Backend connected", offline: "Backend offline" };

const isCommand = (word: string): word is Command => Object.hasOwn(COMMANDS, word);
/** Krypto heißt im Backend BTC/USD. Gibt null zurück, wenn das kein Symbol sein kann. */
function toSymbol(word: string): string | null {
  const symbol = word === "BTC" ? "BTC/USD" : word.replace(/^(\w+)-USD$/, "$1/USD");
  return /^[A-Z][A-Z0-9.\-]{0,9}(\/[A-Z]{3,5})?$/.test(symbol) ? symbol : null;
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
  return <>{profile.status === "ready" ? `${profile.data.name} (${symbol})` : symbol}</>;
}

function AssetHeader({ symbol, live, zone, name }: { symbol: string; live?: Quote; zone: Zone; name?: string }) {
  const { quote, bars } = usePrice(symbol, live);
  const currency = currencyOf(symbol);
  return (
    <header>
      <div>
        <h1>{name ? `${name} (${symbol})` : isCrypto(symbol) ? symbol : <StockName symbol={symbol} />}</h1>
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
          <>
            <span>Source <b>{sourceName(quote.source)}</b>{quote.delayed && ", delayed"}</span>
            <time dateTime={quote.asOf}>{stamp(quote.asOf, zone)}</time>
          </>
        ) : (
          bars.error ? "No price available" : "Loading…"
        )}
      </div>
    </header>
  );
}

function WatchRow({ symbol, active, live, zone, onOpen, onRemove }: { symbol: string; active: boolean; live?: Quote; zone: Zone; onOpen: () => void; onRemove?: () => void }) {
  const { quote, bars } = usePrice(symbol, live);
  return (
    <tr onClick={onOpen} className={active ? "on" : undefined}>
      <td><button type="button">{symbol}</button></td>
      <td className="n">
        {quote ? money(quote.price, currencyOf(symbol)) : bars.error ? "–" : "…"}
        <small title={quote && stamp(quote.asOf, zone)}>{quote ? `${sourceName(quote.source)}${quote.delayed ? ", delayed" : ""}` : bars.error?.message}</small>
      </td>
      <td className={`n ${tone(quote?.changePercent)}`}>{change(quote?.changePercent)}</td>
      <td className="right">{bars.result && <Sparkline bars={bars.result.data} />}</td>
      {onRemove && (
        <td className="right">
          <button type="button" className="remove" aria-label={`Remove ${symbol}`} onClick={(e) => { e.stopPropagation(); onRemove(); }}><Icon name="close" /></button>
        </td>
      )}
    </tr>
  );
}

export default function Home() {
  const [view, setView] = useState<View>("Terminal");
  const [symbol, setSymbol] = useState("AAPL");
  const [command, setCommand] = useState<Tab>("GP");
  const [range, setRange] = useState<Range>("1y");
  const [zone, setZone] = useState<Zone>("UTC");
  const [watchlist, setWatchlist] = useState(["AAPL", "MSFT", "NVDA", "GOOGL", "BTC/USD"]);
  const [compared, setCompared] = useState(["AAPL", "MSFT", "NVDA"]);
  const [positions, setPositions] = useState<Position[]>([]);
  const [sector, setSector] = useState<Sector>("pharma");
  const [ideaMode, setIdeaMode] = useState<IdeaMode>("ranking");
  /** Börse, deren Liste rechts steht. null: die eigene Watchlist. */
  const [exchange, setExchange] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState(-1);
  const [history, setHistory] = useState<string[]>([]);
  const [historyIndex, setHistoryIndex] = useState(-1);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const [newSymbol, setNewSymbol] = useState("");
  const [now, setNow] = useState<Date | null>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const market = EXCHANGES.find((e) => e.id === exchange);
  const listed = market?.symbols ?? watchlist;
  const feed = useQuotes([...watchlist, ...listed, symbol], view === "Terminal" && command === "GP" && range === "live" ? symbol : null);
  const saving = usePreferences(feed.status === "open", { watchlist, zone, range, positions }, (stored) => {
    setWatchlist(stored.watchlist);
    setZone(stored.zone);
    setRange(stored.range);
    setPositions(stored.positions);
  });

  useEffect(() => {
    const tick = () => setNow(new Date());
    tick();
    const timer = setInterval(tick, 1000);
    const focus = (event: globalThis.KeyboardEvent) => {
      if (event.key === "/" && !(document.activeElement instanceof HTMLInputElement)) {
        event.preventDefault();
        searchRef.current?.focus();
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
  // Das Suchfeld versteht Namen, Symbole und Befehle: "apple", "AAPL", "AAPL FA".
  const words = search.trimStart().split(/\s+/);
  const last = words[words.length - 1].toUpperCase();
  const before = words.slice(0, -1);
  const hasCommand = words.some((w) => isCommand(w.toUpperCase()));
  const hits: Suggestion[] = useSearch(open && !hasCommand ? search.trim() : "").map((hit) => ({ key: hit.symbol, label: hit.name }));
  const commandHits: Suggestion[] =
    !last || before.some((w) => isCommand(w.toUpperCase()))
      ? []
      : (Object.keys(COMMANDS) as Command[]).filter((c) => c.startsWith(last)).map((c) => ({ key: c, label: COMMANDS[c] }));
  const items = open ? [...commandHits, ...hits].slice(0, 8) : [];

  function compareSymbols(words: string[]): boolean {
    const symbols = [...new Set(words.map(toSymbol))];
    if (!symbols.length || symbols.length > MAX_COMPARED || symbols.includes(null)) {
      setError(`Enter 1 to ${MAX_COMPARED} symbols, for example AAPL MSFT BTC/USD.`);
      return false;
    }
    setError("");
    setCompared(symbols as string[]);
    return true;
  }

  /** Versteht beide Reihenfolgen: "AAPL GP" und "GP AAPL". */
  function run(text: string) {
    const words = text.trim().toUpperCase().split(/\s+/).filter(Boolean);
    if (!words.length) return;
    setHistory((h) => [words.join(" "), ...h]);
    setHistoryIndex(-1);
    setOpen(false);
    setSelected(-1);
    const next = words.find(isCommand) ?? command;
    const others = words.filter((w) => !isCommand(w));
    if (next === "COMP") {
      if (others.length && !compareSymbols(others)) return;
      setError("");
      setSearch("");
      setView("Compare");
      return;
    }
    if (next === "PORT" || next === "IDEA" || next === "BT") {
      if (others.length) {
        setError(`${next} works without a symbol.`);
        return;
      }
      setError("");
      setSearch("");
      if (next !== "PORT") setIdeaMode(next === "BT" ? "backtest" : "ranking");
      setView(next === "PORT" ? "Portfolio" : "Ideas");
      return;
    }
    const target = others.length ? toSymbol(others[0]) : symbol;
    if (others.length > 1 || target === null) {
      setError("Enter one symbol and one command, for example AAPL GP or BTC/USD GP.");
      return;
    }
    setError("");
    setSearch("");
    setSymbol(target);
    if (next === "W") {
      if (others.length) addToWatchlist(target);
      setView("Watchlist");
    } else {
      setCommand(next);
      setView("Terminal");
    }
  }

  const addToWatchlist = (s: string) => setWatchlist((w) => (w.includes(s) ? w : [...w, s]));

  const pick = (key: string) => run(isCommand(key) ? [...before, key].join(" ") : key);

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    const count = items.length;
    if (count && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      event.preventDefault();
      const down = event.key === "ArrowDown";
      setSelected((s) => (down ? (s + 1) % count : s <= 0 ? count - 1 : s - 1));
    } else if (event.key === "Enter" && search.trim()) {
      event.preventDefault();
      // Ein genaues Symbol oder ein Befehl gilt wie getippt, ein Name nimmt den ersten Treffer.
      const exact = hasCommand || hits.some((h) => h.key === search.trim().toUpperCase());
      if (selected >= 0) pick(items[selected].key);
      else if (exact || !hits.length) run(search);
      else pick(hits[0].key);
    } else if (event.key === "ArrowUp" && history.length) {
      event.preventDefault();
      const next = Math.min(historyIndex + 1, history.length - 1);
      setHistoryIndex(next);
      setSearch(history[next]);
    } else if (event.key === "Escape") setOpen(false);
  }

  /** Zeigt die Liste der Börse und öffnet daraus den ersten Wert. */
  function openExchange(id: string | null) {
    const symbols = EXCHANGES.find((e) => e.id === id)?.symbols ?? watchlist;
    setExchange(id);
    setError("");
    if (symbols.length && !symbols.includes(symbol)) setSymbol(symbols[0]);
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

  const feedErrors = [...new Set(listed.map((s) => feed.errors[s]).filter(Boolean))];
  const newsSymbols = watchlist.filter((s) => !isCrypto(s));

  const quoteTable = (symbols: string[], removable: boolean) => (
    <div className="scroll">
      <table className="watch">
        <thead><tr><th>Symbol</th><th>Price</th><th>1D</th><th className="right">1Y</th>{removable && <th />}</tr></thead>
        <tbody>
          {symbols.map((s) => (
            <WatchRow
              key={s}
              symbol={s}
              active={view === "Terminal" && s === symbol}
              live={feed.quotes[s]}
              zone={zone}
              onOpen={() => run(`${s} ${command}`)}
              onRemove={removable ? () => setWatchlist((w) => w.filter((x) => x !== s)) : undefined}
            />
          ))}
        </tbody>
      </table>
      {feedErrors.map((message) => <p key={message} className="hint">No live prices: {message}</p>)}
    </div>
  );

  const watchPanel = (full: boolean) => (
    <section className={full ? "panel alone" : "panel"}>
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
      {quoteTable(watchlist, full)}
      {!watchlist.length && <p className="mute">Your watchlist is empty. Add a symbol with +.</p>}
    </section>
  );

  return (
    <ZoneContext.Provider value={zone}>
      <header className="top">
        <span className="logo">Quantum Terminal</span>
        <nav className="nav" aria-label="Main">
          {VIEWS.map((v) => (
            <button key={v} type="button" className={v === view ? "on" : ""} aria-current={v === view ? "page" : undefined} onClick={() => setView(v)}>
              <Icon name={v} />{v}
            </button>
          ))}
        </nav>
        <div className="search">
          <Icon name="search" />
          <input
            ref={searchRef}
            value={search}
            placeholder="Search symbol or company"
            aria-label="Search symbol or company"
            spellCheck={false}
            autoComplete="off"
            maxLength={60}
            onChange={(e) => { setSearch(e.target.value); setOpen(true); setSelected(-1); }}
            onKeyDown={onKeyDown}
            onBlur={() => setOpen(false)}
          />
          {items.length > 0 && <SuggestionList items={items} selected={selected} onPick={pick} />}
        </div>
        <button type="button" className="zone n" title="Switch time zone" onClick={() => setZone(ZONE_KEYS[(ZONE_KEYS.indexOf(zone) + 1) % ZONE_KEYS.length])}>
          {now ? now.toLocaleTimeString("en-GB", { timeZone: zone, hour: "2-digit", minute: "2-digit" }) : "--:--"} {ZONES[zone]}<Icon name="down" />
        </button>
        <span className={`sample ${feed.status}`} role="status">{FEED[feed.status]}</span>
      </header>

      <main className="work">
        {error && <p className="error" role="alert">{error}</p>}
        {view === "Terminal" && (
          <div className="exchanges" role="group" aria-label="Exchange">
            {[{ id: null, name: "My watchlist", nonstop: undefined }, ...EXCHANGES].map(({ id, name, nonstop }) => (
              <button key={name} type="button" className={id === exchange ? "on" : ""} aria-pressed={id === exchange} onClick={() => openExchange(id)}>
                {name}
                {id && now && <small className={nonstop || usMarketOpen(now) ? "up" : ""}>{nonstop ? "24/7" : usMarketOpen(now) ? "Open" : "Closed"}</small>}
              </button>
            ))}
          </div>
        )}

        {view === "Terminal" && (
            <div className="board">
              <section className="panel asset lead">
                <AssetHeader key={company} name={demo ? demoName(symbol) : undefined} symbol={symbol} live={feed.quotes[symbol]} zone={zone} />
                <div className="functions" role="group" aria-label="View">
                  {FUNCTIONS.map((c) => (
                    <button key={c} type="button" title={c} className={c === command ? "on" : ""} aria-pressed={c === command} onClick={() => setCommand(c)}>{COMMANDS[c]}</button>
                  ))}
                </div>
                {command === "GP" ? (
                  <ChartPanel symbol={symbol} range={range} onRange={setRange} feed={feed} />
                ) : (
                  <div className="body text">
                    {command === "DES" && (isCrypto(symbol) ? NO_FILINGS : <ProfilePanel key={company} symbol={symbol} sample={sample} />)}
                    {command === "FA" && (isCrypto(symbol) ? NO_FILINGS : <FundamentalsPanel key={company} symbol={symbol} sample={sample} />)}
                    {command === "VAL" && (isCrypto(symbol) ? NO_FILINGS : <ValuationPanel key={symbol + company} symbol={symbol} />)}
                    {command === "CN" && <News symbol={symbol} count={40} />}
                  </div>
                )}
              </section>
              <div className="rail">
                {market ? (
                  <section className="panel">
                    <div className="title"><h2>{market.name}</h2></div>
                    {quoteTable(market.symbols, false)}
                    <p className="hint">A selection, not the whole exchange. Search finds more.</p>
                  </section>
                ) : (
                  watchPanel(false)
                )}
                <section className="panel">
                  <div className="title"><h2>Company news</h2><button type="button" onClick={() => run(`${symbol} CN`)}>Show all</button></div>
                  <News symbol={symbol} count={4} />
                </section>
              </div>
              <div className="low">
                <section className="panel">
                  <div className="title"><h2>Key fundamentals</h2></div>
                  {isCrypto(symbol) ? NO_FILINGS : <KeyFigures key={company} symbol={symbol} sample={sample} />}
                </section>
                <section className="panel insight">
                  <div className="title"><h2>Key insights</h2></div>
                  <InsightPanel symbol={symbol} />
                </section>
              </div>
            </div>
        )}

        {view === "Watchlist" && watchPanel(true)}

        {view === "Compare" && (
          <ComparePanel key={compared.join()} symbols={compared} onCompare={(text) => compareSymbols(text.toUpperCase().split(/[\s,;]+/).filter(Boolean))} />
        )}

        {view === "Portfolio" && (
          <PortfolioPanel positions={positions} onChange={setPositions} toSymbol={toSymbol} saved={saving.status === "saved"} />
        )}

        {view === "Ideas" && (
          <IdeasPanel sector={sector} onSector={setSector} mode={ideaMode} onMode={setIdeaMode} onOpen={(s) => run(`${s} VAL`)} />
        )}

        {view === "Markets" && (
          <section className="panel alone">
            <div className="title"><h2>Markets</h2></div>
            <Markets />
          </section>
        )}

        {view === "News" && (
          <section className="panel alone">
            <div className="title"><h2>Watchlist news</h2></div>
            {newsSymbols.map((s) => <News key={s} symbol={s} count={4} tagged />)}
            {!newsSymbols.length && <p className="mute">Add stocks to your watchlist to see their news here.</p>}
          </section>
        )}

        {view === "Settings" && (
          <section className="panel alone">
            <div className="title"><h2>Settings</h2></div>
            <label className="setting">Time zone
              <select value={zone} onChange={(e) => setZone(e.target.value as Zone)}>{ZONE_KEYS.map((z) => <option key={z} value={z}>{ZONES[z]}</option>)}</select>
            </label>
            <label className="setting">Chart range
              <select value={range} onChange={(e) => setRange(e.target.value as Range)}>{RANGE_KEYS.map((r) => <option key={r} value={r}>{RANGES[r]}</option>)}</select>
            </label>
            <p className="hint">
              {demo ? "This page shows made-up sample data. Real data needs the backend, see apps/web/README.md." : "Data comes from your own backend."}{" "}
              {saving.status === "saved" ? "Watchlist, portfolio and settings are saved in Supabase." : "Changes are lost when you reload the page."}
            </p>
            {!demo && saving.message && <p className="error" role="alert">Not saved: {saving.message}</p>}
          </section>
        )}
      </main>
    </ZoneContext.Provider>
  );
}

function InsightPanel({ symbol }: { symbol: string }) {
  return <Insight symbol={symbol} bars={useApi<Bar[]>(barsPath(symbol, "1y"), 300_000)} />;
}
