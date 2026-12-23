"use client";

import { useContext, useEffect, useRef, useState } from "react";
import type { PointerEvent } from "react";
import { change, compact, currencyOf, day, money, number, stamp, tone, ZoneContext } from "@/lib/format";
import type { Bar, Range } from "@/lib/types";
import { Icon } from "./icon";
import { useZoom } from "./zoom";

export function Sparkline({ bars }: { bars: Bar[] }) {
  const step = Math.max(1, Math.floor(bars.length / 36));
  const closes = bars.filter((_, i) => (bars.length - 1 - i) % step === 0).map((b) => b.close);
  if (closes.length < 2) return null;
  const min = Math.min(...closes);
  const spread = Math.max(...closes) - min || 1;
  const points = closes.map((c, i) => `${((i * 74) / (closes.length - 1)).toFixed(1)},${(31 - ((c - min) / spread) * 28).toFixed(1)}`).join(" ");
  return (
    <svg width="74" height="34" viewBox="0 0 74 34" role="img" aria-label="Price over one year">
      <polyline points={points} fill="none" stroke="var(--cool)" strokeWidth="1.6" />
    </svg>
  );
}

const RIGHT = 80; // Platz für die Preisachse
const TIP = { w: 216, h: 191, small: 102, gap: 18 }; // Größe der Anzeige am Zeiger, siehe .tip
const axisPrice = (v: number) => number(v, v > 9999 ? 0 : v < 10 ? 4 : 2);
const DAY = 86_400_000;
const hasTime = (bar: Bar) => bar.time.includes("T");

export function PriceChart({ bars: all, symbol, range }: { bars: Bar[]; symbol: string; range: Range }) {
  const zone = useContext(ZoneContext);
  const ref = useRef<SVGSVGElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [pointer, setPointer] = useState<{ x: number; y: number } | null>(null);

  useEffect(() => {
    const svg = ref.current;
    if (!svg) return;
    const observer = new ResizeObserver(() => setSize({ w: svg.clientWidth, h: svg.clientHeight }));
    observer.observe(svg);
    return () => observer.disconnect();
  }, []);

  const live = range === "live";
  const width = Math.max(1, size.w - RIGHT);
  const { bars: data, zoomed, drag, zoom, reset, canZoomIn, onPointerDown, onPointerMove, onPointerEnd } = useZoom(all, ref, width);
  const n = data.length;
  const step = width / n;
  // Live kommen Kurse unregelmäßig, dort zählt die echte Zeit. Sonst rücken Handelszeiten lückenlos zusammen.
  const start = live ? Date.parse(data[0].time) : 0;
  const duration = live ? Math.max(1, Date.parse(data[n - 1].time) - start) : 1;
  const xs = data.map((b, i) => (live ? ((Date.parse(b.time) - start) / duration) * (width - 8) : (i + 0.5) * step));

  const nearest = (x: number) => xs.reduce((best, at, i) => (Math.abs(at - x) < Math.abs(xs[best] - x) ? i : best), 0);
  const hover = pointer && (drag || pointer.x <= width) ? nearest(pointer.x) : null;
  const bar = hover === null ? null : data[hover];

  const visible = Date.parse(data[n - 1].time) - Date.parse(data[0].time);
  const tickLabel = (bar: Bar) => {
    const date = new Date(bar.time);
    if (hasTime(bar) && visible < 1.5 * DAY) return date.toLocaleTimeString("en-GB", { timeZone: zone, hour: "2-digit", minute: "2-digit" });
    const rest = visible > 200 * DAY ? { year: "numeric" as const } : { day: "numeric" as const };
    return date.toLocaleDateString("en-US", { timeZone: hasTime(bar) ? zone : "UTC", month: "short", ...rest });
  };

  const bottom = size.h - 30;
  const plot = bottom - 48;
  const values = data.flatMap((b) => [b.low, b.high, b.sma50 ?? b.close, b.sma200 ?? b.close]);
  let low = Math.min(...values);
  let high = Math.max(...values);
  const pad = (high - low) * 0.06 || high * 0.001;
  low -= pad;
  high += pad;
  const y = (v: number) => 6 + ((high - v) / (high - low)) * (plot - 6);

  // Prozent gilt für das, was man sieht: ganzer Chart, Ausschnitt oder der gerade gezogene Bereich.
  // Im Live-Chart fallen beim Ziehen alte Kurse weg, deshalb nie über den letzten hinaus zeigen.
  const marked = drag ? [drag.from, drag.to].map((i) => Math.min(i, n - 1)).sort((a, b) => a - b) : [0, hover ?? n - 1];
  const since = (data[marked[1]].close / data[marked[0]].open - 1) * 100;
  const sinceLabel = drag ? "in this selection" : zoomed ? "since zoom start" : "since chart start";

  const small = live || size.w < 500; // nur Zeit, Preis und Veränderung

  /** Neben dem Zeiger, und oben oder unten, je nachdem wo der Kurs weniger verdeckt wird. */
  function tipPosition(i: number) {
    const height = small ? TIP.small : TIP.h;
    const left = xs[i] + TIP.gap + TIP.w <= width ? xs[i] + TIP.gap : Math.max(0, xs[i] - TIP.gap - TIP.w);
    const near = data.filter((_, k) => xs[k] >= left && xs[k] <= left + TIP.w);
    const above = Math.min(plot, ...near.map((b) => y(b.high)));
    const below = bottom - Math.max(0, ...near.map((b) => y(b.low)));
    return `translate(${left}px, ${above >= below ? 4 : bottom - height - 4}px)`;
  }

  /** Kurze Zeit für das Schild an der Zeitachse. */
  const axisTime = (b: Bar) => {
    if (!hasTime(b)) return day(b.time);
    const time = new Date(b.time).toLocaleTimeString("en-GB", { timeZone: zone, hour: "2-digit", minute: "2-digit", ...(live ? { second: "2-digit" } : {}) });
    return live || range === "1d" ? time : `${new Date(b.time).toLocaleDateString("en-US", { timeZone: zone, month: "short", day: "numeric" })}, ${time}`;
  };

  function drawing() {
    if (size.w <= RIGHT) return null;
    /** Fehlende Werte unterbrechen die Linie, statt sie zu erfinden. */
    const line = (key: "close" | "sma50" | "sma200") => {
      let pen = "M";
      return data
        .map((b, i) => {
          const value = b[key];
          if (value == null) {
            pen = "M";
            return "";
          }
          const point = `${pen}${xs[i].toFixed(1)} ${y(value).toFixed(1)}`;
          pen = "L";
          return point;
        })
        .join("");
    };

    const raw = (high - low) / 5;
    const power = 10 ** Math.floor(Math.log10(raw));
    const tick = ([1, 2, 2.5, 5, 10].find((m) => m * power >= raw) ?? 10) * power;
    const ticks = Array.from({ length: 12 }, (_, i) => (Math.ceil(low / tick) + i) * tick).filter((v) => v < high);
    const digits = tick >= 1 ? (tick % 1 ? 1 : 0) : Math.min(5, Math.ceil(-Math.log10(tick)) + 1);
    const labels = Math.min(n, size.w < 600 ? 3 : 6);
    const columns = Array.from({ length: labels }, (_, j) => nearest(((j + 0.5) * width) / labels));
    const maxVolume = Math.max(1, ...data.map((b) => b.volume ?? 0));
    const candles = !live && step >= 2.4; // sonst zu eng: Linie zeichnen
    const last = data[n - 1].close;
    const body = Math.min(step * 0.68, 14);
    const timeW = bar ? axisTime(bar).length * 8.6 + 16 : 0;
    const timeX = hover === null ? 0 : Math.min(Math.max(xs[hover], timeW / 2), width - timeW / 2);

    return (
      <>
        {ticks.map((v) => (
          <g key={v}>
            <path d={`M0 ${y(v)}H${width}`} stroke="var(--line)" />
            {Math.abs(y(v) - y(last)) > 20 && <text x={width + 13} y={y(v) + 5}>{number(v, digits)}</text>}
          </g>
        ))}
        {[...new Set(columns)].map((i, j, list) => (
          <g key={i}>
            <path d={`M${xs[i]} 0V${bottom}`} stroke="var(--line)" />
            {(j === 0 || tickLabel(data[i]) !== tickLabel(data[list[j - 1]])) && <text x={Math.max(24, xs[i])} y={size.h - 6} textAnchor="middle">{tickLabel(data[i])}</text>}
          </g>
        ))}
        {!live && data.map((b, i) => {
          const color = b.close >= b.open ? "var(--up)" : "var(--down)";
          const height = ((b.volume ?? 0) / maxVolume) * 40;
          return (
            <g key={b.time}>
              <rect x={xs[i] - body / 2} y={bottom - height} width={body} height={height} fill={color} opacity="0.5" />
              {candles && (
                <>
                  <path d={`M${xs[i]} ${y(b.high)}V${y(b.low)}`} stroke={color} />
                  <rect x={xs[i] - body / 2} y={y(Math.max(b.open, b.close))} width={body} height={Math.max(1, Math.abs(y(b.open) - y(b.close)))} fill={color} />
                </>
              )}
            </g>
          );
        })}
        {!candles && <path d={line("close")} fill="none" stroke="var(--ink)" strokeWidth="1.8" />}
        <path d={line("sma50")} fill="none" stroke="var(--sma50)" strokeWidth="1.8" />
        <path d={line("sma200")} fill="none" stroke="var(--sma200)" strokeWidth="1.6" />
        {live && <circle cx={xs[n - 1]} cy={y(last)} r="4" fill="var(--cool)" />}
        <path d={`M${width + 1} ${y(last)}l8 -12h${RIGHT - 10}v24h-${RIGHT - 10}z`} fill="var(--ink)" />
        <text className="last" x={width + 13} y={y(last) + 5}>{axisPrice(last)}</text>
        {bar && hover !== null && (
          <g className="cross">
            {drag ? (
              <rect className="picked" x={xs[marked[0]]} y="0" width={xs[marked[1]] - xs[marked[0]]} height={bottom} />
            ) : (
              <rect x={xs[hover]} y="0" width={Math.max(0, width - xs[hover])} height={bottom} fill="var(--panel)" opacity="0.45" />
            )}
            <path d={`M${xs[hover]} 0V${bottom}M0 ${y(bar.close)}H${width}`} />
            <circle cx={xs[hover]} cy={y(bar.close)} r="10" fill="var(--amber)" opacity="0.22" />
            <circle cx={xs[hover]} cy={y(bar.close)} r="4.5" fill="var(--amber)" stroke="var(--panel)" strokeWidth="2" />
            <path className="tag" d={`M${width + 1} ${y(bar.close)}l8 -12h${RIGHT - 10}v24h-${RIGHT - 10}z`} />
            <text x={width + 13} y={y(bar.close) + 5}>{axisPrice(bar.close)}</text>
            <rect className="tag" x={timeX - timeW / 2} y={bottom + 3} width={timeW} height="24" rx="4" />
            <text x={timeX} y={size.h - 10} textAnchor="middle">{axisTime(bar)}</text>
          </g>
        )}
      </>
    );
  }

  /** Merkt sich die Stelle und gibt die Kerze darunter zurück. */
  function track(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const x = event.clientX - box.left;
    setPointer({ x, y: event.clientY - box.top });
    return x <= width || drag ? nearest(x) : null;
  }

  const currency = currencyOf(symbol);
  const total = (data[n - 1].close / data[0].open - 1) * 100;
  const label = (b: Bar) => (hasTime(b) ? stamp(b.time, zone) : day(b.time));
  const averages = data.some((b) => b.sma50 != null || b.sma200 != null);
  return (
    <>
      <div className="legend n">
        {averages ? (
          <>
            <span><i style={{ background: "var(--sma50)" }} />SMA 50{bar && ` ${number(bar.sma50)}`}</span>
            <span><i style={{ background: "var(--sma200)" }} />SMA 200{bar && ` ${number(bar.sma200)}`}</span>
          </>
        ) : (
          <span className="mute">{live ? "Last 15 minutes, updates with every new price" : { "1d": "5-minute candles", "5d": "15-minute candles" }[range as string] ?? "Hourly candles"}</span>
        )}
      </div>
      <div className="zoombar">
        {zoomed ? (
          <p className="n">
            <time>{label(data[0])} to {label(data[n - 1])}</time>
            <b className={tone(total)}>{change(total)}</b>
            <span>High {axisPrice(Math.max(...data.map((b) => b.high)))}</span>
            <span>Low {axisPrice(Math.min(...data.map((b) => b.low)))}</span>
          </p>
        ) : (
          <p>Drag across the chart to zoom in, or pinch with two fingers.</p>
        )}
        <div role="group" aria-label="Zoom">
          <button type="button" aria-label="Zoom out" disabled={!zoomed} onClick={() => zoom(2)}><Icon name="minus" /></button>
          <button type="button" aria-label="Zoom in" disabled={!canZoomIn} onClick={() => zoom(0.5)}><Icon name="plus" /></button>
          <button type="button" disabled={!zoomed} onClick={reset}>Reset</button>
        </div>
      </div>
      <div className="chartbox">
        <svg
          ref={ref}
          className="chart"
          role="img"
          aria-label={`${symbol} price chart`}
          onPointerDown={(e) => onPointerDown(e, track(e))}
          onPointerMove={(e) => onPointerMove(e, track(e))}
          onPointerUp={onPointerEnd}
          onPointerCancel={onPointerEnd}
          onPointerLeave={(e) => { setPointer(null); onPointerEnd(e); }}
          onDoubleClick={reset}
        >
          {drawing()}
        </svg>
        {bar && hover !== null && (
          <div className="tip" style={{ transform: tipPosition(hover) }}>
            <time>{live ? new Date(bar.time).toLocaleTimeString("en-GB", { timeZone: zone }) : hasTime(bar) ? stamp(bar.time, zone) : day(bar.time)}</time>
            <strong>{money(bar.close, currency)}</strong>
            <p><b className={tone(since)}>{change(since)}</b> {sinceLabel}</p>
            {!small && (
              <dl>
                <div><dt>Open</dt><dd>{axisPrice(bar.open)}</dd></div>
                <div><dt>High</dt><dd>{axisPrice(bar.high)}</dd></div>
                <div><dt>Volume</dt><dd>{compact(bar.volume)}</dd></div>
                <div><dt>Low</dt><dd>{axisPrice(bar.low)}</dd></div>
              </dl>
            )}
          </div>
        )}
      </div>
    </>
  );
}
