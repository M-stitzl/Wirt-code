"use client";

import { useContext } from "react";
import { useApi } from "@/lib/api";
import type { Feed, Loaded } from "@/lib/api";
import { sourceName, stamp, ZoneContext } from "@/lib/format";
import type { Bar, Range } from "@/lib/types";
import { PriceChart } from "./chart";
import { barsPath, Panel } from "./panels";

export const RANGES: Record<Range, string> = {
  live: "Live", "1d": "1D", "5d": "1W", "1mo": "1M", "3mo": "3M", "6mo": "6M", "1y": "1Y", "5y": "5Y",
};
export const RANGE_KEYS = Object.keys(RANGES) as Range[];

const INTRADAY: Partial<Record<Range, string>> = { live: "1h", "1d": "1d", "5d": "5d", "1mo": "1mo" };
const LIVE_WINDOW = 15 * 60_000;

export function ChartPanel({ symbol, range, onRange, feed }: { symbol: string; range: Range; onRange: (range: Range) => void; feed: Feed }) {
  const span = INTRADAY[range];
  const fine = useApi<Bar[]>(span ? `/api/intraday/${symbol}?range=${span}` : null, range === "live" || range === "1d" ? 60_000 : 300_000);
  // Ein Backend ohne /api/intraday antwortet mit "Not Found". Dann zeigt 1M wenigstens Tageskurse.
  const missing = fine.error?.status === 404 && fine.error.message === "Not Found";
  const daily = useApi<Bar[]>(!span || (missing && range === "1mo") ? barsPath(symbol, range) : null, 300_000);

  return (
    <div className="body">
      <div className="ranges">
        {RANGE_KEYS.map((r) => (
          <button key={r} type="button" className={r === range ? "on" : ""} aria-pressed={r === range} onClick={() => onRange(r)}>{RANGES[r]}</button>
        ))}
      </div>
      <div className="plot">
        {range === "live" ? (
          <LiveChart symbol={symbol} history={fine} feed={feed} />
        ) : missing && range !== "1mo" ? (
          <p className="notice">This view needs prices within the day. The running backend does not provide them yet (GET /api/intraday).</p>
        ) : (
          <>
            <Panel state={span && !missing ? fine : daily}>{(bars) => <PriceChart key={`${symbol} ${range}`} bars={bars} symbol={symbol} range={range} />}</Panel>
            {missing && <p className="notice">Showing daily closes. Hourly prices need the newer backend (GET /api/intraday).</p>}
          </>
        )}
      </div>
    </div>
  );
}

/** Minutenkurse der letzten 15 Minuten, danach jeder Kurs, der seit dem Öffnen der Seite eintrifft. */
function LiveChart({ symbol, history, feed }: { symbol: string; history: Loaded<Bar[]>; feed: Feed }) {
  const ticks = feed.ticks[symbol] ?? [];
  // Eigene Live-Kurse gehen vor: Minutenkerzen zählen nur, wenn sie vor dem ersten davon enden.
  const firstTick = ticks.length ? Date.parse(ticks[0].time) : Infinity;
  const past = (history.result?.data ?? []).filter((b) => Date.parse(b.time) + 60_000 <= firstTick);
  const all = [...past, ...ticks.map(({ time, price }) => ({ time, open: price, high: price, low: price, close: price, volume: null }))];
  const newest = all.length ? Date.parse(all[all.length - 1].time) : 0;
  const bars = all.filter((b) => Date.parse(b.time) >= newest - LIVE_WINDOW);
  const quote = feed.quotes[symbol];
  const zone = useContext(ZoneContext);

  if (bars.length < 2) {
    return <p className="notice">{feed.errors[symbol] ?? (history.error && history.error.message !== "Not Found" ? history.error.message : null) ?? "Waiting for the next trades. The chart grows with every new price."}</p>;
  }
  const source = ticks.length && quote ? quote : history.result;
  return (
    <>
      <Panel state={{ result: source && { data: bars, source: source.source, asOf: source.asOf, delayed: source.delayed } }}>
        {(data) => <PriceChart key={symbol} bars={data} symbol={symbol} range="live" />}
      </Panel>
      {ticks.length > 0 && past.length > 0 && history.result && (
        <p className="notice">Before {stamp(ticks[0].time, zone)}: minute prices from {sourceName(history.result.source)}{history.result.delayed && ", delayed"}.</p>
      )}
    </>
  );
}
