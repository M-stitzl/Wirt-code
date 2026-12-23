"use client";

import { useState } from "react";
import type { FormEvent } from "react";
import { useApi } from "@/lib/api";
import { compact, day, money, number, tone } from "@/lib/format";
import type { Valuation } from "@/lib/types";
import styles from "./analysis.module.css";
import { Panel } from "./panels";
import { Heading, Notes, parseNumber, rate, Tiles } from "./parts";
import { PipelineForm } from "./pipeline";

const METHODS: Record<Valuation["footballField"][number]["method"], string> = {
  dcf: "DCF", pe: "P/E", evRevenue: "EV/Revenue", evEbitda: "EV/EBITDA", range52Week: "52-week range",
};

/** Grenzen wie im Backend, in Prozent. */
const FIELDS = [
  { key: "growth", label: "Revenue growth, years 1–5", min: -30, max: 60 },
  { key: "fcfMargin", label: "Free cash flow margin", min: 0.1, max: 80 },
  { key: "discountRate", label: "Discount rate", min: 3, max: 30 },
  { key: "terminalGrowth", label: "Growth after year 10", min: -5, max: 6 },
] as const;
const ORIGIN = { reported: "from filings", default: "our default", user: "your value" };

type Draft = Record<(typeof FIELDS)[number]["key"] | "netDebt" | "peers", string>;
const EMPTY: Draft = { growth: "", fcfMargin: "", discountRate: "", terminalGrowth: "", netDebt: "", peers: "" };

export function ValuationPanel({ symbol }: { symbol: string }) {
  const [draft, setDraft] = useState(EMPTY);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const state = useApi<Valuation>(`/api/valuation/${symbol}${query}`);
  const data = state.result?.data;

  function submit(event: FormEvent) {
    event.preventDefault();
    const wanted = new URLSearchParams();
    for (const { key, label, min, max } of FIELDS) {
      const value = parseNumber(draft[key]);
      if (value === undefined) continue;
      if (value === null || value < min || value > max) {
        setError(`${label}: enter a number from ${min} to ${max}.`);
        return;
      }
      wanted.set(key, String(Number((value / 100).toFixed(6))));
    }
    const debt = parseNumber(draft.netDebt);
    if (debt === null || Math.abs(debt ?? 0) > 1000) {
      setError("Net debt: enter billions of dollars, for example 14.5. Negative means more cash than debt.");
      return;
    }
    if (debt !== undefined) wanted.set("netDebt", String(Math.round(debt * 1e9)));
    if (draft.peers.trim()) wanted.set("peers", draft.peers.toUpperCase().split(/[\s,;]+/).filter(Boolean).join(","));
    setError("");
    setQuery(wanted.size ? `?${wanted}` : "");
  }

  function reset() {
    setDraft(EMPTY);
    setQuery("");
    setError("");
  }

  const set = (key: keyof Draft) => (e: { target: { value: string } }) => setDraft((d) => ({ ...d, [key]: e.target.value }));
  const debt = data?.inputs.netDebt;

  return (
    <>
      <div className={styles.split}>
        <div>
          <Panel state={state}>
            {(d) => (
              <>
                <Heading>Value per share</Heading>
                {d.footballField.length ? <FootballField data={d} /> : <p className="mute">No valuation method has enough data.</p>}
                {d.dcfUnavailable && <p className="hint">No DCF: <span lang="de">{d.dcfUnavailable}</span></p>}
                <Notes items={d.notes} />
              </>
            )}
          </Panel>
        </div>
        <form className={styles.form} onSubmit={submit} noValidate>
          <Heading>Assumptions</Heading>
          {FIELDS.map(({ key, label }) => {
            const used = data?.assumptions[key];
            return (
              <label key={key}>{label}
                <span className={styles.unit}>
                  <input inputMode="decimal" value={draft[key]} onChange={set(key)} placeholder={used?.value == null ? "" : number(used.value * 100, 1)} />%
                </span>
                {used && <small>{used.value == null ? "missing in filings" : ORIGIN[used.source]}</small>}
              </label>
            );
          })}
          <label>Net debt
            <span className={styles.unit}>
              <input inputMode="decimal" value={draft.netDebt} onChange={set("netDebt")} placeholder={debt ? number(debt.value / 1e9, 1) : ""} />$B
            </span>
            {data && <small>{!debt ? "missing in filings" : debt.source === "user" ? "your value" : `from filings${debt.debtAsOf ? `, ${day(debt.debtAsOf)}` : ""}`}</small>}
          </label>
          <label>Peers
            <input value={draft.peers} onChange={set("peers")} placeholder={data?.peers.map((p) => p.symbol).join(", ") ?? ""} spellCheck={false} maxLength={80} />
            <small>up to 8 US symbols</small>
          </label>
          {error && <p className="error" role="alert">{error}</p>}
          <div className={styles.actions}>
            <button type="submit" className={styles.primary}>Calculate</button>
            <button type="button" className={styles.secondary} onClick={reset}>Reset</button>
          </div>
        </form>
      </div>
      {data && <Details data={data} />}
      {data && /pharma|biolog/i.test(data.industry ?? "") && <PipelineForm symbol={symbol} />}
    </>
  );
}

function FootballField({ data }: { data: Valuation }) {
  const { footballField: rows, price } = data;
  const low = Math.min(price, ...rows.map((r) => r.low));
  const high = Math.max(price, ...rows.map((r) => r.high));
  const at = (v: number) => (high === low ? 50 : ((v - low) / (high - low)) * 100);
  return (
    <div className={styles.field}>
      <div className={styles.now}>
        <span /><div><b style={{ left: `${at(price)}%`, transform: `translateX(-${at(price)}%)` }}>Price {money(price)}</b></div><span />
      </div>
      {rows.map((r) => (
        <div key={r.method} className={styles.method} tabIndex={0}>
          <span>{METHODS[r.method]}</span>
          <div className={styles.track}>
            <i className={r.mid === null ? styles.range : undefined} style={{ left: `${at(r.low)}%`, width: `${at(r.high) - at(r.low)}%` }} />
            {r.mid !== null && <u style={{ left: `${at(r.mid)}%` }} />}
            <em style={{ left: `${at(price)}%` }} />
          </div>
          <span className="n right">
            {r.mid === null ? "–" : money(r.mid)}
            <small className={r.upside === null ? "mute" : tone(r.upside)}>{r.upside === null ? "for context" : rate(r.upside, true)}</small>
          </span>
          <p className={styles.more}>
            {money(r.low)} to {money(r.high)}
            {r.multiple && `. Peers trade at ${number(r.multiple.low, 1)}x to ${number(r.multiple.high, 1)}x, median ${number(r.multiple.mid, 1)}x (${r.peerCount} companies)`}
            {r.method === "dcf" && ". Spread over the sensitivity table below"}
          </p>
        </div>
      ))}
      <p className="hint">Bar: low to high. White mark: middle value. Amber line: current price.</p>
    </div>
  );
}

function Details({ data }: { data: Valuation }) {
  const { dcf, inputs, peers, price } = data;
  const amount = (sheet: { value: number } | null) => (sheet ? `$${compact(sheet.value)}` : "–");
  const period = (sheet: Valuation["inputs"]["revenue"]) => (sheet ? `${sheet.basis === "ttm" ? "last 4 quarters" : "fiscal year"} to ${day(sheet.periodEnd)}` : "not in filings");
  return (
    <>
      {dcf && (
        <>
          <Heading>Discounted cash flow</Heading>
          <Tiles items={[
            { label: "Value per share", value: money(dcf.perShare) },
            { label: "Growth priced in", value: rate(dcf.impliedGrowth), hint: "per year, years 1–5, at today's price" },
            { label: "Share of value after year 10", value: rate(dcf.terminalShare, false, 0) },
            { label: "Enterprise value", value: `$${compact(dcf.enterpriseValue)}` },
          ]} />
          <div className="scroll">
            <table className={styles.sensitivity}>
              <caption>Value per share by discount rate and growth</caption>
              <thead><tr><th scope="col">Discount rate</th>{dcf.sensitivity.growthRates.map((g) => <th key={g} scope="col" className="right">{rate(g)} growth</th>)}</tr></thead>
              <tbody>
                {dcf.sensitivity.discountRates.map((r, i) => (
                  <tr key={r}>
                    <th scope="row">{rate(r)}</th>
                    {dcf.sensitivity.perShare[i].map((v, j) => <td key={j} className={`n right ${tone(v - price)}`}>{money(v)} <small>{v >= price ? "above price" : "below price"}</small></td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <Heading>Inputs from filings</Heading>
      <Tiles items={[
        { label: "Revenue", value: amount(inputs.revenue), hint: period(inputs.revenue) },
        { label: "Net income", value: amount(inputs.netIncome), hint: period(inputs.netIncome) },
        { label: "Free cash flow", value: amount(inputs.freeCashFlow), hint: period(inputs.freeCashFlow) },
        { label: "Net debt", value: amount(inputs.netDebt), hint: "without leases" },
        { label: "Securities held", value: amount(inputs.securities), hint: "count in the DCF only" },
        { label: "Shares", value: inputs.shares ? compact(inputs.shares.value) : "–", hint: inputs.shares?.basis },
      ]} />
      {peers.length > 0 && (
        <>
          <Heading>Peers</Heading>
          <div className="scroll">
            <table>
              <thead><tr><th>Symbol</th><th className="right">P/E</th><th className="right">EV/Revenue</th><th className="right">EV/EBITDA</th></tr></thead>
              <tbody>{peers.map((p) => <tr key={p.symbol}><td>{p.symbol}</td>{[p.pe, p.evRevenue, p.evEbitda].map((v, i) => <td key={i} className="n right">{number(v, 1)}</td>)}</tr>)}</tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
