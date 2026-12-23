"use client";

import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { apiBase } from "@/app/company/api";
import { DEMO_SYMBOLS, demoGet, demoQuote } from "./demo";
import type { Envelope, Quote, Tick } from "./types";

const FRESH_MS = 50_000;
const RETRY_MS = 5_000;

/** status 0: Backend nicht erreichbar. */
export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

/** Berechnungen aus echten Meldungen und Kursen. Dafür gibt es bewusst keine Beispielwerte. */
const NEEDS_BACKEND = /^\/api\/(valuation|compare|portfolio|ideas|backtest|paper)\b/;

type Problem = { loc?: (string | number)[]; msg?: string };

/** Bei Status 422 ist `detail` eine Liste mit Feld und Grund. */
function reason(detail: unknown, status: number): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    return (detail as Problem[]).map(({ loc, msg }) => [loc?.slice(1).join(" "), msg].filter(Boolean).join(": ")).join(". ");
  }
  return `Request failed (HTTP ${status})`;
}

async function request(path: string, body?: unknown): Promise<Envelope<unknown>> {
  const base = apiBase();
  if (!base) {
    if (NEEDS_BACKEND.test(path)) throw new ApiError(404, "This view is calculated from real filings and prices, so it needs the backend. There is no sample version.");
    const answer = demoGet(path);
    if (!answer) throw new ApiError(404, `No sample data. Available: ${DEMO_SYMBOLS.join(", ")}`);
    return answer;
  }
  let response: Response;
  try {
    response = await fetch(base + path, {
      signal: AbortSignal.timeout(40_000),
      ...(body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "TimeoutError") {
      throw new ApiError(504, "The backend did not answer in time.");
    }
    throw new ApiError(0, `Backend not reachable at ${base}. Is it running?`);
  }
  const answer = await response.json().catch(() => null);
  if (response.ok && answer) return answer;
  throw new ApiError(response.status, reason(answer?.detail, response.status));
}

export const post = <T,>(path: string, body: unknown) => request(path, body) as Promise<Envelope<T>>;

const recent = new Map<string, { at: number; answer: Promise<Envelope<unknown>> }>();

/** Mehrere Panels brauchen dieselben Daten: gleiche Abfragen kurz zusammenfassen. */
function get(path: string): Promise<Envelope<unknown>> {
  const known = recent.get(path);
  if (known && Date.now() - known.at < FRESH_MS) return known.answer;
  const answer = request(path);
  recent.set(path, { at: Date.now(), answer });
  answer.catch(() => recent.delete(path));
  return answer;
}

export type Loaded<T> = { result?: Envelope<T>; error?: ApiError };

/** Lädt einen Pfad. `null` lädt nichts. Alte Daten bleiben bei einem Fehler samt Zeitstempel stehen. */
export function useApi<T>(path: string | null, refreshMs = 0): Loaded<T> {
  const [state, setState] = useState<Loaded<T> & { path: string | null }>({ path: null });

  useEffect(() => {
    if (path === null) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = () => {
      get(path).then(
        (answer) => {
          if (!active) return;
          setState({ path, result: answer as Envelope<T> });
          if (refreshMs) timer = setTimeout(load, refreshMs);
        },
        (error: ApiError) => {
          if (!active) return;
          setState((old) => ({ path, result: old.path === path ? old.result : undefined, error }));
          const wait = error.status === 0 ? RETRY_MS : refreshMs;
          if (wait) timer = setTimeout(load, wait);
        },
      );
    };
    load();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [path, refreshMs]);

  return state.path === path ? state : {};
}

export type Feed = { status: "demo" | "connecting" | "open" | "offline"; quotes: Record<string, Quote>; ticks: Record<string, Tick[]>; errors: Record<string, string> };

const noChange = () => () => {};

const MAX_TICKS = 1800;

/** Höchstens ein Kurs je Sekunde, damit die Liste auch bei regem Handel klein bleibt. */
function addTick(old: Feed["ticks"], symbol: string, { asOf, price }: Quote): Feed["ticks"] {
  const list = old[symbol] ?? [];
  const last = list[list.length - 1];
  if (last && Date.parse(asOf) < Date.parse(last.time)) return old;
  const kept = last && Date.parse(asOf) - Date.parse(last.time) < 1000 ? list.slice(0, -1) : list.slice(-MAX_TICKS);
  return { ...old, [symbol]: [...kept, { time: asOf, price }] };
}

/**
 * Live-Kurse über /ws/quotes, mit automatischem Neuverbinden.
 * `simulated`: Symbol, das ohne Backend erfundene Live-Kurse bekommt (nur für die Beispielansicht).
 */
export function useQuotes(symbols: string[], simulated: string | null): Feed {
  const [status, setStatus] = useState<Feed["status"]>("connecting");
  const demo = useSyncExternalStore(noChange, () => apiBase() === null, () => false);
  const [quotes, setQuotes] = useState<Feed["quotes"]>({});
  const [ticks, setTicks] = useState<Feed["ticks"]>({});
  const [errors, setErrors] = useState<Feed["errors"]>({});
  const socket = useRef<WebSocket | null>(null);
  const subscribed = useRef(new Set<string>());
  const key = [...new Set(symbols)].sort().join(",");
  const wanted = useMemo(() => new Set(key ? key.split(",") : []), [key]);
  const latest = useRef(wanted);

  /** Gleicht die Abos beim Backend mit den gewünschten Symbolen ab. */
  const sync = useRef(() => {
    const ws = socket.current;
    if (ws?.readyState !== WebSocket.OPEN) return;
    const subscribe = [...latest.current].filter((s) => !subscribed.current.has(s));
    const unsubscribe = [...subscribed.current].filter((s) => !latest.current.has(s));
    if (subscribe.length) ws.send(JSON.stringify({ subscribe }));
    if (unsubscribe.length) ws.send(JSON.stringify({ unsubscribe }));
    subscribed.current = new Set(latest.current);
  });

  useEffect(() => {
    latest.current = wanted;
    sync.current();
  }, [wanted]);

  useEffect(() => {
    const base = apiBase();
    if (!base) return;
    let active = true;
    let delay = 1000;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const connect = () => {
      const ws = new WebSocket(`${base.replace(/^http/, "ws")}/ws/quotes`);
      socket.current = ws;
      ws.onopen = () => {
        if (!active) return ws.close();
        delay = 1000;
        subscribed.current = new Set();
        setStatus("open");
        sync.current();
      };
      ws.onmessage = (event) => {
        if (!active) return;
        const message = JSON.parse(event.data);
        if (message.type === "error") {
          setErrors((old) => ({ ...old, [message.symbol]: message.message }));
        } else if (message.type === "quote") {
          setQuotes((old) => ({ ...old, [message.symbol]: message }));
          setTicks((old) => addTick(old, message.symbol, message));
          setErrors((old) => {
            if (!(message.symbol in old)) return old;
            const rest = { ...old };
            delete rest[message.symbol];
            return rest;
          });
        }
      };
      ws.onclose = () => {
        if (!active) return;
        setStatus("offline");
        timer = setTimeout(connect, delay);
        delay = Math.min(delay * 2, 15000);
      };
    };
    connect();
    return () => {
      active = false;
      clearTimeout(timer);
      if (socket.current?.readyState === WebSocket.OPEN) socket.current.close();
    };
  }, []);

  useEffect(() => {
    if (!demo || !simulated) return;
    const timer = setInterval(() => {
      const quote = demoQuote(simulated);
      if (!quote) return;
      setQuotes({ [simulated]: quote });
      setTicks((old) => addTick(old, simulated, quote));
    }, 1500);
    return () => clearInterval(timer);
  }, [demo, simulated]);

  return { status: demo ? "demo" : status, quotes: demo && !simulated ? {} : quotes, ticks, errors };
}
