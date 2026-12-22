"use client";

import { useContext } from "react";
import type { ReactNode } from "react";
import { useApi } from "@/lib/api";
import type { Loaded } from "@/lib/api";
import { change, isCrypto, number, sourceName, stamp, tone, ZoneContext } from "@/lib/format";
import { demoFacts } from "@/lib/demo";
import type { Bar, Envelope, IndexRow, NewsItem, Quote } from "@/lib/types";
import { Skeleton } from "./icon";

const FIVE_MINUTES = 300_000;

export const barsPath = (symbol: string, range: string) => `/api/bars/${symbol}?interval=1d&range=${range}`;

export function Source({ of }: { of: { source: string; asOf: string; delayed?: boolean } }) {
  const zone = useContext(ZoneContext);
  return (
    <p className="meta">
      <span>{sourceName(of.source)}</span>
      <time dateTime={of.asOf}>{stamp(of.asOf, zone)}</time>
      {of.delayed && <span>delayed</span>}
    </p>
  );
}

/** Zeigt Laden, Fehler oder Inhalt. Fehler werden nie durch Beispielwerte ersetzt. */
export function Panel<T>({ state, children }: { state: Loaded<T>; children: (data: T, envelope: Envelope<T>) => ReactNode }) {
  if (!state.result) {
    return state.error ? <p className="error" role="alert">{state.error.message}</p> : <Skeleton />;
  }
  return (
    <>
      {children(state.result.data, state.result)}
      <Source of={state.result} />
      {state.error && <p className="error">Update failed: {state.error.message}</p>}
    </>
  );
}

/** Live-Kurs, sonst der letzte Tageskurs. Quelle und Zeitpunkt gehören immer dazu. */
export function usePrice(symbol: string, live: Quote | undefined): { quote?: Quote; bars: Loaded<Bar[]> } {
  const bars = useApi<Bar[]>(barsPath(symbol, "1y"), FIVE_MINUTES);
  if (live || !bars.result?.data.length) return { quote: live, bars };
  const { data, source, asOf, delayed } = bars.result;
  const last = data[data.length - 1].close;
  const previous = data.length > 1 ? data[data.length - 2].close : null;
  return {
    bars,
    quote: {
      price: last,
      change: previous === null ? null : last - previous,
      changePercent: previous === null ? null : (last / previous - 1) * 100,
      source, asOf, delayed,
    },
  };
}

export const NO_FILINGS = <p className="mute">Not available for cryptocurrencies.</p>;

/** Beispielwerte für FA und DES, solange kein Backend erreichbar ist. */
export function SampleFacts({ symbol }: { symbol: string }) {
  const facts = demoFacts(symbol);
  if (!facts) return <p className="mute">No sample data for {symbol}.</p>;
  return <div className="facts">{facts.map(([label, value]) => <div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>;
}

export function News({ symbol, count, tagged = false }: { symbol: string; count: number; tagged?: boolean }) {
  const zone = useContext(ZoneContext);
  const state = useApi<NewsItem[]>(isCrypto(symbol) ? null : `/api/news/${symbol}?limit=40`, FIVE_MINUTES);
  if (isCrypto(symbol)) return NO_FILINGS;
  return (
    <Panel state={state}>
      {(items) =>
        items.length ? (
          items.slice(0, count).map((item) => (
            <div className="news" key={item.id}>
              {tagged && <b>{symbol} </b>}
              {item.url ? <a href={item.url} target="_blank" rel="noreferrer">{item.headline}</a> : item.headline}
              <div className="meta">
                <time dateTime={item.publishedAt}>{stamp(item.publishedAt, zone)}</time>
                {item.publisher && <span>{item.publisher}</span>}
              </div>
            </div>
          ))
        ) : (
          <p className="mute">No news in the last 14 days.</p>
        )
      }
    </Panel>
  );
}

/** Einschätzung kommt aus einer festen Regel, nicht aus einem Sprachmodell. */
export function Insight({ symbol, bars }: { symbol: string; bars: Loaded<Bar[]> }) {
  return (
    <Panel state={bars}>
      {(data) => {
        const { close, sma50, sma200 } = data[data.length - 1];
        if (sma50 === null || sma200 === null) return <p>Not enough price history for the 200-day average yet.</p>;
        const above = Number(close > sma50) + Number(close > sma200);
        const place = (average: number) => `${number(Math.abs(close / average - 1) * 100, 1)}% ${close > average ? "above" : "below"}`;
        return (
          <>
            <p>{symbol} is <strong>{place(sma50)}</strong> its 50-day average and <strong>{place(sma200)}</strong> its 200-day average.</p>
            <span className={`verdict ${["down", "mute", "up"][above]}`}>Trend: {["Bearish", "Neutral", "Bullish"][above]}</span>
            <p className="hint">Rule: price against both averages. Not a forecast, not investment advice.</p>
          </>
        );
      }}
    </Panel>
  );
}

export function Markets() {
  const zone = useContext(ZoneContext);
  const state = useApi<IndexRow[]>("/api/indices", 60_000);
  return (
    <Panel state={state}>
      {(rows) => (
        <div className="scroll">
          <table>
            <thead><tr><th>Name</th><th className="right">Last</th><th className="right">1D</th><th className="right">As of</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>{r.name}</td>
                  <td className="n right">{number(r.price, r.id === "EURUSD" ? 4 : 2)}</td>
                  <td className={`n right ${tone(r.changePercent)}`}>{change(r.changePercent)}</td>
                  <td className="n right mute">{r.asOf ? stamp(r.asOf, zone) : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}
