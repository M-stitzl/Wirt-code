import type { ReactNode } from "react";
import { number } from "@/lib/format";
import styles from "./analysis.module.css";

type Maybe = number | null | undefined;

/** Anteil (0.12) als 12.0%, auf Wunsch mit Vorzeichen. */
export const rate = (x: Maybe, signed = false, digits = 1) =>
  x == null ? "–" : `${x < 0 ? "-" : signed ? "+" : ""}${number(Math.abs(x) * 100, digits)}%`;

/** Nimmt auch das deutsche Komma an. undefined: leer, null: keine oder keine eindeutige Zahl. */
export function parseNumber(text: string): number | null | undefined {
  const clean = text.trim().replace(/%$/, "").trim();
  if (!clean) return undefined;
  if (!/^[+-]?(\d+([.,]\d*)?|[.,]\d+)$/.test(clean)) return null;
  // "1.000" und "1,000" können tausend oder eins heißen: lieber nachfragen als falsch rechnen.
  if (/^[+-]?[1-9]\d{0,2}[.,]\d{3}$/.test(clean)) return null;
  return Number(clean.replace(",", "."));
}

export function Choice<T extends string | number>({ label, options, value, onChange }: { label: string; options: readonly (readonly [T, string])[]; value: T; onChange: (value: T) => void }) {
  return (
    <div className="ranges" role="group" aria-label={label}>
      {options.map(([key, name]) => (
        <button key={key} type="button" className={key === value ? "on" : ""} aria-pressed={key === value} onClick={() => onChange(key)}>{name}</button>
      ))}
    </div>
  );
}

export const SPANS = [["1mo", "1M"], ["3mo", "3M"], ["6mo", "6M"], ["1y", "1Y"], ["2y", "2Y"], ["5y", "5Y"]] as const;

export const Heading = ({ children }: { children: ReactNode }) => <h3 className={styles.heading}>{children}</h3>;

/** Das Backend schreibt Hinweise auf Deutsch, der Rest der Oberfläche ist englisch. */
export function Notes({ items }: { items: string[] }) {
  if (!items.length) return null;
  return <ul className={styles.notes} lang="de">{items.map((text) => <li key={text}>{text}</li>)}</ul>;
}

export function Tiles({ items }: { items: { label: string; value: string; hint?: string }[] }) {
  return (
    <div className="facts">
      {items.map(({ label, value, hint }) => (
        <div key={label}><span>{label}</span><strong>{value}</strong>{hint && <small className={styles.small}>{hint}</small>}</div>
      ))}
    </div>
  );
}
