import { useCallback, useEffect, useState } from "react";
import { api, Status, VIEWER } from "./api";
import PublishPanel from "./components/PublishPanel";
import RefreshPanel from "./components/RefreshPanel";
import { ago, DataVersion } from "./hooks";
import DataCheck from "./tabs/DataCheck";
import Draft from "./tabs/Draft";
import Injuries from "./tabs/Injuries";
import Matchups from "./tabs/Matchups";
import Players from "./tabs/Players";
import Playoffs from "./tabs/Playoffs";
import Recap from "./tabs/Recap";
import Settings from "./tabs/Settings";
import Transactions from "./tabs/Transactions";
import WhatIf from "./tabs/WhatIf";

const ALL_TABS = [
  { id: "matchups", label: "Matchups", step: "season" },
  { id: "recap", label: "Recaps", step: "insights" },
  { id: "playoffs", label: "Playoffs", step: "playoffs" },
  { id: "whatif", label: "What if", step: "playoffs" },
  { id: "players", label: "Players", step: "season" },
  { id: "draft", label: "Draft grades", step: "draft" },
  { id: "injuries", label: "Injuries", step: "season" },
  { id: "transactions", label: "Transactions", step: "transactions" },
  { id: "checks", label: "Data check", step: "checks" },
  { id: "settings", label: "Settings", step: null },
] as const;
type TabId = (typeof ALL_TABS)[number]["id"];
// The published copy is read-only: no Settings.
const TABS = ALL_TABS.filter((t) => !VIEWER || t.id !== "settings");

const initialTab = (): TabId => {
  const h = window.location.hash.slice(1);
  return (TABS.find((t) => t.id === h)?.id ?? "matchups") as TabId;
};

export default function App() {
  const [tab, setTabState] = useState<TabId>(initialTab);
  const [status, setStatus] = useState<Status | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [panel, setPanel] = useState(false);
  const [publishPanel, setPublishPanel] = useState(false);
  const [version, setVersion] = useState(0);

  const setTab = (t: TabId) => {
    setTabState(t);
    window.history.replaceState(null, "", `#${t}`);
  };

  const loadStatus = useCallback(
    () =>
      api
        .status()
        .then((s) => (setStatus(s), setStatusError(null)))
        .catch((e: Error) => setStatusError(e.message)),
    [],
  );
  useEffect(() => {
    loadStatus();
  }, [loadStatus]);
  useEffect(() => {
    const onHash = () => setTabState(initialTab());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const running = status?.refresh.state === "running";

  // A refresh left running with the panel closed: keep checking so the tabs update when it ends.
  useEffect(() => {
    if (!running || panel) return;
    const t = window.setInterval(async () => {
      const s = await api.status().catch(() => null);
      if (!s) return;
      setStatus(s);
      if (s.refresh.state !== "running") setVersion((v) => v + 1);
    }, 3000);
    return () => clearInterval(t);
  }, [running, panel]);
  const publishing = status?.publish?.job.state === "running";
  const lastUpdate = status
    ? Math.max(0, ...Object.values(status.datasets).map((d) => d.updated ?? 0))
    : 0;
  const stepUpdated = (step: string | null) =>
    step && status
      ? Math.max(0, ...Object.values(status.datasets).filter((d) => d.step === step).map((d) => d.updated ?? 0))
      : 0;
  const current = TABS.find((t) => t.id === tab)!;

  return (
    <DataVersion.Provider value={version}>
      <header>
        <div className="brand">
          <span className="logo">🏈</span>
          <div>
            <h1>Chip Fantasy</h1>
            <div className="muted small">
              Bottle Drop · league {status?.league_id ?? "…"} · data updated {ago(lastUpdate || null)}
              {VIEWER && status?.published ? <> · published {ago(status.published)}</> : null}
            </div>
          </div>
        </div>
        {!VIEWER && (
          <div className="header-actions">
            <button onClick={() => setPublishPanel(true)} disabled={!status}>
              {publishing ? "Publishing…" : "Publish to web"}
            </button>
            <button className="primary" onClick={() => setPanel(true)}>
              {running ? "Refreshing…" : "Refresh league data"}
            </button>
          </div>
        )}
      </header>
      <nav>
        {TABS.map((t) => (
          <button key={t.id} className={t.id === tab ? "active" : ""} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </nav>
      <main>
        {statusError && (
          <div className="banner warn">
            {VIEWER
              ? `Couldn't load the league data (${statusError}). Try reloading the page.`
              : `Can't reach the app's server: ${statusError}. Is python app.py running?`}
          </div>
        )}
        {status?.refresh.state === "login" && tab !== "settings" && (
          <div className="banner warn">
            The last refresh stopped because Yahoo didn't accept your cookie.{" "}
            <button className="link" onClick={() => setTab("settings")}>
              Paste a fresh one in Settings
            </button>
          </div>
        )}
        {current.step && stepUpdated(current.step) > 0 && (
          <div className="muted small updated">Updated {ago(stepUpdated(current.step))}</div>
        )}
        {tab === "matchups" && <Matchups />}
        {tab === "recap" && <Recap />}
        {tab === "playoffs" && <Playoffs />}
        {tab === "whatif" && <WhatIf />}
        {tab === "players" && <Players />}
        {tab === "draft" && <Draft />}
        {tab === "injuries" && <Injuries />}
        {tab === "transactions" && <Transactions />}
        {tab === "checks" && <DataCheck />}
        {tab === "settings" && <Settings key={status?.league_id} status={status} onChange={setStatus} />}
        {VIEWER && status && (
          <footer className="muted small">
            Raw data:{" "}
            {Object.entries(status.datasets).map(([name, d], i) => (
              <span key={name}>
                {i > 0 && " · "}
                <a href={`data/${d.file}`} download>
                  {d.file}
                </a>
              </span>
            ))}
          </footer>
        )}
      </main>
      {publishPanel && status?.publish && (
        <PublishPanel
          status={status}
          onClose={() => {
            setPublishPanel(false);
            loadStatus();
          }}
          onFinished={loadStatus}
          goSettings={() => {
            setPublishPanel(false);
            setTab("settings");
          }}
        />
      )}
      {panel && status && (
        <RefreshPanel
          status={status}
          onClose={() => {
            setPanel(false);
            loadStatus();
          }}
          onFinished={() => {
            loadStatus();
            setVersion((v) => v + 1);
          }}
          goSettings={() => {
            setPanel(false);
            setTab("settings");
          }}
        />
      )}
    </DataVersion.Provider>
  );
}
