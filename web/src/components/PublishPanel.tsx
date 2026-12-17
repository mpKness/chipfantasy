import { useEffect, useRef, useState } from "react";
import { api, PublishSnapshot, Status } from "../api";
import { ago } from "../hooks";

const ICON: Record<string, string> = {
  waiting: "○", running: "◐", done: "✓", warning: "!", failed: "✕", skipped: "–", cancelled: "–",
};

interface Props {
  status: Status;
  onClose: () => void;
  onFinished: () => void;
  goSettings: () => void;
}

export default function PublishPanel({ status, onClose, onFinished, goSettings }: Props) {
  const info = status.publish!;
  const [snap, setSnap] = useState<PublishSnapshot>(info.job);
  const [log, setLog] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const logRef = useRef<HTMLPreElement>(null);
  const since = useRef(0);
  const wasRunning = useRef(info.job.state === "running");
  const running = snap.state === "running";
  const refreshing = status.refresh.state === "running";
  const hasData = Object.values(status.datasets).some((d) => d.exists);
  const url = info.domain ? `https://${info.domain}` : snap.url || info.url;

  useEffect(() => {
    let timer: number;
    let live = true;
    const tick = async () => {
      try {
        const s = await api.publish(since.current);
        if (!live) return;
        if (since.current > s.log_total) since.current = 0;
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
      const s = await api.startPublish();
      wasRunning.current = true;
      setSnap(s);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <div className="overlay" onClick={running ? undefined : onClose}>
      <div className="panel" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Publish to the web">
        <div className="panel-head">
          <h2>Publish to the web</h2>
          <button className="link" onClick={onClose}>
            {running ? "Hide (keeps running)" : "Close"}
          </button>
        </div>

        <p>
          Uploads the data you have now, with a read-only copy of these tabs, to Cloudflare Pages. Anyone with the
          link can browse it and download the CSVs. Your Yahoo cookie and settings stay on this computer.
        </p>
        <p className="muted">
          {info.last ? (
            <>
              Last published {ago(info.last)}
              {url && (
                <>
                  {" "}to{" "}
                  <a href={url} target="_blank" rel="noreferrer">
                    {url.replace("https://", "")}
                  </a>
                </>
              )}
              .
            </>
          ) : (
            "Not published yet."
          )}
        </p>

        {info.missing.length > 0 && (
          <div className="banner warn">
            Set up Cloudflare first (missing: {info.missing.join(", ")}).{" "}
            <button className="link" onClick={goSettings}>
              Open Settings
            </button>
          </div>
        )}
        {!hasData && <div className="banner warn">There's no data to publish yet. Refresh league data first.</div>}
        {refreshing && <div className="banner warn">A refresh is running. Publish once it finishes.</div>}

        {snap.steps.length > 0 && (
          <ul className="step-list">
            {snap.steps.map((s) => (
              <li key={s.id} className={`step step-${s.state}`}>
                <span className="icon">{ICON[s.state]}</span>
                {s.label}
                {s.seconds !== null && <span className="muted"> · {s.seconds}s</span>}
              </li>
            ))}
          </ul>
        )}

        {snap.message && !running && (
          <div className={`banner ${snap.state === "done" ? "ok" : "warn"}`}>
            {snap.message}
            {snap.state === "done" && url && (
              <>
                {" "}
                <a href={url} target="_blank" rel="noreferrer">
                  Open the site
                </a>
              </>
            )}
          </div>
        )}
        {error && <div className="banner warn">{error}</div>}

        <div className="row">
          <button
            className="primary"
            disabled={running || refreshing || !hasData || info.missing.length > 0}
            onClick={start}
          >
            {running ? "Publishing…" : "Publish now"}
          </button>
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
