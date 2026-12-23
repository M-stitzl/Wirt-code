"use client";

import { useState } from "react";
import type { FormEvent } from "react";
import { useApi } from "@/lib/api";
import { day, money, number, tone } from "@/lib/format";
import type { Portfolio, Position, Span } from "@/lib/types";
import styles from "./analysis.module.css";
import { Icon } from "./icon";
import { LineChart, REFERENCE, SERIES } from "./line-chart";
import { Panel } from "./panels";
import { Choice, Heading, parseNumber, rate, SPANS, Tiles } from "./parts";

const MAX_POSITIONS = 20;

/** Ohne Exponenten: 1e-7 versteht das Backend nicht. */
const plain = (shares: number) => shares.toFixed(8).replace(/\.?0+$/, "");

export function PortfolioPanel({ positions, onChange, toSymbol, saved }: {
  positions: Position[];
  onChange: (positions: Position[]) => void;
  toSymbol: (text: string) => string | null;
  saved: boolean;
}) {
  const [name, setName] = useState("");
  const [amount, setAmount] = useState("");
  const [error, setError] = useState("");
  const [span, setSpan] = useState<Span>("1y");
  const query = positions.map((p) => `${p.symbol}:${plain(p.shares)}`).join(",");
  const state = useApi<Portfolio>(query ? `/api/portfolio?positions=${encodeURIComponent(query)}&range=${span}` : null, 300_000);
  const data = state.result?.data;

  function submit(event: FormEvent) {
    event.preventDefault();
    const symbol = toSymbol(name.trim().toUpperCase());
    const shares = parseNumber(amount);
    if (!symbol || (symbol.includes("/") && !symbol.endsWith("/USD"))) {
      setError("Enter a US stock or a crypto pair in dollars, for example AAPL or BTC/USD.");
      return;
    }
    if (!shares || shares < 1e-8 || shares > 1e9) {
      setError("Enter the number of shares without thousands separators, for example 1000 or 2.5.");
      return;
    }
    const known = positions.some((p) => p.symbol === symbol);
    if (!known && positions.length >= MAX_POSITIONS) {
      setError(`At most ${MAX_POSITIONS} positions.`);
      return;
    }
    setError("");
    setName("");
    setAmount("");
    const next = { symbol, shares: Number(plain(shares)) };
    onChange(known ? positions.map((p) => (p.symbol === symbol ? next : p)) : [...positions, next]);
  }

  return (
    <section className="panel alone">
      <div className="title"><h2>Portfolio</h2></div>
      <div className={styles.bar}>
        <form onSubmit={submit}>
          <label>Symbol<input value={name} onChange={(e) => setName(e.target.value)} placeholder="AAPL" spellCheck={false} autoComplete="off" maxLength={16} /></label>
          <label>Shares<input value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="10" inputMode="decimal" autoComplete="off" maxLength={20} /></label>
          <button type="submit" className={styles.primary}>{positions.some((p) => p.symbol === name.trim().toUpperCase()) ? "Update" : "Add"}</button>
        </form>
        {positions.length > 0 && <Choice label="Range" options={SPANS} value={span} onChange={setSpan} />}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {!positions.length && <p className="mute">No positions yet. Add a symbol and how many shares you hold.</p>}
      {positions.length > 0 && (
        <>
          <div className="scroll">
            <table className={styles.table}>
              <thead><tr><th>Symbol</th><th className="right">Shares</th><th className="right">Close</th><th className="right">Value</th><th className="right">Weight</th><th className="right">Return</th><th className="right">Contribution</th><th /></tr></thead>
              <tbody>
                {positions.map((p) => {
                  const row = data?.positions.find((x) => x.symbol === p.symbol);
                  return (
                    <tr key={p.symbol}>
                      <td>{p.symbol}</td>
                      <td className="n right">{p.shares.toLocaleString("en-US", { maximumFractionDigits: 8 })}</td>
                      <td className="n right">{money(row?.price)}</td>
                      <td className="n right">{money(row?.value)}</td>
                      <td className="n right">{rate(row?.weight)}</td>
                      <td className={`n right ${tone(row?.totalReturn)}`}>{rate(row?.totalReturn, true)}</td>
                      <td className={`n right ${tone(row?.contribution)}`}>{rate(row?.contribution, true)}</td>
                      <td className="right"><button type="button" className="remove" aria-label={`Remove ${p.symbol}`} onClick={() => onChange(positions.filter((x) => x.symbol !== p.symbol))}><Icon name="close" /></button></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <Panel state={state}>
            {({ performance, risk, ...d }) => (
              <>
                <Tiles items={[
                  { label: `Value on ${day(d.end)}`, value: money(d.value) },
                  { label: "Return if held all along", value: rate(performance.totalReturn, true), hint: `S&P 500: ${rate(performance.benchmarkReturn, true)}` },
                  { label: "Largest drop", value: rate(performance.maxDrawdown) },
                  { label: "Volatility per year", value: rate(risk.volatility) },
                  { label: "Beta to S&P 500", value: number(risk.beta) },
                  { label: "Loss on a bad day (95%)", value: money(risk.var95?.amount), hint: risk.var95 ? `${rate(risk.var95.percent)}. 19 of 20 days were better` : "needs about 5 months of prices" },
                  { label: "Loss on a very bad day (99%)", value: money(risk.var99?.amount), hint: risk.var99 ? `${rate(risk.var99.percent)}. 99 of 100 days were better` : "needs about a year of prices" },
                  { label: "Average of the worst 5% of days", value: money(risk.expectedShortfall95?.amount), hint: risk.expectedShortfall95 ? rate(risk.expectedShortfall95.percent) : undefined },
                ]} />
                <Heading>Your current shares over time</Heading>
                <LineChart dates={d.dates} label="Portfolio return against the S&P 500" lines={[
                  { name: "Portfolio", color: SERIES[0], values: d.returns },
                  ...(d.benchmarkReturns ? [{ name: "S&P 500", color: REFERENCE, values: d.benchmarkReturns }] : []),
                ]} />
                <p className="hint">
                  This is not your real return, because purchase dates are unknown. It shows how today&apos;s shares would have done from {day(d.start)} to {day(d.end)}, dividends included.
                  {d.limitedBy && ` It starts there because ${d.limitedBy} has no earlier prices.`}
                </p>
              </>
            )}
          </Panel>
        </>
      )}
      <p className="hint">{saved ? "Symbols and share counts are saved in Supabase, prices are not." : "Positions are lost when you reload the page."}</p>
    </section>
  );
}
