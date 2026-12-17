import { useCallback, useEffect, useState } from "react";
import { api, Status } from "./api";
import ExportPanel from "./components/ExportPanel";
import RefreshPanel from "./components/RefreshPanel";
import { ago, DataVersion } from "./hooks";
import Draft from "./tabs/Draft";
import Injuries from "./tabs/Injuries";
import Matchups from "./tabs/Matchups";
import Players from "./tabs/Players";
import Settings from "./tabs/Settings";
import Transactions from "./tabs/Transactions";

const TABS = [
  { id: "matchups", label: "Matchups", step: "season" },
  { id: "players", label: "Players", step: "season" },
  { id: "draft", label: "Draft grades", step: "draft" },
  { id: "injuries", label: "Injuries", step: "season" },
  { id: "transactions", label: "Transactions", step: "transactions" },
  { id: "settings", label: "Settings", step: null },
] as const;
type TabId = (typeof TABS)[number]["id"];

const initialTab = (): TabId => {
  const h = window.location.hash.slice(1);
  return (TABS.find((t) => t.id === h)?.id ?? "matchups") as TabId;
};

export default function App() {
  const [tab, setTabState] = useState<TabId>(initialTab);
  const [status, setStatus] = useState<Status | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [panel, setPanel] = useState(false);
  const [exporting, setExporting] = useState(false);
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
            </div>
          </div>
        </div>
        <div className="header-actions">
          <button onClick={() => setExporting(true)}>Export to Drive</button>
          <button className="primary" onClick={() => setPanel(true)}>
            {running ? "Refreshing…" : "Refresh league data"}
          </button>
        </div>
      </header>
      <nav>
        {TABS.map((t) => (
          <button key={t.id} className={t.id === tab ? "active" : ""} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </nav>
      <main>
        {statusError && <div className="banner warn">Can't reach the app's server: {statusError}. Is python app.py running?</div>}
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
        {tab === "players" && <Players />}
        {tab === "draft" && <Draft />}
        {tab === "injuries" && <Injuries />}
        {tab === "transactions" && <Transactions />}
        {tab === "settings" && <Settings key={status?.league_id} status={status} onChange={setStatus} />}
      </main>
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
      {exporting && (
        <ExportPanel
          onClose={() => setExporting(false)}
          goSettings={() => {
            setExporting(false);
            setTab("settings");
          }}
        />
      )}
    </DataVersion.Provider>
  );
}
