import { useEffect, useRef, useState } from "react";
import { api, RefreshSnapshot, Status } from "../api";

const ICON: Record<string, string> = {
  waiting: "○", running: "◐", done: "✓", warning: "!", failed: "✕", skipped: "–", cancelled: "–",
};

interface Props {
  status: Status;
  /** The season picked in the header: the one this refresh pulls. */
  season: string;
  onClose: () => void;
  onFinished: () => void;
  goSettings: () => void;
}

export default function RefreshPanel({ status, season, onClose, onFinished, goSettings }: Props) {
  const [snap, setSnap] = useState<RefreshSnapshot>(status.refresh);
  const [log, setLog] = useState<string[]>([]);
  const [picked, setPicked] = useState<string[]>(status.steps.map((s) => s.id));
  const [error, setError] = useState<string | null>(null);
  const logRef = useRef<HTMLPreElement>(null);
  const since = useRef(0);
  const wasRunning = useRef(status.refresh.state === "running");
  const running = snap.state === "running";

  // Poll while a refresh runs (also picks up one already running when the panel opens).
  useEffect(() => {
    let timer: number;
    let live = true;
    const tick = async () => {
      try {
        const s = await api.refresh(since.current);
        if (!live) return;
        if (since.current > s.log_total) since.current = 0; // a new run started
        setLog((l) => (since.current === 0 ? s.log : [...l, ...s.log]));
        since.current = s.log_total;
        if (wasRunning.current && s.state !== "running") onFinished();
        wasRunning.current = s.state === "running";
        setSnap(s);
        if (s.state === "running") timer = window.setTimeout(tick, 1000);
      } catch (e) {
        if (live) setError((e as Error).message);
      }
    };
    tick();
    return () => {
      live = false;
      clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [snap.started]);

  useEffect(() => {
    logRef.current?.scrollTo(0, logRef.current.scrollHeight);
  }, [log]);

  const start = async () => {
    setError(null);
    try {
      since.current = 0;
      setLog([]);
      const s = await api.startRefresh(picked, season);
      wasRunning.current = true;
      setSnap(s);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));

  return (
    <div className="overlay" onClick={running ? undefined : onClose}>
      <div className="panel" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Refresh league data">
        <div className="panel-head">
          <h2>Refresh {running && snap.season ? snap.season : season} league data</h2>
          <button className="link" onClick={onClose}>
            {running ? "Hide (keeps running)" : "Close"}
          </button>
        </div>

        {!status.cookie.set && (
          <div className="banner warn">
            No Yahoo cookie saved yet.{" "}
            <button className="link" onClick={goSettings}>
              Add it in Settings
            </button>
          </div>
        )}

        {running || snap.steps.length ? (
          <ul className="step-list">
            {snap.steps.map((s) => (
              <li key={s.id} className={`step step-${s.state}`}>
                <span className="icon">{ICON[s.state]}</span>
                {s.label}
                {s.seconds !== null && <span className="muted"> · {s.seconds}s</span>}
              </li>
            ))}
          </ul>
        ) : null}

        {!running && (
          <>
            <p className="muted">
              Pick what to pull for the {season} season (change it with the season picker at the top). The whole season
              takes a few minutes because each week is several Yahoo pages.
            </p>
            <div className="picks">
              {status.steps.map((s) => (
                <label key={s.id} className="check">
                  <input type="checkbox" checked={picked.includes(s.id)} onChange={() => toggle(s.id)} />
                  {s.label}
                </label>
              ))}
            </div>
          </>
        )}

        {snap.message && !running && (
          <div className={`banner ${snap.state === "done" ? "ok" : "warn"}`}>
            {snap.message}
            {snap.state === "login" && (
              <>
                {" "}
                <button className="link" onClick={goSettings}>
                  Go to Settings
                </button>
              </>
            )}
          </div>
        )}
        {error && <div className="banner warn">{error}</div>}

        <div className="row">
          {running ? (
            <button onClick={() => api.cancelRefresh().then(setSnap)}>Cancel</button>
          ) : (
            <button className="primary" disabled={!picked.length} onClick={start}>
              Start refresh
            </button>
          )}
        </div>

        {log.length > 0 && (
          <pre className="log" ref={logRef}>
            {log.join("\n")}
          </pre>
        )}
      </div>
    </div>
  );
}
