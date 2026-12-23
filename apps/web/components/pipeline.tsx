"use client";

import { useState } from "react";
import type { FormEvent } from "react";
import { ApiError, post } from "@/lib/api";
import type { Loaded } from "@/lib/api";
import { dollars, money, tone } from "@/lib/format";
import type { Phase, Pipeline } from "@/lib/types";
import styles from "./analysis.module.css";
import { Panel } from "./panels";
import { Heading, Notes, parseNumber, rate, Tiles } from "./parts";

const PHASES: Record<Phase, string> = { phase1: "Phase 1", phase2: "Phase 2", phase3: "Phase 3", filed: "Filed", approved: "Approved" };

type Row = { id: number; name: string; phase: Phase; peakSales: string; launchYear: string; patentExpiry: string; probability: string; developmentCosts: string };
const blank = (id: number): Row => ({ id, name: "", phase: "phase3", peakSales: "", launchYear: "", patentExpiry: "", probability: "", developmentCosts: "" });

/** Bewertung je Wirkstoff. Umsatz und Zeitplan kennt keine freie Quelle, die gibt der Nutzer vor. */
export function PipelineForm({ symbol }: { symbol: string }) {
  const [rows, setRows] = useState([blank(0)]);
  const [overhead, setOverhead] = useState("");
  const [discount, setDiscount] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [state, setState] = useState<Loaded<Pipeline>>({});

  const change = (id: number, part: Partial<Row>) => setRows((all) => all.map((r) => (r.id === id ? { ...r, ...part } : r)));

  /** Gibt die Anfrage zurück oder den Grund, warum sie nicht vollständig ist. */
  function request(): object | string {
    const drugs = [];
    for (const [i, row] of rows.entries()) {
      const name = row.name.trim();
      const where = name || `Drug ${i + 1}`;
      const sales = parseNumber(row.peakSales);
      const chance = parseNumber(row.probability);
      const costs = parseNumber(row.developmentCosts);
      if (!name) return `${where}: enter a name.`;
      if (!sales || sales <= 0) return `${where}: enter peak sales in billions of dollars, for example 2.5.`;
      if (!/^\d{4}$/.test(row.launchYear) || !/^\d{4}$/.test(row.patentExpiry)) return `${where}: enter launch and patent expiry as years, for example 2028 and 2040.`;
      if (chance === null || (chance !== undefined && (chance < 0 || chance > 100))) return `${where}: the chance of approval goes from 0 to 100%.`;
      if (costs === null || (costs ?? 0) < 0) return `${where}: enter costs in billions of dollars, for example 0.8.`;
      drugs.push({
        name, phase: row.phase, peakSales: sales * 1e9, launchYear: Number(row.launchYear), patentExpiry: Number(row.patentExpiry),
        ...(chance === undefined ? {} : { probability: chance / 100 }),
        ...(costs === undefined ? {} : { developmentCosts: costs * 1e9 }),
      });
    }
    const shared = parseNumber(overhead);
    const percent = parseNumber(discount);
    if (shared === null || (shared ?? 0) < 0) return "Overhead: enter billions of dollars per year, for example 0.5.";
    if (percent === null || (percent !== undefined && (percent < 4 || percent > 30))) return "Discount rate: enter a number from 4 to 30.";
    return { drugs, ...(shared === undefined ? {} : { overheadPerYear: shared * 1e9 }), ...(percent === undefined ? {} : { discountRate: percent / 100 }) };
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const body = request();
    if (typeof body === "string") {
      setError(body);
      return;
    }
    setError("");
    setBusy(true);
    try {
      setState({ result: await post<Pipeline>(`/api/valuation/${symbol}/rnpv`, body) });
    } catch (problem) {
      setState({ error: problem instanceof ApiError ? problem : new ApiError(0, "Calculation failed.") });
    } finally {
      setBusy(false);
    }
  }

  const field = (row: Row, key: "name" | "peakSales" | "launchYear" | "patentExpiry" | "probability" | "developmentCosts", label: string, hint = "") => (
    <label>{label}<input value={row[key]} placeholder={hint} maxLength={60} inputMode={key === "name" ? undefined : "decimal"} onChange={(e) => change(row.id, { [key]: e.target.value })} /></label>
  );

  return (
    <section className={styles.pipeline}>
      <Heading>Drug pipeline (risk-adjusted value)</Heading>
      <p className="hint">Enter your own estimates. No free source knows them, and they are not saved.</p>
      <form onSubmit={submit} noValidate>
        {rows.map((row) => (
          <fieldset key={row.id} className={styles.drug}>
            {field(row, "name", "Drug")}
            <label>Phase
              <select value={row.phase} onChange={(e) => change(row.id, { phase: e.target.value as Phase })}>{(Object.keys(PHASES) as Phase[]).map((p) => <option key={p} value={p}>{PHASES[p]}</option>)}</select>
            </label>
            {field(row, "peakSales", "Peak sales, $B")}
            {field(row, "launchYear", "Launch year")}
            {field(row, "patentExpiry", "Patent expiry")}
            {field(row, "probability", "Approval chance, %", "average")}
            {field(row, "developmentCosts", "Costs to launch, $B", "0")}
            {rows.length > 1 && <button type="button" className={styles.link} aria-label={`Remove ${row.name || "drug"}`} onClick={() => setRows((all) => all.filter((r) => r.id !== row.id))}>Remove</button>}
          </fieldset>
        ))}
        <div className={styles.bar}>
          <label>Overhead per year, $B<input inputMode="decimal" value={overhead} placeholder="0" onChange={(e) => setOverhead(e.target.value)} /></label>
          <label>Discount rate, %<input inputMode="decimal" value={discount} placeholder="10" onChange={(e) => setDiscount(e.target.value)} /></label>
          <button type="submit" className={styles.primary} disabled={busy}>{busy ? "Calculating…" : "Calculate"}</button>
          {rows.length < 20 && <button type="button" className={styles.secondary} onClick={() => setRows((all) => [...all, blank(Math.max(...all.map((r) => r.id)) + 1)])}>Add drug</button>}
        </div>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      {(state.result || state.error) && (
        <Panel state={state}>
          {(d) => (
            <>
              <Tiles items={[
                { label: "Value per share", value: money(d.perShare), hint: `${rate(d.upside, true)} to the price of ${money(d.price)}` },
                { label: "Range", value: `${money(d.low)} to ${money(d.high)}`, hint: "discount rate ±2 points, peak sales ±20%" },
                { label: "Overhead", value: dollars(d.overheadValue), hint: "present value" },
                { label: "Cash lasts", value: d.cashRunway.years === null ? "–" : `${d.cashRunway.years} years`, hint: d.cashRunway.burnPerYear ? `burning ${dollars(d.cashRunway.burnPerYear)} per year` : "no cash burn reported" },
              ]} />
              <div className="scroll">
                <table>
                  <thead><tr><th>Drug</th><th className="right">Approval chance</th><th className="right">Value per share</th><th className="right">Stock if approved</th><th className="right">Stock if failed</th></tr></thead>
                  <tbody>
                    {d.drugs.map((drug) => (
                      <tr key={drug.name}>
                        <td>{drug.name}</td>
                        <td className="n right">{rate(drug.probability)}{drug.probabilitySource === "average" && <small className={styles.small}>average</small>}</td>
                        <td className={`n right ${tone(drug.rnpvPerShare)}`}>{money(drug.rnpvPerShare)}</td>
                        <td className="n right">{money(drug.sharePriceIfApproved)}</td>
                        <td className="n right">{money(drug.sharePriceIfFailed)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Notes items={d.notes} />
            </>
          )}
        </Panel>
      )}
    </section>
  );
}
