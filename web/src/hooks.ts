import { createContext, createElement, ReactNode, useContext, useEffect, useState } from "react";
import { api, Row } from "./api";

// Bumped after each refresh so every tab re-reads its data.
export const DataVersion = createContext(0);
// The season picked in the header. null until the app knows which seasons there are, so tabs
// wait instead of loading one season and then another; "" in a copy published before seasons.
export const Season = createContext<string | null>(null);

export function DataScope({ version, season, children }: { version: number; season: string | null; children: ReactNode }) {
  return createElement(DataVersion.Provider, { value: version }, createElement(Season.Provider, { value: season }, children));
}

export function useDataset(name: string) {
  const version = useContext(DataVersion);
  const season = useContext(Season);
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    if (season === null) return;
    let live = true;
    setLoading(true);
    api
      .data(name, season || undefined)
      .then((r) => live && (setRows(r), setError(null)))
      .catch((e: Error) => live && (setRows(null), setError(e.message)))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [name, version, season]);
  return { rows, error, loading };
}

export const num = (v: unknown): number => (typeof v === "number" ? v : Number(v) || 0);
export const str = (v: unknown): string => (v === null || v === undefined ? "" : String(v));

export function fmt(v: unknown, digits = 1): string {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v !== "number") return String(v);
  return Number.isInteger(v) && digits === 0 ? String(v) : v.toFixed(digits);
}

export function signed(v: unknown, digits = 1): string {
  if (v === null || v === undefined || v === "") return "";
  const n = num(v);
  return (n > 0 ? "+" : "") + n.toFixed(digits);
}

export function uniq(rows: Row[], key: string): string[] {
  return [...new Set(rows.map((r) => str(r[key])).filter(Boolean))].sort((a, b) =>
    a.localeCompare(b, undefined, { numeric: true }),
  );
}

export function ago(ts: number | null | undefined): string {
  if (!ts) return "never";
  const s = Date.now() / 1000 - ts;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} hr ago`;
  return new Date(ts * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}
