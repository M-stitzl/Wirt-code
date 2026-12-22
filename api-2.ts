import { useEffect, useState } from "react";

/* Antwortformat: siehe contracts/fundamentals.AAPL.json und contracts/profile.AAPL.json */

export type Item = { value: number; tags: string[]; filed: string; url: string; derived: boolean };

export type Period = {
  fiscalYear: number | null;
  fiscalQuarter: number | null;
  periodEnd: string;
  items: Record<string, Item | null>;
  ratios: Record<string, number | null>;
};

export type Fundamentals = { currency: string; periods: Period[] };

export type Market = {
  price: number;
  change: number | null;
  changePercent: number | null;
  marketCap: number | null;
  peTTM: number | null;
  priceToBook: number | null;
  beta: number | null;
  dividendYieldPercent: number | null;
  high52Week: number | null;
  low52Week: number | null;
  asOf: string;
};

export type Profile = {
  name: string;
  exchange: string | null;
  industry: string | null;
  fiscalYearEnd: string | null;
  sharesOutstanding: { value: number; date: string; url: string } | null;
  recentFilings: { form: string; filed: string; url: string }[];
  market: Market | null;
};

type Envelope<T> = { data: T; source: string; asOf: string };

export type Result<T> =
  | { status: "loading" }
  | { status: "offline" } // kein Backend erreichbar: Beispieldaten zeigen
  | { status: "failed"; message: string }
  | { status: "ready"; data: T; asOf: string };

const FRESH_MS = 60_000;
const requests = new Map<string, { at: number; result: Promise<Result<unknown>> }>();

/** Ohne eigene Adresse nur lokal: Eine öffentliche Seite soll nie den Rechner der Besucher anfragen. */
export function apiBase(): string | null {
  const configured = process.env.NEXT_PUBLIC_API_URL;
  if (configured) return configured.replace(/\/$/, "");
  return ["localhost", "127.0.0.1"].includes(window.location.hostname) ? "http://127.0.0.1:8000" : null;
}

async function load(path: string): Promise<Result<unknown>> {
  const base = apiBase();
  if (!base) return { status: "offline" };
  let response: Response;
  try {
    response = await fetch(base + path, { signal: AbortSignal.timeout(30_000) });
  } catch (error) {
    if (error instanceof DOMException && error.name === "TimeoutError") {
      return { status: "failed", message: "The backend did not answer in time." };
    }
    return { status: "offline" };
  }
  const body = await response.json().catch(() => null);
  if (!response.ok || !body?.data) {
    const detail = typeof body?.detail === "string" ? body.detail : `HTTP ${response.status}`;
    return { status: "failed", message: detail };
  }
  const { data, asOf } = body as Envelope<unknown>;
  return { status: "ready", data, asOf };
}

function request(path: string): Promise<Result<unknown>> {
  const known = requests.get(path);
  if (known && Date.now() - known.at < FRESH_MS) return known.result;
  const result = load(path);
  requests.set(path, { at: Date.now(), result });
  // Nur Erfolge merken, damit ein gerade gestartetes Backend sofort gefunden wird.
  void result.then(({ status }) => {
    if (status !== "ready") requests.delete(path);
  });
  return result;
}

function useApi<T>(path: string): Result<T> {
  const [answer, setAnswer] = useState<{ path: string; result: Result<T> } | null>(null);
  useEffect(() => {
    let current = true;
    void request(path).then((result) => {
      if (current) setAnswer({ path, result: result as Result<T> });
    });
    return () => {
      current = false;
    };
  }, [path]);
  // Antworten zum vorigen Symbol nie unter dem neuen anzeigen.
  return answer?.path === path ? answer.result : { status: "loading" };
}

export const useFundamentals = (symbol: string, period: "annual" | "quarterly" = "annual") =>
  useApi<Fundamentals>(`/api/fundamentals/${encodeURIComponent(symbol)}?period=${period}`);

export const useProfile = (symbol: string) => useApi<Profile>(`/api/profile/${encodeURIComponent(symbol)}`);
