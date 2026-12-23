"use client";

import { useState } from "react";
import { useApi } from "@/lib/api";
import { day, number, tone } from "@/lib/format";
import type { Backtest, Sector } from "@/lib/types";
import styles from "./analysis.module.css";
import { LineChart, REFERENCE, SERIES } from "./line-chart";
import { Panel } from "./panels";
import { Heading, Notes, rate } from "./parts";

const CHECKS: Record<string, string> = {
  // Der Vergleich mit der ganzen Liste zählt mehr, deshalb zuerst.
  beatsEqualWeight: "Beats holding the whole list",
  beatsEqualWeightSignificantly: "Lead on the list is probably not luck",
  beatsBenchmark: "Beats the sector ETF",
  beatsBenchmarkSignificantly: "Lead on the ETF is probably not luck",
  worksInBothHalves: "Works in both halves of the period",
  worksForAllLookbacks: "Works for 3, 6, 9 and 12 months lookback",
};

const range = (from: number, to: number) => Array.from({ length: to - from + 1 }, (_, i) => from + i);
const FIELDS = [
  { key: "lookback", label: "Lookback, months", options: range(1, 12) },
  { key: "top", label: "Stocks held", options: range(2, 8) },
  { key: "hold", label: "Holding, months", options: range(1, 6) },
  { key: "costBps", label: "Cost per trade", options: [0, 5, 10, 20, 50, 100] },
] as const;
const START = { lookback: 6, top: 5, hold: 2, costBps: 10 };

export function BacktestPanel({ sector }: { sector: Sector }) {
  const [settings, setSettings] = useState(START);
  const state = useApi<Backtest>(`/api/backtest/momentum?sector=${sector}&${Object.entries(settings).map(([k, v]) => `${k}=${v}`).join("&")}`);
  return (
    <>
      <p className={styles.intro}>Rule: each month, buy the stocks that rose most over the lookback and hold them. Only this rule is tested, not the whole ranking.</p>
      <div className={styles.bar}>
        {FIELDS.map(({ key, label, options }) => (
          <label key={key}>{label}
            <select value={settings[key]} onChange={(e) => setSettings((s) => ({ ...s, [key]: Number(e.target.value) }))}>
              {options.map((o) => <option key={o} value={o}>{key === "costBps" ? `${number(o / 100)}%` : o}</option>)}
            </select>
          </label>
        ))}
      </div>
      <Panel state={state}>{(d) => <Result data={d} />}</Panel>
    </>
  );
}

function Result({ data: d }: { data: Backtest }) {
  const order = Object.keys(CHECKS);
  const checks = Object.entries(d.checks).sort(([a], [b]) => order.indexOf(a) - order.indexOf(b));
  const passed = checks.filter(([, ok]) => ok).length;
  const lines = [["Rule", SERIES[0], d.series.strategy], ["Whole list", SERIES[1], d.series.equalWeight], [d.benchmarkSymbol, REFERENCE, d.series.benchmark]] as const;
  const rows = [["Rule", d.strategy], ["Whole list, equal weights", d.equalWeight], [`${d.benchmarkSymbol}, sector ETF`, d.benchmark]] as const;
  const gap = (v: number) => <td className={`n right ${tone(v)}`}>{rate(v, true)}</td>;
  return (
    <>
      <div className={styles.warning}>
        <strong>{d.approved ? "All checks passed" : `Not proven: ${passed} of ${checks.length} checks passed`}</strong>
        <ul className={styles.checks}>
          {checks.map(([key, ok]) => <li key={key}><b className={ok ? "up" : "down"}>{ok ? "Yes" : "No"}</b><span>{CHECKS[key] ?? key}</span></li>)}
        </ul>
      </div>
      <LineChart dates={d.series.dates} label="Return of the rule, the whole list and the sector ETF" lines={lines.map(([name, color, values]) => ({ name, color, values: values.map((v) => v - 1) }))} />
      <div className="scroll">
        <table className={styles.table}>
          <thead><tr><th /><th className="right">Per year</th><th className="right">Total</th><th className="right">Volatility</th><th className="right">Largest drop</th></tr></thead>
          <tbody>
            {rows.map(([label, s]) => (
              <tr key={label}><td>{label}</td>{gap(s.annualizedReturn)}{gap(s.totalReturn)}<td className="n right">{rate(s.volatility)}</td><td className="n right">{rate(s.maxDrawdown)}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="hint">{day(d.start)} to {day(d.end)}, {d.months} months, after costs. The rule replaces {rate(d.strategy.turnoverPerYear, false, 0)} of the portfolio per year.</p>
      <Heading>How sure is the lead?</Heading>
      <div className="scroll">
        <table className={styles.table}>
          <thead><tr><th>Rule against</th><th className="right">Lead per year</th><th className="right">Months ahead</th><th className="right">t-value</th><th>Verdict</th></tr></thead>
          <tbody>
            {([["Whole list", d.vsEqualWeight], [d.benchmarkSymbol, d.vsBenchmark]] as const).map(([label, v]) => (
              <tr key={label}><td>{label}</td>{gap(v.annualizedExcess)}<td className="n right">{rate(v.monthsAhead, false, 0)}</td><td className="n right">{number(v.tStat)}</td><td>{v.significant ? "Probably not luck" : "Could be luck"}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="hint">The whole list is the fairer comparison: it was picked today and already contains known winners. A t-value of 2 or more counts as reliable.</p>
      <Heading>Lead per year in parts of the period and with other lookbacks</Heading>
      <div className="scroll">
        <table className={styles.table}>
          <thead><tr><th /><th className="right">vs whole list</th><th className="right">vs {d.benchmarkSymbol}</th></tr></thead>
          <tbody>
            {d.halves.map((h) => <tr key={h.start}><td>{day(h.start)} to {day(h.end)}</td>{gap(h.excessVsEqualWeight)}{gap(h.excessVsBenchmark)}</tr>)}
            {d.lookbacks.map((l) => <tr key={l.lookbackMonths}><td>{l.lookbackMonths} months lookback</td>{gap(l.excessVsEqualWeight)}{gap(l.excessVsBenchmark)}</tr>)}
          </tbody>
        </table>
      </div>
      <Heading>What the rule would hold today</Heading>
      <p className="hint">{d.approved ? "Past results are not a forecast." : "The rule is not proven. Do not read this as a buy list."}</p>
      <div className="scroll">
        <table className={styles.table}>
          <thead><tr><th>Symbol</th><th className="right">Return over the lookback</th><th>Held</th></tr></thead>
          <tbody>{d.ranking.map((r) => <tr key={r.symbol}><td>{r.symbol}</td>{gap(r.momentum)}<td>{r.selected ? "Yes" : <span className="mute">No</span>}</td></tr>)}</tbody>
        </table>
      </div>
      <Heading>Limits of this test</Heading>
      <Notes items={d.limitations} />
      {d.missing.length > 0 && <p className="error">No prices for {d.missing.join(", ")}.</p>}
    </>
  );
}
