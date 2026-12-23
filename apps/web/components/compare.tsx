"use client";

import { useState } from "react";
import type { FormEvent } from "react";
import { useApi } from "@/lib/api";
import { day, tone } from "@/lib/format";
import type { Comparison, Span } from "@/lib/types";
import styles from "./analysis.module.css";
import { LineChart, REFERENCE, SERIES } from "./line-chart";
import { Panel } from "./panels";
import { Choice, rate, SPANS } from "./parts";

export const MAX_COMPARED = 6;

/** `symbols` kommt von der Seite, damit "AAPL MSFT COMP" im Suchfeld funktioniert. */
export function ComparePanel({ symbols, onCompare }: { symbols: string[]; onCompare: (text: string) => boolean }) {
  const [text, setText] = useState(symbols.join(" "));
  const [span, setSpan] = useState<Span>("1y");
  const state = useApi<Comparison>(symbols.length ? `/api/compare?symbols=${encodeURIComponent(symbols.join(","))}&range=${span}` : null);

  function submit(event: FormEvent) {
    event.preventDefault();
    onCompare(text);
  }

  return (
    <section className="panel alone">
      <div className="title"><h2>Compare returns</h2></div>
      <div className={styles.bar}>
        <form onSubmit={submit}>
          <label>Symbols, up to {MAX_COMPARED}<input className={styles.wide} value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} autoComplete="off" maxLength={100} /></label>
          <button type="submit" className={styles.primary}>Compare</button>
        </form>
        <Choice label="Range" options={SPANS} value={span} onChange={setSpan} />
      </div>
      <Panel state={state}>
        {(d) => {
          const name = (s: Comparison["series"][number]) => (s.isBenchmark ? "S&P 500" : s.symbol);
          const color = (s: Comparison["series"][number]) => (s.isBenchmark ? REFERENCE : SERIES[Math.max(0, symbols.indexOf(s.symbol)) % SERIES.length]);
          return (
            <>
              <LineChart dates={d.dates} label={`Returns of ${d.series.map(name).join(", ")}`} lines={d.series.map((s) => ({ name: name(s), color: color(s), values: s.returns }))} />
              {d.limitedBy && <p className="hint">Starts on {day(d.start)}, because {d.limitedBy} has no earlier prices.</p>}
              {d.missing.map((m) => <p key={m.symbol} className="error">{m.symbol} is missing: <span lang="de">{m.message}</span></p>)}
              <div className="scroll">
                <table className={styles.table}>
                  <thead><tr><th>Symbol</th><th className="right">Return</th><th className="right">vs S&P 500</th><th className="right">Per year</th><th className="right">Volatility</th><th className="right">Largest drop</th></tr></thead>
                  <tbody>
                    {d.series.map((s) => (
                      <tr key={s.symbol}>
                        <td><i className={styles.swatch} style={{ background: color(s) }} />{name(s)}</td>
                        <td className={`n right ${tone(s.totalReturn)}`}>{rate(s.totalReturn, true)}</td>
                        <td className={`n right ${tone(s.excessReturn)}`}>{rate(s.excessReturn, true)}</td>
                        <td className="n right">{rate(s.annualizedReturn, true)}</td>
                        <td className="n right">{rate(s.volatility)}</td>
                        <td className="n right">{rate(s.maxDrawdown)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="hint">{day(d.start)} to {day(d.end)}, dividends included, also for the S&P 500. Yearly returns need at least one year.</p>
            </>
          );
        }}
      </Panel>
    </section>
  );
}
