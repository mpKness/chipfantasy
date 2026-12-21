import { useEffect, useRef, useState } from "react";
import { api, parseLeagueLink, RefreshSnapshot, Status } from "../api";

const ICON: Record<string, string> = {
  waiting: "○", running: "◐", done: "✓", warning: "!", failed: "✕", skipped: "–", cancelled: "–",
};

interface Props {
  status: Status;
  /** The season picked in the header: ticked when the panel opens. */
  season: string;
  /** After a season is added here, so the header picker and this list show it. */
  onSeasonsChanged: () => void;
  /** Show this season in the header (a refresh of one other season switches to it). */
  onPickSeason: (year: string) => void;
  onClose: () => void;
  onFinished: () => void;
  goSettings: () => void;
}

export default function RefreshPanel({ status, season, onSeasonsChanged, onPickSeason, onClose, onFinished, goSettings }: Props) {
  const [snap, setSnap] = useState<RefreshSnapshot>(status.refresh);
  const [log, setLog] = useState<string[]>([]);
  const [picked, setPicked] = useState<string[]>(status.steps.map((s) => s.id));
  const [error, setError] = useState<string | null>(null);
  const [seasons, setSeasons] = useState<string[]>(season ? [season] : []);
  const [link, setLink] = useState("");
  const [addYear, setAddYear] = useState("");
  const [adding, setAdding] = useState(false);
  const parsed = parseLeagueLink(link);
  const known = status.seasons.find((x) => x.year === (addYear.trim() || parsed.year));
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
      const s = await api.startRefresh(picked, seasons);
      if (seasons.length === 1 && seasons[0] !== season) onPickSeason(seasons[0]);
      wasRunning.current = true;
      setSnap(s);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const toggleSeason = (y: string) => setSeasons((p) => (p.includes(y) ? p.filter((x) => x !== y) : [...p, y]));

  const onLink = (text: string) => {
    setLink(text);
    const p = parseLeagueLink(text);
    if (p.year) setAddYear(p.year);
  };

  const addSeason = async () => {
    const year = addYear.trim();
    const league_id = parsed.league_id ?? "";
    setError(null);
    setAdding(true);
    try {
      if (year !== status.season) {
        await api.saveSeason({ year, league_id, playoff_start_week: known?.playoff_start_week ?? 15 });
      } else if (league_id !== status.league_id) {
        throw new Error(`${year} is the current season. Change its league ID under Settings > Seasons.`);
      }
      onSeasonsChanged();
      setSeasons((p) => (p.includes(year) ? p : [...p, year]));
      setLink("");
      setAddYear("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setAdding(false);
    }
  };

  return (
    <div className="overlay" onClick={running ? undefined : onClose}>
      <div className="panel" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Refresh league data">
        <div className="panel-head">
          <h2>Refresh league data{running && snap.season ? ` (${snap.season})` : ""}</h2>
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
            <h3>Seasons</h3>
            <div className="picks">
              {status.seasons.map((x) => (
                <label key={x.year} className="check">
                  <input type="checkbox" checked={seasons.includes(x.year)} onChange={() => toggleSeason(x.year)} />
                  {x.year}
                  <span className="muted">
                    {" "}
                    · league {x.league_id}
                    {x.current ? " · current" : ""}
                    {x.has_data ? "" : " · not pulled yet"}
                  </span>
                </label>
              ))}
            </div>
            <div className="add-season">
              <div className="muted small">
                Add another season or league: paste its Yahoo address (like{" "}
                <code>football.fantasysports.yahoo.com/2025/f1/418123</code>) or type the year and league ID.
              </div>
              <div className="row">
                <input
                  value={link}
                  onChange={(e) => onLink(e.target.value)}
                  placeholder="Yahoo league address or league ID"
                  spellCheck={false}
                />
                <input value={addYear} onChange={(e) => setAddYear(e.target.value)} placeholder="Year" className="tiny" />
                <button disabled={adding || !parsed.league_id || !/^\d{4}$/.test(addYear.trim())} onClick={addSeason}>
                  {known && known.league_id !== parsed.league_id ? "Change league" : "Add"}
                </button>
              </div>
            </div>
            <h3>What to pull</h3>
            <p className="muted">
              A whole season takes a few minutes because each week is several Yahoo pages, so several seasons take a
              while. They run one after another, oldest first.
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
            <button className="primary" disabled={!picked.length || !seasons.length} onClick={start}>
              {seasons.length > 1 ? `Refresh ${seasons.length} seasons` : "Start refresh"}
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
