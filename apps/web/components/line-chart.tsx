"use client";

import { useEffect, useRef, useState } from "react";
import type { KeyboardEvent, PointerEvent } from "react";
import { day } from "@/lib/format";
import styles from "./analysis.module.css";
import { rate } from "./parts";

/** Farbe gehört zum Wert, nicht zum Rang. Die Reihenfolge ist auf Farbfehlsichtigkeit geprüft. */
export const SERIES = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300"];
export const REFERENCE = "var(--ink-2)"; // Vergleichsindex: neutral

export type Line = { name: string; color: string; values: number[] };

const HEIGHT = 300;
const BOTTOM = 28;
const LEFT = 60;

/** Renditen im Zeitverlauf. Alle Linien teilen eine Achse, `values` sind Anteile (0.12 = 12 %). */
export function LineChart({ dates, lines, label }: { dates: string[]; lines: Line[]; label: string }) {
  const ref = useRef<SVGSVGElement>(null);
  const [width, setWidth] = useState(0);
  const [hover, setHover] = useState<number | null>(null);

  useEffect(() => {
    const svg = ref.current;
    if (!svg) return;
    const observer = new ResizeObserver(() => setWidth(svg.clientWidth));
    observer.observe(svg);
    return () => observer.disconnect();
  }, []);

  const names = width > 560; // sonst bleibt nur die Legende
  const right = names ? 12 + Math.max(...lines.map((l) => l.name.length)) * 8.6 : 8;
  const plot = Math.max(1, width - LEFT - right);
  const first = Date.parse(dates[0]);
  const length = Math.max(1, Date.parse(dates[dates.length - 1]) - first);
  const xs = dates.map((d) => LEFT + ((Date.parse(d) - first) / length) * plot);
  const all = lines.flatMap((l) => l.values);
  let low = Math.min(0, ...all);
  let high = Math.max(0, ...all);
  const pad = (high - low) * 0.05 || 0.01;
  low -= pad;
  high += pad;
  const bottom = HEIGHT - BOTTOM;
  const y = (v: number) => 8 + ((high - v) / (high - low)) * (bottom - 8);

  function drawing() {
    if (width <= LEFT) return null;
    const raw = (high - low) / 5;
    const power = 10 ** Math.floor(Math.log10(raw));
    const tick = ([1, 2, 2.5, 5, 10].find((m) => m * power >= raw) ?? 10) * power;
    const ticks = Array.from({ length: 12 }, (_, i) => (Math.ceil(low / tick) + i) * tick).filter((v) => v < high);
    const digits = Math.min(2, Math.max(0, Math.ceil(-Math.log10(tick * 100) - 1e-9) + (tick * 100 < 10 && (tick * 100) % 1 ? 1 : 0)));
    const count = width < 600 ? 3 : 6;
    const long = length > 400 * 86_400_000;
    const labels = Array.from({ length: count }, (_, i) => first + ((i + 0.5) / count) * length);
    // Namen am Linienende, mit Mindestabstand, damit sie sich nicht überdecken.
    const ends = lines
      .map((l) => ({ ...l, at: y(l.values[l.values.length - 1]) }))
      .sort((a, b) => a.at - b.at);
    ends.forEach((e, i) => { if (i) e.at = Math.max(e.at, ends[i - 1].at + 17); });
    for (let i = ends.length - 1; i >= 0; i--) ends[i].at = Math.min(ends[i].at, i === ends.length - 1 ? bottom : ends[i + 1].at - 17);
    return (
      <>
        {ticks.map((v) => (
          <g key={v}>
            <path d={`M${LEFT} ${y(v)}H${LEFT + plot}`} stroke={Math.abs(v) < tick / 2 ? "var(--edge)" : "var(--line)"} />
            <text x={LEFT - 8} y={y(v) + 5} textAnchor="end">{(v * 100).toFixed(digits)}%</text>
          </g>
        ))}
        {labels.map((time) => (
          <text key={time} x={LEFT + ((time - first) / length) * plot} y={HEIGHT - 6} textAnchor="middle">
            {new Date(time).toLocaleDateString("en-US", { timeZone: "UTC", month: "short", ...(long ? { year: "numeric" } : { day: "numeric" }) })}
          </text>
        ))}
        {lines.map((l) => (
          <path key={l.name} d={l.values.map((v, i) => `${i ? "L" : "M"}${xs[i].toFixed(1)} ${y(v).toFixed(1)}`).join("")} fill="none" stroke={l.color} strokeWidth="2" strokeLinejoin="round" />
        ))}
        {names && ends.map((e) => <text key={e.name} className={styles.end} x={LEFT + plot + 8} y={e.at + 5}>{e.name}</text>)}
        {hover !== null && (
          <g>
            <path d={`M${xs[hover]} 0V${bottom}`} stroke="var(--amber)" />
            {lines.map((l) => <circle key={l.name} cx={xs[hover]} cy={y(l.values[hover])} r="4.5" fill={l.color} stroke="var(--panel)" strokeWidth="2" />)}
          </g>
        )}
      </>
    );
  }

  function onMove(event: PointerEvent<SVGSVGElement>) {
    const x = event.clientX - event.currentTarget.getBoundingClientRect().left;
    setHover(xs.reduce((best, at, i) => (Math.abs(at - x) < Math.abs(xs[best] - x) ? i : best), 0));
  }

  function onKeyDown(event: KeyboardEvent) {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    setHover((h) => Math.min(dates.length - 1, Math.max(0, (h ?? dates.length - 1) + step)));
  }

  return (
    <div className={styles.chart}>
      <div className={styles.legend}>
        {lines.map((l) => <span key={l.name}><i style={{ background: l.color }} />{l.name}</span>)}
      </div>
      <div className={styles.plot}>
        <svg ref={ref} height={HEIGHT} role="img" aria-label={label} tabIndex={0} onPointerMove={onMove} onPointerDown={onMove} onPointerLeave={() => setHover(null)} onKeyDown={onKeyDown} onBlur={() => setHover(null)}>
          {drawing()}
        </svg>
        {hover !== null && (
          <div className={styles.tip} style={xs[hover] > width / 2 ? { right: width - xs[hover] + 14 } : { left: xs[hover] + 14 }}>
            <time dateTime={dates[hover]}>{day(dates[hover])}</time>
            {[...lines].sort((a, b) => b.values[hover] - a.values[hover]).map((l) => (
              <div key={l.name}><i style={{ background: l.color }} /><span>{l.name}</span><b>{rate(l.values[hover], true)}</b></div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
