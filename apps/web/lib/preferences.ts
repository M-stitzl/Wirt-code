import { useEffect, useRef, useState } from "react";
import { apiBase } from "@/app/company/api";
import type { Zone } from "./format";
import type { Position, Range } from "./types";

export type Preferences = { watchlist: string[]; zone: Zone; range: Range; positions: Position[] };
export type Saving = { status: "loading" | "saved" | "failed"; message?: string };

const PATH = "/api/preferences";
const DELAY_MS = 500;

async function call(options?: RequestInit): Promise<Preferences | null> {
  const response = await fetch(apiBase() + PATH, { signal: AbortSignal.timeout(15_000), ...options });
  const body = await response.json().catch(() => null);
  if (response.ok && body) return body.data;
  throw new Error(typeof body?.detail === "string" ? body.detail : `HTTP ${response.status}`);
}

const reason = (error: unknown) => (error instanceof Error ? error.message : "Unknown error");

/** Lädt die gespeicherten Einstellungen, sobald das Backend da ist, und speichert jede Änderung. */
export function usePreferences(connected: boolean, current: Preferences, apply: (stored: Preferences) => void): Saving {
  const [saving, setSaving] = useState<Saving>({ status: "loading" });
  const stored = useRef<string | null>(null); // null: noch nicht geladen, dann nie speichern
  const queue = useRef(Promise.resolve());
  const latest = useRef({ current, apply });
  const text = JSON.stringify(current);

  useEffect(() => {
    latest.current = { current, apply };
  });

  useEffect(() => {
    if (!connected || stored.current !== null) return;
    let active = true;
    call().then(
      (found) => {
        if (!active) return;
        const { watchlist, zone, range, positions } = found ?? latest.current.current;
        stored.current = JSON.stringify({ watchlist, zone, range, positions });
        if (found) latest.current.apply(found);
        setSaving({ status: "saved" });
      },
      (error) => active && setSaving({ status: "failed", message: reason(error) }),
    );
    return () => {
      active = false;
    };
  }, [connected]);

  useEffect(() => {
    if (!connected || stored.current === null || stored.current === text) return;
    const timer = setTimeout(() => {
      stored.current = text;
      // Nacheinander, damit eine ältere Änderung nie die neuere überschreibt.
      queue.current = queue.current.then(async () => {
        try {
          await call({ method: "PUT", headers: { "Content-Type": "application/json" }, body: text, keepalive: true });
          setSaving({ status: "saved" });
        } catch (error) {
          if (stored.current === text) stored.current = ""; // nächste Änderung speichert wieder
          setSaving({ status: "failed", message: reason(error) });
        }
      });
    }, DELAY_MS);
    return () => clearTimeout(timer);
  }, [connected, text]);

  return saving;
}
