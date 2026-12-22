/**
 * Beispieldaten im Format des Backends, für die öffentliche Seite ohne Backend.
 * Alles hier ist erfunden. Echte Kurse dürfen nicht ins Repo (siehe contracts/README.md).
 */

import type { Bar, Envelope, IndexRow, NewsItem, SearchHit } from "./types";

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
  "BTC/USD": company("Bitcoin", "Cryptocurrency", 88420, 2.1, -9),
};

const LAST_DAY = Date.UTC(2026, 11, 22);
const AS_OF = "2026-12-22T21:00:00Z";
const DAYS: Record<string, number> = { "1mo": 21, "3mo": 63, "6mo": 126, "1y": 252, "5y": 1260 };

const cache = new Map<string, Bar[]>();

/** Fester, erfundener Verlauf, der beim Beispielkurs endet. */
function history(symbol: string): Bar[] {
  const known = cache.get(symbol);
  if (known) return known;
  const { price, day, year } = COMPANIES[symbol];
  const times: number[] = [];
  for (let t = LAST_DAY; times.length < 1460; t -= 86400000) {
    if (new Date(t).getUTCDay() % 6 !== 0) times.unshift(t);
  }
  let seed = [...symbol].reduce((a, c) => (a * 31 + c.charCodeAt(0)) | 0, 11);
  const random = () => {
    seed = (Math.imul(seed ^ (seed >>> 15), 2246822519) + 0x9e3779b9) | 0;
    return (seed >>> 0) / 4294967296;
  };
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
  if (endpoint === "news") return answer(news(symbol));
  return null;
}

export const DEMO_SYMBOLS = Object.keys(COMPANIES);
