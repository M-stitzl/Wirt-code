/**
 * Beispieldaten im Format des Backends, für die öffentliche Seite ohne Backend.
 * Alles hier ist erfunden. Echte Kurse dürfen nicht ins Repo (siehe contracts/README.md).
 */

import type { Bar, Envelope, IndexRow, NewsItem, Quote, SearchHit } from "./types";

type Company = { name: string; industry: string; price: number; day: number; year: number; revenue: number; margin: number };

const company = (name: string, industry: string, price: number, day: number, year: number, revenue = 0, margin = 0): Company => ({
  name, industry, price, day, year, revenue, margin,
});

// Kurs, Veränderung heute in %, Veränderung über 1 Jahr in %, Umsatz in Mrd. $, Nettomarge
const COMPANIES: Record<string, Company> = {
  AAPL: company("Apple Inc.", "Consumer Electronics", 273.48, 1.24, 38, 390, 0.24),
  MSFT: company("Microsoft Corp.", "Software", 512.32, 0.87, 21, 280, 0.36),
  NVDA: company("NVIDIA Corp.", "Semiconductors", 189.06, -0.42, 34, 190, 0.53),
  GOOGL: company("Alphabet Inc.", "Internet", 281.67, 0.71, 46, 385, 0.32),
  AMZN: company("Amazon.com Inc.", "E-Commerce", 232.19, -0.19, 4, 690, 0.11),
  TSLA: company("Tesla Inc.", "Automobiles", 421.8, 1.36, -12, 95, 0.06),
  LLY: company("Eli Lilly and Co.", "Pharmaceuticals", 1012.6, 0.55, 29, 60, 0.31),
  RTX: company("RTX Corp.", "Aerospace & Defense", 176.3, -0.31, 41, 85, 0.08),
  META: company("Meta Platforms Inc.", "Internet", 655.2, 0.34, 11, 190, 0.35),
  AVGO: company("Broadcom Inc.", "Semiconductors", 348.9, -0.88, 52, 64, 0.36),
  JPM: company("JPMorgan Chase & Co.", "Banks", 318.4, 0.42, 30, 180, 0.32),
  V: company("Visa Inc.", "Payments", 346.1, 0.12, 9, 40, 0.5),
  XOM: company("Exxon Mobil Corp.", "Oil & Gas", 118.7, -0.65, 6, 330, 0.09),
  JNJ: company("Johnson & Johnson", "Pharmaceuticals", 205.3, 0.28, 24, 92, 0.27),
  KO: company("Coca-Cola Co.", "Beverages", 70.9, 0.09, 8, 47, 0.27),
  LMT: company("Lockheed Martin Corp.", "Aerospace & Defense", 482.6, 0.61, -3, 74, 0.07),
  "BTC/USD": company("Bitcoin", "Cryptocurrency", 88420, 2.1, -9),
  "ETH/USD": company("Ether", "Cryptocurrency", 2980, 1.4, -14),
  "SOL/USD": company("Solana", "Cryptocurrency", 126.4, -1.8, -31),
  "XRP/USD": company("XRP", "Cryptocurrency", 1.92, 0.7, -16),
};

const LAST_DAY = Date.UTC(2026, 11, 22);
const AS_OF = "2026-12-22T21:00:00Z";
const DAYS: Record<string, number> = { "1mo": 21, "3mo": 63, "6mo": 126, "1y": 252, "5y": 1260 };

const cache = new Map<string, Bar[]>();

/** Zufallszahlen, die für denselben Text immer gleich sind. */
function randomFor(text: string) {
  let seed = [...text].reduce((a, c) => (a * 31 + c.charCodeAt(0)) | 0, 11);
  return () => {
    seed = (Math.imul(seed ^ (seed >>> 15), 2246822519) + 0x9e3779b9) | 0;
    return (seed >>> 0) / 4294967296;
  };
}

/** Fester, erfundener Verlauf, der beim Beispielkurs endet. */
function history(symbol: string): Bar[] {
  const known = cache.get(symbol);
  if (known) return known;
  const { price, day, year } = COMPANIES[symbol];
  const times: number[] = [];
  for (let t = LAST_DAY; times.length < 1460; t -= 86400000) {
    if (new Date(t).getUTCDay() % 6 !== 0) times.unshift(t);
  }
  const random = randomFor(symbol);
  const vol = 0.013;
  const end = times.length - 2;
  const start = end - 251;
  let level = 0;
  const walk = times.map(() => (level += (random() - 0.5) * vol * 2));
  const from = price / (1 + year / 100);
  const previous = price / (1 + day / 100);
  const slope = (Math.log(previous / from) - (walk[end] - walk[start])) / 251;
  const closes = walk.map((w, i) => (i > end ? price : from * Math.exp(w - walk[start] + slope * (i - start))));
  const average = (i: number, n: number) => (i < n - 1 ? null : closes.slice(i - n + 1, i + 1).reduce((a, b) => a + b, 0) / n);
  const bars = closes.map((close, i) => {
    const open = i ? closes[i - 1] * (1 + (random() - 0.5) * vol * 0.4) : close;
    return {
      time: new Date(times[i]).toISOString().slice(0, 10),
      open,
      close,
      high: Math.max(open, close) * (1 + random() * vol * 0.5),
      low: Math.min(open, close) * (1 - random() * vol * 0.5),
      volume: 25e6 + random() * 45e6,
      sma50: average(i, 50),
      sma200: average(i, 200),
    };
  });
  cache.set(symbol, bars);
  return bars;
}

const MINUTE = 60_000;
// Kerzenlänge in Minuten und Anzahl Tage wie bei /api/intraday
const INTRADAY: Record<string, [minutes: number, days: number]> = { "1h": [1, 1], "1d": [5, 1], "5d": [15, 5], "1mo": [60, 21] };

/** Erfundene Kerzen innerhalb des Tages, passend zu Anfang und Ende der Tageskerze. */
function intraday(symbol: string, range: string): Bar[] {
  const [minutes, days] = INTRADAY[range];
  const random = randomFor(symbol + range);
  const nonstop = symbol.includes("/");
  const bars = history(symbol).slice(-days).flatMap((day) => {
    const count = Math.ceil((nonstop ? 21 * 60 : 390) / minutes);
    const start = Date.parse(day.time) + (nonstop ? 0 : 14.5 * 60 * MINUTE);
    let level = 0;
    const walk = Array.from({ length: count + 1 }, (_, i) => (i ? (level += random() - 0.5) : 0));
    const size = (day.close * 0.012) / Math.sqrt(count);
    const at = (i: number) => day.open + ((day.close - day.open) * i) / count + (walk[i] - (walk[count] * i) / count) * size;
    return Array.from({ length: count }, (_, i): Bar => {
      const [open, close] = [at(i), at(i + 1)];
      return {
        time: new Date(start + i * minutes * MINUTE).toISOString(),
        open,
        close,
        high: Math.max(open, close) + random() * size * 0.4,
        low: Math.min(open, close) - random() * size * 0.4,
        volume: (nonstop ? 5e3 : 2e5) * minutes * (0.5 + random()),
      };
    });
  });
  if (range !== "1h") return bars;
  // Die Live-Ansicht endet jetzt, damit die simulierten Kurse direkt anschließen.
  const now = Math.floor(Date.now() / MINUTE) * MINUTE;
  return bars.slice(-60).map((bar, i) => ({ ...bar, time: new Date(now - (60 - i) * MINUTE).toISOString() }));
}

const drift = new Map<string, number>();

/** Nächster erfundener Live-Kurs, der um den Beispielkurs pendelt. */
export function demoQuote(symbol: string): Quote | null {
  if (!Object.hasOwn(COMPANIES, symbol)) return null;
  const { price, day } = COMPANIES[symbol];
  const next = (drift.get(symbol) ?? 0) * 0.97 + (Math.random() - 0.5) * 0.0006;
  drift.set(symbol, next);
  const current = price * (1 + next);
  const previous = price / (1 + day / 100);
  return {
    price: current,
    change: current - previous,
    changePercent: (current / previous - 1) * 100,
    source: "sample",
    asOf: new Date().toISOString(),
    delayed: false,
  };
}

export const demoName = (symbol: string): string | undefined =>
  Object.hasOwn(COMPANIES, symbol) ? COMPANIES[symbol].name : undefined;

export function demoFacts(symbol: string): [string, string][] | null {
  if (!Object.hasOwn(COMPANIES, symbol)) return null;
  const { name, industry, revenue, margin } = COMPANIES[symbol];
  return [
    ["Company", name],
    ["Industry", industry],
    ["Revenue", `$${revenue.toFixed(1)}B`],
    ["Net income", `$${(revenue * margin).toFixed(1)}B`],
  ];
}

const news = (symbol: string): NewsItem[] =>
  ["reports quarterly results", "announces a new product", "is back in focus after analyst updates", "files its annual report"].map(
    (text, i) => ({
      id: i,
      headline: `Sample: ${COMPANIES[symbol].name} ${text}`,
      publisher: null,
      url: null,
      publishedAt: new Date(Date.UTC(2026, 11, 22, 20 - i * 3, 45)).toISOString(),
    }),
  );

const INDICES: IndexRow[] = (
  [["SPX", "S&P 500", 6834.5, 0.82], ["NDX", "Nasdaq", 23410.2, 1.14], ["DJI", "Dow Jones", 48120.3, -0.18], ["VIX", "VIX", 16.42, -3.2], ["EURUSD", "EUR/USD", 1.17, 0.12]] as const
).map(([id, name, price, percent]) => ({
  id, name, price, change: price - price / (1 + percent / 100), changePercent: percent, asOf: AS_OF,
}));

const search = (query: string): SearchHit[] =>
  Object.entries(COMPANIES)
    .filter(([symbol, { name }]) => symbol.startsWith(query.toUpperCase()) || name.toLowerCase().startsWith(query.toLowerCase()))
    .map(([symbol, { name }]) => ({ symbol, name, type: null }));

/** Beantwortet dieselben Pfade wie das Backend. Gibt null zurück, wenn es keine Beispieldaten gibt. */
export function demoGet(path: string): Envelope<unknown> | null {
  const url = new URL(path, "http://demo");
  const [, , endpoint, ...rest] = decodeURIComponent(url.pathname).split("/");
  const symbol = rest.join("/");
  const answer = (data: unknown) => ({ data, source: "sample", asOf: AS_OF, delayed: false });
  if (endpoint === "indices") return answer(INDICES);
  if (endpoint === "search") return answer(search(url.searchParams.get("q") ?? ""));
  if (!Object.hasOwn(COMPANIES, symbol)) return null;
  if (endpoint === "bars") return answer(history(symbol).slice(-DAYS[url.searchParams.get("range") ?? "1y"]));
  if (endpoint === "intraday") {
    const range = url.searchParams.get("range") ?? "1d";
    return { ...answer(intraday(symbol, range)), ...(range === "1h" ? { asOf: new Date().toISOString() } : {}) };
  }
  if (endpoint === "news") return answer(news(symbol));
  return null;
}

export const DEMO_SYMBOLS = Object.keys(COMPANIES);
