/** Formate aus contracts/. Jedes Feld kann null sein. */

export type Envelope<T> = { data: T; source: string; asOf: string; delayed: boolean };

export type Bar = {
  /** Tag (2026-12-22) oder Beginn der Kerze in UTC (2026-12-22T14:30:00Z). */
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number | null;
  /** Fehlt bei Kursen innerhalb des Tages. */
  sma50?: number | null;
  sma200?: number | null;
};

export type SearchHit = { symbol: string; name: string; type: string | null };

export type IndexRow = {
  id: string;
  name: string;
  price: number | null;
  change: number | null;
  changePercent: number | null;
  asOf: string | null;
};

export type NewsItem = {
  id: number;
  headline: string;
  publisher: string | null;
  url: string | null;
  publishedAt: string;
};

export type Quote = {
  price: number;
  change: number | null;
  changePercent: number | null;
  source: string;
  asOf: string;
  delayed: boolean;
};

export type Tick = { time: string; price: number };

export type Range = "live" | "1d" | "5d" | "1mo" | "3mo" | "6mo" | "1y" | "5y";
