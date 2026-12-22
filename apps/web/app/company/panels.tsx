"use client";

import { useState } from "react";
import type { ReactNode } from "react";
import { useFundamentals, useProfile } from "./api";
import type { Item, Period, Result } from "./api";
import { MISSING, day, decimal, moment, money, percent, price, signedPercent, tone } from "./format";
import styles from "./company.module.css";

/** Gemeinsame Zustände: Beispieldaten nur ohne Backend, sonst nie anstelle echter Zahlen. */
function pending(result: Result<unknown>, sample: ReactNode): ReactNode {
  if (result.status === "loading") return <p className="mute" role="status">Loading…</p>;
  if (result.status === "failed") return <p className="error" role="alert">{result.message}</p>;
  return (
    <>
      {sample}
      <p className="hint">Sample figures: backend not reachable.</p>
    </>
  );
}

function Figure({ item, children }: { item: Item | null | undefined; children: string }) {
  if (!item) return <>{MISSING}</>;
  const origin = `${item.derived ? "Calculated from" : "Reported as"} ${item.tags.join(", ")}, filed ${day(item.filed)}`;
  return (
    <a className={styles.figure} href={item.url} target="_blank" rel="noreferrer" title={origin}>
      {children}{item.derived && <sup>*</sup>}
    </a>
  );
}

const label = ({ fiscalYear, fiscalQuarter, periodEnd }: Period) =>
  fiscalYear === null ? day(periodEnd) : fiscalQuarter ? `Q${fiscalQuarter} ${fiscalYear}` : `FY ${fiscalYear}`;

/* ---------- FA ---------- */

type Row = { name: string; item?: string; ratio?: string; format?: "money" | "perShare" | "growth" | "percent" | "times" };

const ROWS: Row[] = [
  { name: "Revenue", item: "revenue" },
  { name: "Growth YoY", ratio: "revenueGrowth", format: "growth" },
  { name: "Gross profit", item: "grossProfit" },
  { name: "Gross margin", ratio: "grossMargin" },
  { name: "Operating income", item: "operatingIncome" },
  { name: "Operating margin", ratio: "operatingMargin" },
  { name: "Net income", item: "netIncome" },
  { name: "Net margin", ratio: "netMargin" },
  { name: "EPS, diluted", item: "epsDiluted", format: "perShare" },
  { name: "Growth YoY", ratio: "epsGrowth", format: "growth" },
  { name: "Operating cash flow", item: "operatingCashFlow" },
  { name: "Capital expenditure", item: "capitalExpenditure" },
  { name: "Free cash flow", item: "freeCashFlow" },
  { name: "Cash", item: "cash" },
  { name: "Total debt", item: "totalDebt" },
  { name: "Equity", item: "equity" },
  { name: "Return on equity", ratio: "returnOnEquity" },
  { name: "Debt to equity", ratio: "debtToEquity", format: "times" },
  { name: "Current ratio", ratio: "currentRatio", format: "times" },
];

function Cell({ row, period, currency }: { row: Row; period: Period; currency: string }) {
  if (row.item) {
    const item = period.items[row.item];
    const text = row.format === "perShare" ? price(item?.value, currency) : money(item?.value, currency);
    return <td className="n right"><Figure item={item}>{text}</Figure></td>;
  }
  const value = period.ratios[row.ratio ?? ""];
  if (value == null) return <td className="n right mute">{MISSING}</td>;
  if (row.format === "growth") return <td className={`n right ${tone(value)}`}>{signedPercent(value)}</td>;
  return <td className="n right mute">{row.format === "times" ? decimal(value) : percent(value)}</td>;
}

export function FundamentalsPanel({ symbol, sample }: { symbol: string; sample: ReactNode }) {
  const [period, setPeriod] = useState<"annual" | "quarterly">("annual");
  const result = useFundamentals(symbol, period);
  return (
    <>
      <div className={`ranges ${styles.switch}`}>
        {(["annual", "quarterly"] as const).map((p) => (
          <button key={p} type="button" className={p === period ? "on" : ""} aria-pressed={p === period} onClick={() => setPeriod(p)}>
            {p === "annual" ? "Annual" : "Quarterly"}
          </button>
        ))}
      </div>
      {result.status !== "ready" ? pending(result, sample) : (
        <>
          <div className="scroll">
            <table className={styles.statement}>
              <thead>
                <tr>
                  <th>{result.data.currency}</th>
                  {result.data.periods.map((p) => <th key={p.periodEnd} className="right" title={`Period ended ${day(p.periodEnd)}`}>{label(p)}</th>)}
                </tr>
              </thead>
              <tbody>
                {ROWS.map((row) => (
                  <tr key={row.item ?? row.ratio}>
                    <td className={row.item ? "" : styles.sub}>{row.name}</td>
                    {result.data.periods.map((p) => <Cell key={p.periodEnd} row={row} period={p} currency={result.data.currency} />)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="hint">
            Each figure links to its SEC filing. * calculated by us. {MISSING} not reported or ambiguous. Per-share
            figures are split-adjusted. Growth compares values from the same filing.
          </p>
        </>
      )}
    </>
  );
}

/** Kurzfassung des letzten Geschäftsjahres. */
export function KeyFigures({ symbol, sample }: { symbol: string; sample: ReactNode }) {
  const result = useFundamentals(symbol);
  if (result.status !== "ready") return pending(result, sample);
  const { currency, periods: [latest] } = result.data;
  const { items, ratios } = latest;
  const rows: [string, ReactNode, number | null][] = [
    ["Revenue", <Figure key="r" item={items.revenue}>{money(items.revenue?.value, currency)}</Figure>, ratios.revenueGrowth],
    ["EPS, diluted", <Figure key="e" item={items.epsDiluted}>{price(items.epsDiluted?.value, currency)}</Figure>, ratios.epsGrowth],
    ["Operating margin", percent(ratios.operatingMargin), null],
    ["Free cash flow", <Figure key="f" item={items.freeCashFlow}>{money(items.freeCashFlow?.value, currency)}</Figure>, null],
  ];
  return (
    <>
      <table>
        <tbody>
          {rows.map(([name, value, growth]) => (
            <tr key={name}>
              <td>{name}</td>
              <td className="n">{value}</td>
              <td className={`n right ${growth == null ? "mute" : tone(growth)}`}>{growth == null ? "" : signedPercent(growth)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="hint">{label(latest)}, ended {day(latest.periodEnd)}. Source: SEC EDGAR, retrieved {moment(result.asOf)}.</p>
    </>
  );
}

/* ---------- DES ---------- */

export function ProfilePanel({ symbol, sample }: { symbol: string; sample: ReactNode }) {
  const result = useProfile(symbol);
  if (result.status !== "ready") return pending(result, sample);
  const { data } = result;
  const { market } = data;
  const company: [string, string][] = [
    ["Industry", data.industry ?? MISSING],
    ["Exchange", data.exchange ?? MISSING],
    ["Fiscal year end", data.fiscalYearEnd ? day(`2000-${data.fiscalYearEnd}`).replace(", 2000", "") : MISSING],
    ["Shares outstanding", data.sharesOutstanding ? money(data.sharesOutstanding.value, "USD", 2).replace("$", "") : MISSING],
  ];
  const trading: [string, string][] = market
    ? [
        ["Market cap", money(market.marketCap, "USD", 2)],
        ["P/E (TTM)", decimal(market.peTTM, 1)],
        ["Price to book", decimal(market.priceToBook, 1)],
        ["Beta", decimal(market.beta)],
        ["Dividend yield", market.dividendYieldPercent == null ? MISSING : `${decimal(market.dividendYieldPercent)}%`],
        ["52-week high", price(market.high52Week, "USD")],
        ["52-week low", price(market.low52Week, "USD")],
      ]
    : [];
  return (
    <>
      <div className="facts">
        {[...company, ...trading].map(([name, value]) => <div key={name}><span>{name}</span><strong>{value}</strong></div>)}
      </div>
      <h3 className={styles.heading}>Recent filings</h3>
      <ul className={styles.filings}>
        {data.recentFilings.map(({ form, filed, url }) => (
          <li key={url}><a href={url} target="_blank" rel="noreferrer"><b>{form}</b> {day(filed)}</a></li>
        ))}
      </ul>
      <p className="hint">
        Company data: SEC EDGAR, retrieved {moment(result.asOf)}.{" "}
        {market ? `Market data: Finnhub, ${moment(market.asOf)}.` : "Market data from Finnhub is currently unavailable."}
      </p>
    </>
  );
}

/* ---------- Kopfzeile für FA und DES ---------- */

/** Echter Kurs, wenn vorhanden. Beispielkurse stehen nie unmarkiert neben echten Zahlen. */
export function CompanyQuote({ symbol, sample }: { symbol: string; sample: ReactNode }) {
  const result = useProfile(symbol);
  if (result.status === "offline") return sample;
  const market = result.status === "ready" ? result.data.market : null;
  if (!market) return <span className="mute">{result.status === "loading" ? "Loading…" : "Price unavailable"}</span>;
  const { change, changePercent } = market;
  return (
    <>
      <strong>{price(market.price, "USD")}</strong>
      {change != null && changePercent != null && (
        <span className={tone(change)}>{signedPercent(changePercent / 100, 2)} ({change >= 0 ? "+" : "-"}{price(Math.abs(change), "USD")})</span>
      )}
    </>
  );
}

export function CompanySource({ symbol, sample }: { symbol: string; sample: ReactNode }) {
  const result = useProfile(symbol);
  if (result.status === "offline") return sample;
  const market = result.status === "ready" ? result.data.market : null;
  return <>Source: <b>SEC EDGAR</b>{market && <>, <b>Finnhub</b> <br />Price as of {moment(market.asOf)}</>}</>;
}
