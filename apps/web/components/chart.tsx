"use client";

import { useEffect, useRef, useState } from "react";
import type { PointerEvent } from "react";
import { day, number } from "@/lib/format";
import type { Bar, Range } from "@/lib/types";

export function Sparkline({ bars }: { bars: Bar[] }) {
  const step = Math.max(1, Math.floor(bars.length / 36));
  const closes = bars.filter((_, i) => (bars.length - 1 - i) % step === 0).map((b) => b.close);
  if (closes.length < 2) return null;
  const min = Math.min(...closes);
  const spread = Math.max(...closes) - min || 1;
  const points = closes.map((c, i) => `${((i * 74) / (closes.length - 1)).toFixed(1)},${(31 - ((c - min) / spread) * 28).toFixed(1)}`).join(" ");
  const color = `var(--${bars[bars.length - 1].close >= bars[0].close ? "up" : "down"})`;
  return (
    <svg width="74" height="34" viewBox="0 0 74 34" role="img" aria-label="Price over one year">
      <polygon points={`0,34 ${points} 74,34`} fill={color} opacity="0.13" />
      <polyline points={points} fill="none" stroke={color} strokeWidth="1.7" />
    </svg>
  );
}

export function PriceChart({ bars: data, symbol, range }: { bars: Bar[]; symbol: string; range: Range }) {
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

  const n = data.length;
  const right = 72;
  const step = Math.max(0.01, (size.w - right) / n);
  const bar = hover !== null && hover < n ? data[hover] : null;
  const long = range === "1y" || range === "5y";
  const tickLabel = (time: string) =>
    new Date(time).toLocaleDateString("en-US", { timeZone: "UTC", month: "short", ...(long ? { year: "numeric" } : { day: "numeric" }) });

  function drawing() {
    if (size.w <= right) return null;
    const width = size.w - right;
    const bottom = size.h - 30;
    const plot = bottom - 48;
    const values = data.flatMap((b) => [b.low, b.high, b.sma50 ?? b.close, b.sma200 ?? b.close]);
    let low = Math.min(...values);
    let high = Math.max(...values);
    const pad = (high - low) * 0.06 || high * 0.01;
    low -= pad;
    high += pad;
    const x = (i: number) => (i + 0.5) * step;
    const y = (v: number) => 6 + ((high - v) / (high - low)) * (plot - 6);
    /** Fehlende Werte unterbrechen die Linie, statt sie zu erfinden. */
    const line = (key: "close" | "sma50" | "sma200") => {
      let pen = "M";
      return data
        .map((b, i) => {
          const value = b[key];
          if (value === null) {
            pen = "M";
            return "";
          }
          const point = `${pen}${x(i).toFixed(1)} ${y(value).toFixed(1)}`;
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
    const columns = Array.from({ length: labels }, (_, j) => Math.floor(((j + 0.5) * n) / labels));
    const maxVolume = Math.max(1, ...data.map((b) => b.volume ?? 0));
    const candles = step >= 2.4; // sonst zu eng: Linie zeichnen
    const last = data[n - 1].close;
    const body = Math.min(step * 0.68, 14);

    return (
      <>
        {ticks.map((v) => (
          <g key={v}>
            <path d={`M0 ${y(v)}H${width}`} stroke="#222c40" />
            {Math.abs(y(v) - y(last)) > 20 && <text x={width + 13} y={y(v) + 5}>{number(v, digits)}</text>}
          </g>
        ))}
        {columns.map((i) => (
          <g key={i}>
            <path d={`M${x(i)} 0V${bottom}`} stroke="#222c40" />
            <text x={x(i)} y={size.h - 6} textAnchor="middle">{tickLabel(data[i].time)}</text>
          </g>
        ))}
        {data.map((b, i) => {
          const color = b.close >= b.open ? "var(--up)" : "var(--down)";
          const height = ((b.volume ?? 0) / maxVolume) * 40;
          return (
            <g key={b.time}>
              <rect x={x(i) - body / 2} y={bottom - height} width={body} height={height} fill={color} opacity="0.5" />
              {candles && (
                <>
                  <path d={`M${x(i)} ${y(b.high)}V${y(b.low)}`} stroke={color} />
                  <rect x={x(i) - body / 2} y={y(Math.max(b.open, b.close))} width={body} height={Math.max(1, Math.abs(y(b.open) - y(b.close)))} fill={color} />
                </>
              )}
            </g>
          );
        })}
        {!candles && <path d={line("close")} fill="none" stroke="var(--up)" strokeWidth="1.8" />}
        <path d={line("sma50")} fill="none" stroke="var(--sma50)" strokeWidth="1.6" />
        <path d={line("sma200")} fill="none" stroke="var(--sma200)" strokeWidth="1.6" />
        <path d={`M${width + 1} ${y(last)}l8 -12h${right - 10}v24h-${right - 10}z`} fill="#35cf6c" />
        <text x={width + 13} y={y(last) + 5} style={{ fill: "#04140a", fontWeight: 600 }}>{number(last, last > 9999 ? 0 : last < 1 ? 4 : 2)}</text>
        {bar && hover !== null && (
          <path d={`M${x(hover)} 0V${bottom}M0 ${y(bar.close)}H${width}`} stroke="#9aa6bd" strokeDasharray="3 4" />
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
        <span><i style={{ background: "var(--sma50)" }} />SMA 50{bar && ` ${number(bar.sma50)}`}</span>
        <span><i style={{ background: "var(--sma200)" }} />SMA 200{bar && ` ${number(bar.sma200)}`}</span>
        {bar && (
          <span className="mute">
            {day(bar.time)} · O {number(bar.open)} H {number(bar.high)} L {number(bar.low)} C {number(bar.close)}
          </span>
        )}
      </div>
      <svg ref={ref} className="chart" role="img" aria-label={`${symbol} price chart`} onPointerMove={onMove} onPointerLeave={() => setHover(null)}>
        {drawing()}
      </svg>
    </>
  );
}
