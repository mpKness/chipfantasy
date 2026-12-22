import { useCallback, useEffect, useState } from "react";
import { ALL_TIME, api, Status, VIEWER } from "./api";
import PublishPanel from "./components/PublishPanel";
import RefreshPanel from "./components/RefreshPanel";
import { ago, DataScope } from "./hooks";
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
import Legends from "./tabs/alltime/Legends";
import LuckAndShame from "./tabs/alltime/LuckAndShame";
import Managers, { NameCheck } from "./tabs/alltime/Managers";
import RecordBook from "./tabs/alltime/RecordBook";
import Rivalries from "./tabs/alltime/Rivalries";
import TrophyCase from "./tabs/alltime/TrophyCase";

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
// "All time" in the season picker swaps in these instead.
const ALLTIME_TABS = [
  { id: "trophies", label: "Trophy case", step: "alltime" },
  { id: "records", label: "Record book", step: "alltime" },
  { id: "rivalries", label: "Rivalries", step: "alltime" },
  { id: "shame", label: "Luck & shame", step: "alltime" },
  { id: "legends", label: "Legends & moves", step: "alltime" },
  { id: "managers", label: "Managers", step: "alltime" },
] as const;
type TabId = (typeof ALL_TABS)[number]["id"] | (typeof ALLTIME_TABS)[number]["id"];
// The published copy is read-only: no Settings.
const TABS = ALL_TABS.filter((t) => !VIEWER || t.id !== "settings");

// ?season=2025 (or ?season=all) in the address, so a link to an old season opens on it. The current season has none.
const urlSeason = () => new URLSearchParams(window.location.search).get("season") ?? "";
const setUrlSeason = (season: string) => {
  const url = new URL(window.location.href);
  if (season) url.searchParams.set("season", season);
  else url.searchParams.delete("season");
  window.history.replaceState(null, "", url);
};
const tabsFor = (season: string) => (season === ALL_TIME ? ALLTIME_TABS : TABS);
const initialTab = (): TabId => {
  const h = window.location.hash.slice(1);
  const tabs = tabsFor(urlSeason());
  return tabs.find((t) => t.id === h)?.id ?? tabs[0].id;
};

export default function App() {
  const [tab, setTabState] = useState<TabId>(initialTab);
  const [status, setStatus] = useState<Status | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [panel, setPanel] = useState(false);
  const [publishPanel, setPublishPanel] = useState(false);
  const [version, setVersion] = useState(0);
  // "" means the current season; the picker shows it as the current year.
  const [season, setSeasonState] = useState(urlSeason);
  const allTime = season === ALL_TIME;
  const setTab = (t: TabId) => {
    setTabState(t);
    window.history.replaceState(null, "", `#${t}`);
  };
  const setSeason = (year: string) => {
    const s = year === status?.season ? "" : year;
    setSeasonState(s);
    setUrlSeason(s);
    // All time and the seasons have different tabs: start on the first one.
    if ((s === ALL_TIME) !== allTime) setTab(tabsFor(s)[0].id);
  };
  const goSettings = () => {
    if (allTime) setSeason(status?.season ?? "");
    setTab("settings");
  };

  const loadStatus = useCallback(
    () =>
      api
        .status(season || undefined)
        .then((s) => {
          // A link to a season that isn't here (any more): show the current one instead.
          const missing = season === ALL_TIME ? VIEWER && !s.alltime : !s.seasons.some((x) => x.year === season);
          if (season && missing) {
            setSeasonState("");
            setUrlSeason("");
            setTabState(initialTab());
          }
          setStatus(s);
          setStatusError(null);
        })
        .catch((e: Error) => {
          if (season && /isn't set up/.test(e.message)) {
            setSeasonState("");
            setUrlSeason("");
          } else setStatusError(e.message);
        }),
    [season],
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
      const s = await api.status(season || undefined).catch(() => null);
      if (!s) return;
      setStatus(s);
      if (s.refresh.state !== "running") setVersion((v) => v + 1);
    }, 3000);
    return () => clearInterval(t);
  }, [running, panel, season]);
  const publishing = status?.publish?.job.state === "running";
  const lastUpdate = status
    ? Math.max(0, ...Object.values(status.datasets).map((d) => d.updated ?? 0))
    : 0;
  const stepUpdated = (step: string | null) =>
    step && status
      ? Math.max(0, ...Object.values(status.datasets).filter((d) => d.step === step).map((d) => d.updated ?? 0))
      : 0;
  const tabs = tabsFor(season);
  const current = tabs.find((t) => t.id === tab) ?? tabs[0];
  const shown = season || status?.season || "";
  const seasons = status?.seasons ?? [];
  const shownInfo = seasons.find((x) => x.year === shown);
  // Tabs wait for the status, so they load the picked season's files only once.
  const ready = status !== null || statusError !== null;

  return (
    <DataScope version={version} season={ready ? shown : null}>
      <header>
        <div className="brand">
          <span className="logo">🏈</span>
          <div>
            <h1>Chip Fantasy</h1>
            <div className="muted small">
              Bottle Drop · {allTime ? "all seasons" : `league ${shownInfo?.league_id ?? status?.league_id ?? "…"}`} · data updated{" "}
              {ago(lastUpdate || null)}
              {VIEWER && status?.published ? <> · published {ago(status.published)}</> : null}
            </div>
          </div>
        </div>
        <div className="header-actions">
          {seasons.length > 0 && (
            <label className="season-picker">
              <span className="muted small">Season</span>
              <select value={shown} onChange={(e) => setSeason(e.target.value)} aria-label="Season">
                {seasons.map((x) => (
                  <option key={x.year} value={x.year}>
                    {x.year}
                    {x.current ? " (current)" : ""}
                    {!VIEWER && !x.has_data ? " · no data yet" : ""}
                  </option>
                ))}
                {(!VIEWER || status?.alltime) && <option value={ALL_TIME}>All time</option>}
              </select>
            </label>
          )}
          {!VIEWER && (
            <>
              <button onClick={() => setPublishPanel(true)} disabled={!status}>
                {publishing ? "Publishing…" : "Publish to web"}
              </button>
              <button className="primary" onClick={() => setPanel(true)}>
                {running ? "Refreshing…" : "Refresh league data"}
              </button>
            </>
          )}
        </div>
      </header>
      <nav>
        {tabs.map((t) => (
          <button key={t.id} className={t.id === current.id ? "active" : ""} onClick={() => setTab(t.id)}>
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
        {status?.refresh.state === "login" && current.id !== "settings" && (
          <div className="banner warn">
            The last refresh stopped because Yahoo didn't accept your cookie.{" "}
            <button className="link" onClick={goSettings}>
              Paste a fresh one in Settings
            </button>
          </div>
        )}
        {current.step && stepUpdated(current.step) > 0 && (
          <div className="muted small updated">Updated {ago(stepUpdated(current.step))}</div>
        )}
        {shownInfo && !shownInfo.current && current.id !== "settings" && (
          <div className="banner info">
            Looking back at the {shown} season.{" "}
            <button className="link" onClick={() => setSeason(status!.season)}>
              Back to {status!.season}
            </button>
          </div>
        )}
        {allTime && !VIEWER && current.id !== "managers" && <NameCheck onFix={() => setTab("managers")} />}
        {current.id === "trophies" && <TrophyCase />}
        {current.id === "records" && <RecordBook />}
        {current.id === "rivalries" && <Rivalries />}
        {current.id === "shame" && <LuckAndShame />}
        {current.id === "legends" && <Legends />}
        {current.id === "managers" && <Managers onChange={() => (loadStatus(), setVersion((v) => v + 1))} />}
        {current.id === "matchups" && <Matchups />}
        {current.id === "recap" && <Recap />}
        {current.id === "playoffs" && <Playoffs />}
        {current.id === "whatif" && <WhatIf />}
        {current.id === "players" && <Players />}
        {current.id === "draft" && <Draft />}
        {current.id === "injuries" && <Injuries />}
        {current.id === "transactions" && <Transactions />}
        {current.id === "checks" && <DataCheck />}
        {current.id === "settings" && (
          <Settings key={`${status?.season}-${status?.league_id}`} status={status} onChange={() => loadStatus()} />
        )}
        {VIEWER && status && (
          <footer className="muted small">
            Raw data:{" "}
            {Object.entries(status.datasets).map(([name, d], i) => (
              <span key={name}>
                {i > 0 && " · "}
                <a href={shown ? `data/${shown}/${d.file}` : `data/${d.file}`} download>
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
            goSettings();
          }}
        />
      )}
      {panel && status && (
        <RefreshPanel
          status={status}
          season={allTime ? status.season : shown}
          onSeasonsChanged={loadStatus}
          onPickSeason={(year) => !allTime && setSeason(year)}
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
            goSettings();
          }}
        />
      )}
    </DataScope>
  );
}
