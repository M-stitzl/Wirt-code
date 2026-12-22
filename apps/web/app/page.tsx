"use client";

import { useEffect, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent, PointerEvent } from "react";
import { CompanyQuote, CompanySource, FundamentalsPanel, KeyFigures, ProfilePanel } from "./company/panels";

/* ---------- Beispieldaten: später durch die API ersetzen ---------- */

type Command = "GP" | "DES" | "FA" | "CN" | "W";
type View = "Terminal" | "Watchlist" | "Markets" | "News" | "Settings";
type Range = "1D" | "1W" | "1M" | "3M" | "1Y";
type Zone = "UTC" | "Europe/Berlin" | "America/New_York";
type Bar = { t: Date; o: number; h: number; l: number; c: number; v: number; sma50: number; sma200: number };
type Security = {
  name: string;
  sector: string;
  price: number;
  day: number; // Veränderung heute in %
  year: number; // Veränderung über 1 Jahr in %
  facts: [label: string, value: string, change: string][];
};

const fact = (revenue: string, r: string, income: string, i: string, margin: string, m: string, cash: string, c: string) =>
  [
    ["Revenue (TTM)", revenue, r],
    ["Net Income (TTM)", income, i],
    ["Operating Margin", margin, m],
    ["Free Cash Flow", cash, c],
  ] as Security["facts"];

const SECURITIES: Record<string, Security> = {
  AAPL: { name: "Apple Inc.", sector: "Consumer Electronics", price: 273.48, day: 1.24, year: 38, facts: fact("$391.0B", "+4.8%", "$93.7B", "+7.1%", "24.0%", "+0.3pp", "$112.3B", "+6.2%") },
  MSFT: { name: "Microsoft Corp.", sector: "Software", price: 512.32, day: 0.87, year: 21, facts: fact("$281.0B", "+14.9%", "$101.8B", "+15.5%", "45.6%", "+1.0pp", "$71.6B", "-3.3%") },
  NVDA: { name: "NVIDIA Corp.", sector: "Semiconductors", price: 189.06, day: -0.42, year: 34, facts: fact("$187.1B", "+65.2%", "$99.2B", "+57.0%", "58.8%", "-3.6pp", "$77.3B", "+36.8%") },
  GOOGL: { name: "Alphabet Inc.", sector: "Internet", price: 281.67, day: 0.71, year: 46, facts: fact("$385.5B", "+13.4%", "$124.3B", "+32.0%", "32.2%", "+1.1pp", "$73.6B", "+31.8%") },
  AMZN: { name: "Amazon.com Inc.", sector: "E-Commerce", price: 232.19, day: -0.19, year: 4, facts: fact("$691.3B", "+11.5%", "$76.5B", "+53.0%", "11.1%", "+1.3pp", "$14.8B", "-69.0%") },
  TSLA: { name: "Tesla Inc.", sector: "Automobiles", price: 421.8, day: 1.36, year: -12, facts: fact("$95.6B", "-1.6%", "$5.3B", "-58.4%", "5.1%", "-3.1pp", "$6.8B", "+88.0%") },
  LLY: { name: "Eli Lilly and Co.", sector: "Pharmaceuticals", price: 1012.6, day: 0.55, year: 29, facts: fact("$59.4B", "+45.4%", "$18.4B", "+120.0%", "43.0%", "+10.2pp", "$9.0B", "+640.0%") },
  RTX: { name: "RTX Corp.", sector: "Aerospace & Defense", price: 176.3, day: -0.31, year: 41, facts: fact("$86.0B", "+8.8%", "$6.6B", "+39.0%", "10.9%", "+2.4pp", "$6.1B", "+15.0%") },
  "BTC-USD": { name: "Bitcoin", sector: "Cryptocurrency", price: 88420, day: 2.1, year: -9, facts: [] },
};

const MARKETS: [name: string, value: number, change: number][] = [
  ["S&P 500", 6834.5, 0.82],
  ["Nasdaq Composite", 23410.2, 1.14],
  ["Dow Jones", 48120.3, -0.18],
  ["VIX", 16.42, -3.2],
  ["EUR/USD", 1.17, 0.12],
  ["Gold", 4310.5, 0.44],
];

const NEWS: [time: string, title: (name: string) => string][] = [
  ["20:45", (name) => `Sample: ${name} reports quarterly results`],
  ["17:32", (name) => `Sample: ${name} announces a new product`],
  ["14:20", (name) => `Sample: Analysts update their view on ${name}`],
  ["11:05", (name) => `Sample: ${name} files its annual report`],
];

const COMMANDS: Record<Command, string> = { GP: "Price chart", DES: "Company profile", FA: "Fundamentals", CN: "Company news", W: "Watchlist" };
const RANGES: Record<Range, number> = { "1D": 78, "1W": 35, "1M": 21, "3M": 63, "1Y": 252 };
const RANGE_KEYS = Object.keys(RANGES) as Range[];
const ZONES: Record<Zone, string> = { UTC: "UTC", "Europe/Berlin": "Berlin", "America/New_York": "New York" };
const ZONE_KEYS = Object.keys(ZONES) as Zone[];

const LAST_DAY = Date.UTC(2026, 11, 22);
const DAY = 86400000;
const WARMUP = 200;

/** Letzte Handelstage (Mo–Fr), ältester zuerst. */
function tradingDays(count: number): number[] {
  const days: number[] = [];
  for (let t = LAST_DAY; days.length < count; t -= DAY) {
    const weekday = new Date(t).getUTCDay();
    if (weekday !== 0 && weekday !== 6) days.unshift(t);
  }
  return days;
}

/** Handelszeiten 14:30–21:00 UTC in festen Abständen. */
function sessionTimes(count: number, minutes: number): number[] {
  const perDay = Math.floor(390 / minutes);
  return tradingDays(Math.ceil(count / perDay))
    .flatMap((day) => Array.from({ length: perDay }, (_, i) => day + (14.5 * 60 + (i + 1) * minutes) * 60000))
    .slice(-count);
}

/** Fester, erfundener Verlauf: startet `shown` Kerzen vor Schluss bei `from` und endet bei `to`. */
function demoBars(key: string, times: number[], shown: number, from: number, to: number, vol: number): Bar[] {
  let seed = [...key].reduce((a, c) => (a * 31 + c.charCodeAt(0)) | 0, 11);
  const random = () => {
    seed = (Math.imul(seed ^ (seed >>> 15), 2246822519) + 0x9e3779b9) | 0;
    return (seed >>> 0) / 4294967296;
  };
  const start = times.length - shown - 1;
  const walk: number[] = [];
  times.reduce((level) => {
    const next = level + (random() - 0.5) * vol * 2;
    walk.push(next);
    return next;
  }, 0);
  const slope = (Math.log(to / from) - (walk[times.length - 1] - walk[start])) / shown;
  const closes = walk.map((w, i) => from * Math.exp(w - walk[start] + slope * (i - start)));
  const bars: Bar[] = [];
  let sum50 = 0;
  let sum200 = 0;
  closes.forEach((c, i) => {
    const o = (i ? closes[i - 1] : c) * (1 + (random() - 0.5) * vol * 0.4);
    sum50 += c - (i >= 50 ? closes[i - 50] : 0);
    sum200 += c - (i >= 200 ? closes[i - 200] : 0);
    bars.push({
      t: new Date(times[i]),
      o,
      c,
      h: Math.max(o, c) * (1 + random() * vol * 0.5),
      l: Math.min(o, c) * (1 - random() * vol * 0.5),
      v: 25 + random() * 45 + (random() > 0.95 ? 40 : 0),
      sma50: sum50 / Math.min(i + 1, 50),
      sma200: sum200 / Math.min(i + 1, 200),
    });
  });
  return bars;
}

const DAILY: Record<string, Bar[]> = Object.fromEntries(
  Object.entries(SECURITIES).map(([symbol, s]) => {
    const previous = s.price / (1 + s.day / 100);
    const times = tradingDays(252 + WARMUP + 1);
    const bars = demoBars(symbol, times.slice(0, -1), 251, s.price / (1 + s.year / 100), previous, 0.013);
    const sma = (n: number) => (bars.slice(-(n - 1)).reduce((sum, b) => sum + b.c, 0) + s.price) / n;
    const spread = s.price * 0.003;
    bars.push({
      t: new Date(times[times.length - 1]), o: previous, c: s.price, v: 48,
      h: Math.max(previous, s.price) + spread, l: Math.min(previous, s.price) - spread,
      sma50: sma(50), sma200: sma(200),
    });
    return [symbol, bars];
  }),
);

function barsFor(symbol: string, range: Range): Bar[] {
  const daily = DAILY[symbol];
  const count = RANGES[range];
  if (range !== "1D" && range !== "1W") return daily.slice(-count);
  const from = daily[daily.length - (range === "1D" ? 2 : 6)].c;
  const times = sessionTimes(count + WARMUP, range === "1D" ? 5 : 55);
  return demoBars(symbol + range, times, count, from, SECURITIES[symbol].price, range === "1D" ? 0.0012 : 0.004).slice(-count);
}

/* ---------- Formatierung und Icons ---------- */

const num = (x: number, digits = 2) =>
  x.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
const tone = (x: number) => (x >= 0 ? "up" : "down");
const change = (x: number) => `${x >= 0 ? "▲ +" : "▼ -"}${num(Math.abs(x))}%`;

const ICONS = {
  Terminal: "M3 5l7 7-7 7M12 19h9",
  Watchlist: "M12 3l2.8 5.8 6.2.9-4.500 4.400 1.100 6.300L12 17.400 6.400 20.400l1.100-6.300L3 9.700l6.200-.9z",
  Markets: "M3 20h18M4.500 20v-8h3v8M10.500 20V5h3v15M16.500 20V9h3v11",
  News: "M3 4h18v16H3zM7 8.500h2M7 12h2M7 15.500h2M12 8.500h5M12 12h5M12 15.500h5",
  Settings: "M12 8.500a3.500 3.500 0 100 7 3.500 3.500 0 000-7zM12 2.500v3M12 18.500v3M2.500 12h3M18.500 12h3M5.300 5.300l2.100 2.100M16.600 16.600l2.100 2.100M18.700 5.300l-2.100 2.100M7.400 16.600l-2.100 2.100",
  search: "M10.500 3.500a7 7 0 100 14 7 7 0 000-14zM16 16l5 5",
  prompt: "M9 5l7 7-7 7",
  arrow: "M4 12h16M14 6l6 6-6 6",
  down: "M6 9l6 6 6-6",
  plus: "M12 5v14M5 12h14",
  bulb: "M9 18h6M10 21h4M8.500 14.500a6 6 0 117 0c-.6.500-1 1.200-1 2h-5c0-.8-.4-1.500-1-2z",
  check: "M12 3a9 9 0 100 18 9 9 0 000-18zM8 12l3 3 5-6",
};

const Icon = ({ name }: { name: keyof typeof ICONS }) => (
  <svg className="icon" viewBox="0 0 24 24" aria-hidden="true"><path d={ICONS[name]} /></svg>
);

function Sparkline({ symbol }: { symbol: string }) {
  const closes = DAILY[symbol].slice(-252).filter((_, i) => i % 7 === 0).map((b) => b.c);
  const min = Math.min(...closes);
  const max = Math.max(...closes);
  const points = closes.map((c, i) => `${((i * 74) / (closes.length - 1)).toFixed(1)},${(31 - ((c - min) / (max - min)) * 28).toFixed(1)}`).join(" ");
  const color = `var(--${tone(SECURITIES[symbol].year)})`;
  return (
    <svg width="74" height="34" viewBox="0 0 74 34" role="img" aria-label={`1 year: ${change(SECURITIES[symbol].year)}`}>
      <polygon points={`0,34 ${points} 74,34`} fill={color} opacity="0.13" />
      <polyline points={points} fill="none" stroke={color} strokeWidth="1.7" />
    </svg>
  );
}

/* ---------- Chart ---------- */

function PriceChart({ symbol, range }: { symbol: string; range: Range }) {
  const ref = useRef<SVGSVGElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [hover, setHover] = useState<number | null>(null);

  useEffect(() => {
    const svg = ref.current;
    if (!svg) return;
    const observer = new ResizeObserver(() => setSize({ w: svg.clientWidth, h: svg.clientHeight }));
    observer.observe(svg);
    return () => observer.disconnect();
  }, []);

  const data = barsFor(symbol, range);
  const n = data.length;
  const right = 72;
  const step = Math.max(0.01, (size.w - right) / n);
  const bar = hover !== null && hover < n ? data[hover] : null;
  const intraday = range === "1D" || range === "1W";
  const stamp = (t: Date) =>
    t.toLocaleString("en-US", {
      timeZone: "UTC", month: "short", day: "numeric",
      ...(intraday ? { hour: "2-digit", minute: "2-digit", hour12: false } : { year: "numeric" }),
    });
  const tickLabel = (t: Date) =>
    range === "1D"
      ? t.toLocaleTimeString("en-US", { timeZone: "UTC", hour: "2-digit", minute: "2-digit", hour12: false })
      : t.toLocaleDateString("en-US", { timeZone: "UTC", month: "short", ...(range === "1Y" ? { year: "numeric" } : { day: "numeric" }) });

  function drawing() {
    if (size.w <= right) return null;
    const width = size.w - right;
    const bottom = size.h - 30;
    const plot = bottom - 48;
    let low = Math.min(...data.map((b) => Math.min(b.l, b.sma50, b.sma200)));
    let high = Math.max(...data.map((b) => Math.max(b.h, b.sma50, b.sma200)));
    const pad = (high - low) * 0.06;
    low -= pad;
    high += pad;
    const x = (i: number) => (i + 0.5) * step;
    const y = (v: number) => 6 + ((high - v) / (high - low)) * (plot - 6);
    const line = (key: "c" | "sma50" | "sma200") => data.map((b, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(b[key]).toFixed(1)}`).join("");

    const raw = (high - low) / 5;
    const power = 10 ** Math.floor(Math.log10(raw));
    const tick = ([1, 2, 2.5, 5, 10].find((m) => m * power >= raw) ?? 10) * power;
    const ticks = Array.from({ length: 12 }, (_, i) => (Math.ceil(low / tick) + i) * tick).filter((v) => v < high);
    const digits = tick < 1 ? 2 : tick % 1 ? 1 : 0;
    const labels = size.w < 600 ? 3 : 6;
    const columns = Array.from({ length: labels }, (_, j) => Math.floor(((j + 0.5) * n) / labels));
    const maxVolume = Math.max(...data.map((b) => b.v));
    const compact = step < 2.4; // zu eng für Kerzen: Linie zeichnen
    const last = data[n - 1].c;
    const body = Math.min(step * 0.68, 14);

    return (
      <>
        {ticks.map((v) => (
          <g key={v}>
            <path d={`M0 ${y(v)}H${width}`} stroke="#222c40" />
            {Math.abs(y(v) - y(last)) > 20 && <text x={width + 13} y={y(v) + 5}>{num(v, digits)}</text>}
          </g>
        ))}
        {columns.map((i) => (
          <g key={i}>
            <path d={`M${x(i)} 0V${bottom}`} stroke="#222c40" />
            <text x={x(i)} y={size.h - 6} textAnchor="middle">{tickLabel(data[i].t)}</text>
          </g>
        ))}
        {data.map((b, i) => {
          const color = b.c >= b.o ? "var(--up)" : "var(--down)";
          const height = (b.v / maxVolume) * 40;
          return (
            <g key={i}>
              <rect x={x(i) - body / 2} y={bottom - height} width={body} height={height} fill={color} opacity="0.5" />
              {!compact && (
                <>
                  <path d={`M${x(i)} ${y(b.h)}V${y(b.l)}`} stroke={color} />
                  <rect x={x(i) - body / 2} y={y(Math.max(b.o, b.c))} width={body} height={Math.max(1, Math.abs(y(b.o) - y(b.c)))} fill={color} />
                </>
              )}
            </g>
          );
        })}
        {compact && <path d={line("c")} fill="none" stroke="var(--up)" strokeWidth="1.8" />}
        <path d={line("sma50")} fill="none" stroke="var(--sma50)" strokeWidth="1.6" />
        <path d={line("sma200")} fill="none" stroke="var(--sma200)" strokeWidth="1.6" />
        <path d={`M${width + 1} ${y(last)}l8 -12h${right - 10}v24h-${right - 10}z`} fill="#35cf6c" />
        <text x={width + 13} y={y(last) + 5} style={{ fill: "#04140a", fontWeight: 600 }}>{num(last, last > 9999 ? 0 : 2)}</text>
        {bar && hover !== null && (
          <path d={`M${x(hover)} 0V${bottom}M0 ${y(bar.c)}H${width}`} stroke="#9aa6bd" strokeDasharray="3 4" />
        )}
      </>
    );
  }

  function onMove(event: PointerEvent<SVGSVGElement>) {
    const i = Math.floor((event.clientX - event.currentTarget.getBoundingClientRect().left) / step);
    setHover(i >= 0 && i < n ? i : null);
  }

  return (
    <>
      <div className="legend n">
        <span><i style={{ background: "var(--sma50)" }} />SMA 50{bar && ` ${num(bar.sma50)}`}</span>
        <span><i style={{ background: "var(--sma200)" }} />SMA 200{bar && ` ${num(bar.sma200)}`}</span>
        {bar && <span className="mute">{stamp(bar.t)} · O {num(bar.o)} H {num(bar.h)} L {num(bar.l)} C {num(bar.c)}</span>}
      </div>
      <svg ref={ref} className="chart" role="img" aria-label={`${symbol} candlestick chart, ${range}`} onPointerMove={onMove} onPointerLeave={() => setHover(null)}>
        {drawing()}
      </svg>
    </>
  );
}

/* ---------- Panels ---------- */

function Facts({ symbol }: { symbol: string }) {
  const { facts } = SECURITIES[symbol];
  if (!facts.length) return <p className="mute">No company filings exist for cryptocurrencies.</p>;
  return (
    <table>
      <tbody>
        {facts.map(([label, value, delta]) => (
          <tr key={label}>
            <td>{label}</td>
            <td className="n">{value}</td>
            <td className={`n right ${delta.startsWith("-") ? "down" : "up"}`}>{delta.startsWith("-") ? "▼" : "▲"} {delta}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const NewsList = ({ symbol, count }: { symbol: string; count: number }) =>
  NEWS.slice(0, count).map(([time, title]) => (
    <div className="news" key={time}><span className="n">{time}</span>{title(SECURITIES[symbol].name)}</div>
  ));

function Profile({ symbol }: { symbol: string }) {
  const { sector, year } = SECURITIES[symbol];
  const bars = DAILY[symbol].slice(-252);
  const items: [string, string][] = [
    ["Sector", sector],
    ["52-week high", `$${num(Math.max(...bars.map((b) => b.h)))}`],
    ["52-week low", `$${num(Math.min(...bars.map((b) => b.l)))}`],
    ["1-year return", change(year)],
  ];
  return <div className="facts">{items.map(([label, value]) => <div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>;
}

/** Einschätzung kommt aus einer festen Regel, nicht aus einem Sprachmodell. */
function Insight({ symbol }: { symbol: string }) {
  const { c, sma50, sma200 } = DAILY[symbol][DAILY[symbol].length - 1];
  const above = Number(c > sma50) + Number(c > sma200);
  const trend = ["Bearish", "Neutral", "Bullish"][above];
  const place = (average: number) => `${num(Math.abs(c / average - 1) * 100, 1)}% ${c > average ? "above" : "below"}`;
  return (
    <>
      <p>{SECURITIES[symbol].name} trades <strong>{place(sma50)}</strong> its 50-day average and <strong>{place(sma200)}</strong> its 200-day average.</p>
      <span className={`verdict ${["down", "mute", "up"][above]}`}><Icon name="check" />Trend: {trend}</span>
      <p className="hint">Sample prices. Rule: price against both averages. Not a forecast, not investment advice.</p>
    </>
  );
}

function SuggestionList({ items, selected, onPick }: { items: [string, string][]; selected: number; onPick: (key: string) => void }) {
  return (
    <div className="list">
      {items.map(([key, label], i) => (
        <button key={key} type="button" className={i === selected ? "on" : ""} onMouseDown={(e) => e.preventDefault()} onClick={() => onPick(key)}>
          <b>{key}</b><span className="mute">{label}</span>
        </button>
      ))}
    </div>
  );
}

const matchSymbols = (text: string): [string, string][] =>
  Object.entries(SECURITIES)
    .filter(([s, { name }]) => s.startsWith(text) || name.toUpperCase().startsWith(text))
    .map(([s, { name }]) => [s, name]);

/* ---------- Seite ---------- */

export default function Home() {
  const [view, setView] = useState<View>("Terminal");
  const [symbol, setSymbol] = useState("AAPL");
  const [command, setCommand] = useState<Exclude<Command, "W">>("GP");
  const [range, setRange] = useState<Range>("1Y");
  const [zone, setZone] = useState<Zone>("UTC");
  const [watchlist, setWatchlist] = useState(["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN"]);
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

  useEffect(() => {
    const tick = () => setNow(new Date());
    tick();
    const timer = setInterval(tick, 1000);
    const focus = (event: globalThis.KeyboardEvent) => {
      const typing = document.activeElement instanceof HTMLInputElement;
      if (event.key === "/" && !typing) {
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

  /** NYSE-Kernhandel Mo–Fr 9:30–16:00 New York, ohne Feiertage. */
  function marketOpen(date: Date) {
    const local = new Date(date.toLocaleString("en-US", { timeZone: "America/New_York" }));
    const minutes = local.getHours() * 60 + local.getMinutes();
    return local.getDay() % 6 !== 0 && minutes >= 570 && minutes < 960;
  }
  const isOpen = now !== null && marketOpen(now);

  const parts = input.toUpperCase().trimStart().split(/\s+/);
  const current = parts[parts.length - 1];
  const before = parts.slice(0, -1);
  const commandItems: [string, string][] = !current && !before.length ? [] : [
    ...(before.some((p) => p in SECURITIES) ? [] : matchSymbols(current)),
    ...(before.some((p) => p in COMMANDS) ? [] : (Object.entries(COMMANDS) as [string, string][]).filter(([c]) => c.startsWith(current))),
  ].slice(0, 6);
  const searchItems = search.trim() ? matchSymbols(search.trim().toUpperCase()).slice(0, 6) : [];
  const items = open === "command" ? commandItems : open === "search" ? searchItems : [];

  /** Versteht beide Reihenfolgen: "AAPL GP" und "GP AAPL". */
  function run(text: string) {
    const words = text.trim().toUpperCase().split(/\s+/).filter(Boolean);
    if (!words.length) return;
    const nextCommand = words.find((w): w is Command => w in COMMANDS);
    let target = words.find((w) => !(w in COMMANDS)) ?? symbol;
    if (target === "BTC" || target === "BTC/USD") target = "BTC-USD";
    setHistory((h) => [words.join(" "), ...h]);
    setHistoryIndex(-1);
    setOpen(null);
    setSelected(-1);
    if (!(target in SECURITIES)) {
      setError(`Unknown symbol “${target}”. Sample data covers ${Object.keys(SECURITIES).join(", ")}.`);
      return;
    }
    setError("");
    const next = nextCommand ?? command;
    setSymbol(target);
    setInput(`${target} ${next}`);
    if (next === "W") {
      if (words.includes(target) || words.length > 1) setWatchlist((w) => (w.includes(target) ? w : [...w, target]));
      setView("Watchlist");
    } else {
      setCommand(next);
      setView("Terminal");
    }
  }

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
      pick(items[Math.max(selected, 0)][0]);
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
    const s = newSymbol.trim().toUpperCase();
    if (!s) return;
    if (!(s in SECURITIES)) {
      setError(`Unknown symbol “${s}”. Sample data covers ${Object.keys(SECURITIES).join(", ")}.`);
      return;
    }
    setError("");
    setWatchlist((w) => (w.includes(s) ? w : [...w, s]));
    setNewSymbol("");
    setAdding(false);
  }

  const security = SECURITIES[symbol];
  const dollars = security.price - security.price / (1 + security.day / 100);
  const sources: Record<Exclude<Command, "W">, string> = { GP: "yfinance", DES: "Finnhub, SEC", FA: "SEC EDGAR", CN: "Finnhub" };

  const isCrypto = symbol === "BTC-USD";
  const hasCompanyData = !isCrypto && (command === "FA" || command === "DES");
  const sampleQuote = (
    <>
      <strong>${num(security.price)}</strong>
      <span className={tone(security.day)}>{change(security.day)} ({dollars >= 0 ? "+" : "-"}${num(Math.abs(dollars))})</span>
    </>
  );
  const sampleSource = <>Source: <b>{sources[command]}</b> (planned)<br /> Sample, Dec 22, 21:00 UTC</>;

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
              <tr key={s} onClick={() => run(`${s} ${command}`)}>
                <td><button type="button">{s}</button></td>
                <td className="n">${num(SECURITIES[s].price, SECURITIES[s].price > 9999 ? 0 : 2)}</td>
                <td className={`n ${tone(SECURITIES[s].day)}`}>{change(SECURITIES[s].day)}</td>
                <td className="right"><Sparkline symbol={s} /></td>
                {full && (
                  <td className="right">
                    <button type="button" className="remove" aria-label={`Remove ${s}`} onClick={(e) => { e.stopPropagation(); setWatchlist((w) => w.filter((x) => x !== s)); }}>✕</button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!watchlist.length && <p className="mute">Your watchlist is empty. Add a symbol with +.</p>}
      {watchlist.length > 0 && <p className="hint">Sample prices.</p>}
    </section>
  );

  return (
    <>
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
            onChange={(e) => { setSearch(e.target.value); setOpen("search"); setSelected(-1); }}
            onKeyDown={onKeyDown}
            onBlur={() => setOpen(null)}
          />
          {open === "search" && items.length > 0 && <SuggestionList items={items} selected={selected} onPick={pick} />}
        </div>
        <span className="sample">Sample data</span>
      </header>

      <div className="shell">
        <nav className="side" aria-label="Main">
          {(["Terminal", "Watchlist", "Markets", "News", "Settings"] as View[]).map((v) => (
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
                  <header>
                    <span className="mono" aria-hidden="true">{security.name[0]}</span>
                    <div>
                      <h1>{security.name.toUpperCase()} ({symbol})</h1>
                      <div className="quote n">
                        {hasCompanyData ? <CompanyQuote symbol={symbol} sample={sampleQuote} /> : sampleQuote}
                      </div>
                    </div>
                    <div className="source">{hasCompanyData ? <CompanySource symbol={symbol} sample={sampleSource} /> : sampleSource}</div>
                  </header>
                  {command === "GP" ? (
                    <div className="body">
                      <div className="ranges">
                        {RANGE_KEYS.map((r) => <button key={r} type="button" className={r === range ? "on" : ""} aria-pressed={r === range} onClick={() => setRange(r)}>{r}</button>)}
                      </div>
                      <PriceChart symbol={symbol} range={range} />
                    </div>
                  ) : (
                    <div className="body text">
                      {command === "DES" && (isCrypto ? <Profile symbol={symbol} /> : <ProfilePanel symbol={symbol} sample={<Profile symbol={symbol} />} />)}
                      {command === "FA" && (isCrypto ? <Facts symbol={symbol} /> : <FundamentalsPanel symbol={symbol} sample={<Facts symbol={symbol} />} />)}
                      {command === "CN" && <NewsList symbol={symbol} count={4} />}
                    </div>
                  )}
                </section>
                {watchPanel(false)}
              </div>
              <div className="low">
                <section className="panel">
                  <div className="title"><Icon name="Markets" /><h2>Key fundamentals</h2></div>
                  {isCrypto ? <Facts symbol={symbol} /> : <KeyFigures symbol={symbol} sample={<Facts symbol={symbol} />} />}
                </section>
                <section className="panel">
                  <div className="title"><Icon name="News" /><h2>Company news</h2><button type="button" onClick={() => run(`${symbol} CN`)}>Show all →</button></div>
                  <NewsList symbol={symbol} count={3} />
                </section>
                <section className="panel insight">
                  <div className="title"><span style={{ color: "#f5c84b", display: "flex" }}><Icon name="bulb" /></span><h2>Key insights</h2></div>
                  <Insight symbol={symbol} />
                </section>
              </div>
            </>
          )}

          {view === "Watchlist" && watchPanel(true)}

          {view === "Markets" && (
            <section className="panel">
              <div className="title"><h2>Markets</h2></div>
              <table>
                <thead><tr><th>Name</th><th className="right">Last</th><th className="right">1D</th></tr></thead>
                <tbody>
                  {MARKETS.map(([name, value, delta]) => (
                    <tr key={name}><td>{name}</td><td className="n right">{num(value)}</td><td className={`n right ${tone(delta)}`}>{change(delta)}</td></tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}

          {view === "News" && (
            <section className="panel">
              <div className="title"><h2>Watchlist news</h2></div>
              {NEWS.flatMap(([time, title]) => watchlist.map((s) => (
                <div className="news" key={time + s}><span className="n">{time}</span>{title(SECURITIES[s].name)}</div>
              )))}
              {!watchlist.length && <p className="mute">Add symbols to your watchlist to see their news here.</p>}
            </section>
          )}

          {view === "Settings" && (
            <section className="panel">
              <div className="title"><h2>Settings</h2></div>
              <label className="setting">Time zone
                <select value={zone} onChange={(e) => setZone(e.target.value as Zone)}>{ZONE_KEYS.map((z) => <option key={z} value={z}>{ZONES[z]}</option>)}</select>
              </label>
              <label className="setting">Chart range
                <select value={range} onChange={(e) => setRange(e.target.value as Range)}>{RANGE_KEYS.map((r) => <option key={r}>{r}</option>)}</select>
              </label>
              <p className="hint">Settings reset when you reload the page.</p>
            </section>
          )}
        </main>
      </div>
    </>
  );
}
