"use client";

import { useApi } from "@/lib/api";
import { day, number, tone } from "@/lib/format";
import type { Paper, Sector } from "@/lib/types";
import styles from "./analysis.module.css";
import { Panel } from "./panels";
import { Notes, rate, Tiles } from "./parts";

const STATUS = { waiting: "Not bought yet", running: "Running", finished: "Finished" };

/** Papierdepot: Was aus den jede Woche festgehaltenen Ranglisten wurde. */
export function PaperPanel({ sector }: { sector: Sector }) {
  const state = useApi<Paper>(`/api/paper?sector=${sector}`);
  return (
    <Panel state={state}>
      {({ rules, summary: s, snapshots, limitations, benchmarkSymbol }) => (
        <>
          <p>Each week the terminal records the ranking and buys the top {rules.top} on paper for {rules.holdDays} trading days, after costs. No real money is involved.</p>
          <div className={styles.warning} style={{ marginTop: 20 }}>
            <strong>{s.enough ? `${s.finished} finished weeks` : `Not enough data yet: ${s.finished} of ${rules.minFinished} weeks finished`}</strong>
            <Notes items={limitations} />
          </div>
          {s.enough && (
            <Tiles items={[
              { label: "Average lead on the whole list", value: rate(s.averageExcessVsWholeList, true) },
              { label: `Average lead on ${benchmarkSymbol}`, value: rate(s.averageExcessVsBenchmark, true) },
              { label: `Weeks ahead of ${benchmarkSymbol}`, value: rate(s.shareAheadOfBenchmark, false, 0) },
              { label: "Rank against return", value: number(s.averageRankCorrelation), hint: "from -1 to 1, above 0 is good" },
            ]} />
          )}
          {snapshots.length ? (
            <div className="scroll">
              <table className={styles.table}>
                <thead><tr><th>Week of</th><th>Status</th><th className="right">Top {rules.top}</th><th className="right">Whole list</th><th className="right">{benchmarkSymbol}</th><th className="right">Rank vs return</th><th>Bought</th></tr></thead>
                <tbody>
                  {snapshots.map((w) => (
                    <tr key={w.week}>
                      <td>{day(w.week)}</td>
                      <td>{STATUS[w.status]}{w.status === "running" && <small className={styles.small}>day {w.daysHeld} of {rules.holdDays}</small>}</td>
                      {[w.top, w.wholeList, w.benchmark].map((v, i) => <td key={i} className={`n right ${tone(v)}`}>{rate(v, true)}</td>)}
                      <td className="n right">{number(w.rankCorrelation)}</td>
                      <td>{w.picks.map((p) => p.symbol).join(", ")}{w.withoutPrices.length > 0 && <small className={styles.small}>no prices: {w.withoutPrices.join(", ")}</small>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="mute">Nothing recorded yet. The first ranking is saved about a minute after the terminal starts.</p>
          )}
        </>
      )}
    </Panel>
  );
}
