import { createContext } from "react";

export type Zone = "UTC" | "Europe/Berlin" | "America/New_York";
export const ZONES: Record<Zone, string> = { UTC: "UTC", "Europe/Berlin": "Berlin", "America/New_York": "New York" };
export const ZoneContext = createContext<Zone>("UTC");

type Maybe = number | null | undefined;
const NONE = "–";

export const number = (x: Maybe, digits = 2) =>
  x == null ? NONE : x.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });

export const money = (x: Maybe, currency = "USD") =>
  x == null
    ? NONE
    : x.toLocaleString("en-US", {
        style: "currency", currency, minimumFractionDigits: 2, maximumFractionDigits: Math.abs(x) < 1 ? 5 : 2,
      });

export const compact = (x: Maybe) =>
  x == null ? NONE : x.toLocaleString("en-US", { notation: "compact", maximumFractionDigits: 1 });

/** Große Dollarbeträge: -2788000000 wird zu -$2.8B. */
export const dollars = (x: Maybe) => (x == null ? NONE : `${x < 0 ? "-" : ""}$${compact(Math.abs(x))}`);

export const tone = (x: Maybe) => (x == null ? "mute" : x >= 0 ? "up" : "down");
/** Prozentwert mit Vorzeichen: 1.24 wird zu +1.24%. */
export const change = (x: Maybe) => (x == null ? NONE : `${x >= 0 ? "+" : "-"}${number(Math.abs(x))}%`);

export const stamp = (iso: string, zone: Zone) =>
  `${new Date(iso).toLocaleString("en-US", { timeZone: zone, month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })} ${ZONES[zone]}`;

export const day = (iso: string) =>
  new Date(iso).toLocaleDateString("en-US", { timeZone: "UTC", month: "short", day: "numeric", year: "numeric" });

const SOURCES: Record<string, string> = {
  sec: "SEC EDGAR", yfinance: "yfinance", finnhub: "Finnhub", kraken: "Kraken", supabase: "Supabase", sample: "Sample data",
};
export const sourceName = (source: string) => source.split(", ").map((s) => SOURCES[s] ?? s).join(", ");

export const isCrypto = (symbol: string) => symbol.includes("/");
export const currencyOf = (symbol: string) => symbol.split("/")[1] ?? "USD";
