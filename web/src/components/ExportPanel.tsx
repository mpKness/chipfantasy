import { useEffect, useState } from "react";
import { drive, DriveResult, DriveStatus } from "../api";
import { ago } from "../hooks";
import DriveFolder from "./DriveFolder";

const ACTION: Record<DriveResult["action"], string> = {
  created: "Added",
  updated: "Updated",
  skipped: "Skipped",
  failed: "Failed",
};

export default function ExportPanel({ onClose, goSettings }: { onClose: () => void; goSettings: () => void }) {
  const [status, setStatus] = useState<DriveStatus | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [format, setFormat] = useState<"csv" | "sheets">("csv");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [results, setResults] = useState<DriveResult[] | null>(null);

  useEffect(() => {
    drive
      .status()
      .then((s) => {
        setStatus(s);
        setFormat(s.format);
        setPicked(s.files.filter((f) => f.exists).map((f) => f.id));
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const available = status?.files.filter((f) => f.exists).map((f) => f.id) ?? [];
  const allPicked = available.length > 0 && available.every((id) => picked.includes(id));

  const doExport = async () => {
    setBusy(true);
    setError(null);
    setResults(null);
    try {
      const out = await drive.exportFiles(picked, format);
      setResults(out.results);
    } catch (e) {
      setError((e as Error).message);
      drive.status().then(setStatus).catch(() => {});
    } finally {
      setBusy(false);
    }
  };

  const ready = status?.configured && status.signed_in;
  return (
    <div className="overlay" onClick={busy ? undefined : onClose}>
      <div className="panel" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Export to Google Drive">
        <div className="panel-head">
          <h2>Export to Google Drive</h2>
          <button className="link" onClick={onClose} disabled={busy}>
            Close
          </button>
        </div>

        {!status && !error && <p className="muted">Loading…</p>}

        {status && !ready && (
          <div className="banner warn">
            {status.configured ? "Sign in with Google first." : "Google Drive isn't set up yet. It's a one-time, 5 minute setup."}{" "}
            <button className="link" onClick={goSettings}>
              Go to Settings
            </button>
          </div>
        )}

        {status && ready && (
          <>
            <DriveFolder status={status} onChange={setStatus} />

            <h3>Files</h3>
            <div className="picks">
              <label className="check">
                <input
                  type="checkbox"
                  checked={allPicked}
                  onChange={() => setPicked(allPicked ? [] : available)}
                  disabled={!available.length}
                />
                <b>All</b>
              </label>
              {status.files.map((f) => (
                <label key={f.id} className={`check ${f.exists ? "" : "muted"}`}>
                  <input type="checkbox" checked={picked.includes(f.id)} disabled={!f.exists} onChange={() => toggle(f.id)} />
                  {f.label}
                  <span className="muted small">{f.exists ? `updated ${ago(f.updated)}` : "no data yet"}</span>
                </label>
              ))}
            </div>

            <h3>Format</h3>
            <div className="picks">
              <label className="check">
                <input type="radio" name="fmt" checked={format === "csv"} onChange={() => setFormat("csv")} />
                CSV files <span className="muted small">(players.csv, …; open in Excel or Sheets)</span>
              </label>
              <label className="check">
                <input type="radio" name="fmt" checked={format === "sheets"} onChange={() => setFormat("sheets")} />
                Google Sheets <span className="muted small">(one sheet per file, viewable in the browser)</span>
              </label>
            </div>
            <p className="muted small">
              Files the app exported before are replaced in place, so links you've shared keep working.
            </p>

            <div className="row">
              <button className="primary" disabled={busy || !picked.length} onClick={doExport}>
                {busy ? "Uploading…" : `Export ${picked.length} file${picked.length === 1 ? "" : "s"}`}
              </button>
            </div>
          </>
        )}

        {error && <div className="banner warn">{error}</div>}

        {results && (
          <ul className="step-list">
            {results.map((r) => (
              <li key={r.dataset} className={`step step-${r.action === "failed" ? "failed" : r.action === "skipped" ? "skipped" : "done"}`}>
                <span className="icon">{r.action === "failed" ? "✕" : r.action === "skipped" ? "–" : "✓"}</span>
                {ACTION[r.action]}{" "}
                {r.link ? (
                  <a href={r.link} target="_blank" rel="noreferrer">
                    {r.name}
                  </a>
                ) : (
                  r.name
                )}
                {r.message && <span className="muted"> · {r.message}</span>}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
