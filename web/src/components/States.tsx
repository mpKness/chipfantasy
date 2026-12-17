import { ReactNode } from "react";
import { VIEWER } from "../api";

export function Empty({ error, children }: { error?: string | null; children?: ReactNode }) {
  return (
    <div className="empty">
      <p>{children ?? "No data yet."}</p>
      {error && !error.startsWith("No data yet") && <p className="muted">{error}</p>}
      <p className="muted">
        {VIEWER ? "Check back after the next update." : "Use the Refresh league data button at the top to pull it from Yahoo."}
      </p>
    </div>
  );
}

export function Loading() {
  return <div className="empty muted">Loading…</div>;
}

export function Select({
  label, value, options, onChange, allLabel = "All",
}: {
  label: string;
  value: string;
  options: string[];
  onChange: (v: string) => void;
  allLabel?: string | null;
}) {
  return (
    <label className="select">
      <span>{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {allLabel !== null && <option value="">{allLabel}</option>}
        {options.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
    </label>
  );
}

export function Section({ title, note, children }: { title: string; note?: ReactNode; children: ReactNode }) {
  return (
    <section className="card">
      <div className="card-head">
        <h2>{title}</h2>
        {note && <div className="muted note">{note}</div>}
      </div>
      {children}
    </section>
  );
}

export function Badge({ kind, children }: { kind: string; children: ReactNode }) {
  return <span className={`badge badge-${kind}`}>{children}</span>;
}
