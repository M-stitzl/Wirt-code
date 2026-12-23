"use client";

import { useApi } from "@/lib/api";
import { day, money, number, tone } from "@/lib/format";
import type { Building, Idea, Ideas, Sector } from "@/lib/types";
import styles from "./analysis.module.css";
import { BacktestPanel } from "./backtest";
import { Panel } from "./panels";
import { PaperPanel } from "./paper";
import { Choice, Heading, Notes, rate } from "./parts";

const SECTORS = [["pharma", "Pharma"], ["defense", "Defense"], ["ai", "AI"]] as const;
const MODES = [["ranking", "Ranking"], ["backtest", "Backtest"], ["paper", "Track record"]] as const;
export type IdeaMode = (typeof MODES)[number][0];

const PARTS: Record<Building, string> = { valuation: "Valuation", momentum: "Momentum", earnings: "Earnings", catalyst: "Catalyst", risk: "Risk" };
const KEYS = Object.keys(PARTS) as Building[];

export function IdeasPanel({ sector, onSector, mode, onMode, onOpen }: {
  sector: Sector;
  onSector: (sector: Sector) => void;
  mode: IdeaMode;
  onMode: (mode: IdeaMode) => void;
  onOpen: (symbol: string) => void;
}) {
  return (
    <section className="panel alone">
      <div className="title"><h2>Ideas</h2></div>
      <div className={styles.bar}>
        <Choice label="Sector" options={SECTORS} value={sector} onChange={onSector} />
        <Choice label="View" options={MODES} value={mode} onChange={onMode} />
      </div>
      {mode === "ranking" && <Ranking sector={sector} onOpen={onOpen} />}
      {mode === "backtest" && <BacktestPanel sector={sector} />}
      {mode === "paper" && <PaperPanel sector={sector} />}
    </section>
  );
}

function Ranking({ sector, onOpen }: { sector: Sector; onOpen: (symbol: string) => void }) {
  const state = useApi<Ideas>(`/api/ideas?sector=${sector}`);
  return (
    <>
      {!state.result && !state.error && <p className="mute">Reading filings, prices and estimates for the whole sector. The first time takes about ten seconds.</p>}
      <Panel state={state}>
        {(d) => (
          <>
            <div className={styles.warning}>
              <strong>{d.approved ? "Ranking has passed its tests" : "Not proven. This is not a buy recommendation."}</strong>
              <Notes items={d.limitations} />
            </div>
            {d.missing.length > 0 && <p className="error">No prices for {d.missing.join(", ")}.</p>}
            <div className={styles.ideas}>
              {d.ideas.map((idea, i) => <IdeaRow key={idea.symbol} idea={idea} weights={d.weights} open={i === 0} onOpen={onOpen} />)}
            </div>
            <p className="hint">Every score is a rank from 0 to 100 within this list, compared with {d.benchmarkSymbol} for momentum. It is not a forecast.</p>
          </>
        )}
      </Panel>
    </>
  );
}

function IdeaRow({ idea, weights, open, onOpen }: { idea: Idea; weights: Ideas["weights"]; open: boolean; onOpen: (symbol: string) => void }) {
  const { scenarios: cases } = idea;
  return (
    <details open={open}>
      <summary>
        <span className="n mute">{idea.rank ?? "–"}</span>
        <b>{idea.symbol}</b>
        <span className={styles.company}>{idea.name}</span>
        <span className="n">{money(idea.price)}</span>
        <span className="n"><strong>{number(idea.score, 0)}</strong><small className="mute"> / 100</small></span>
      </summary>
      <div className={styles.idea}>
        <div>
          {KEYS.map((key) => (
            <div key={key} className={styles.score}>
              <span>{PARTS[key]} <small className="mute">{rate(weights[key], false, 0)}</small></span>
              <div><i style={{ width: `${idea.scores[key] ?? 0}%` }} /></div>
              <span className="n right">{number(idea.scores[key], 0)}</span>
            </div>
          ))}
          {idea.coverage < 1 && <p className="hint">Data covers {rate(idea.coverage, false, 0)} of the weights.</p>}
        </div>
        <div className={styles.sides}>
          <div><Heading>For</Heading>{idea.reasons.length ? <Notes items={idea.reasons} /> : <p className="mute">The rules found nothing in its favor.</p>}</div>
          <div><Heading>Against</Heading>{idea.counterarguments.length ? <Notes items={idea.counterarguments} /> : <p className="mute">The rules found nothing. That does not mean there is no risk.</p>}</div>
        </div>
        <div>
          <Heading>Long-term value</Heading>
          {cases ? (
            <table>
              <tbody>
                {([["Bad case", cases.bad], ["Base case", cases.base], ["Good case", cases.good]] as const).map(([label, c]) => (
                  <tr key={label}><td>{label}</td><td className="n right">{money(c.value)}</td><td className={`n right ${tone(c.return)}`}>{rate(c.return, true, 0)}</td></tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="mute" lang="de">{idea.valuationUnavailable ?? "–"}</p>
          )}
          {cases?.breakEvenProbability != null && <p className="hint">Breaks even if the good case is at least {rate(cases.breakEvenProbability, false, 0)} likely. We do not estimate how likely it is.</p>}
        </div>
        <div>
          <Heading>What to watch</Heading>
          <p>{idea.catalyst ? `Earnings on ${day(idea.catalyst.date)}, ${idea.catalyst.confirmed ? "confirmed" : "date estimated"}.` : "No known date in the next eight weeks."}</p>
          <Notes items={idea.refutedBy.map((r) => r.text)} />
          <button type="button" className={styles.link} onClick={() => onOpen(idea.symbol)}>Open {idea.symbol} valuation</button>
        </div>
      </div>
    </details>
  );
}
