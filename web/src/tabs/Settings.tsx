import { useState } from "react";
import { api, PublishMethod, Status } from "../api";
import { Section } from "../components/States";
import { ago } from "../hooks";

export default function Settings({ status, onChange }: { status: Status | null; onChange: (s: Status) => void }) {
  const [cookie, setCookie] = useState("");
  const [league, setLeague] = useState(status?.league_id ?? "");
  const currentInfo = status?.seasons.find((x) => x.current);
  const [year, setYear] = useState(status?.season ?? "");
  const [playoffWeek, setPlayoffWeek] = useState(String(currentInfo?.playoff_start_week ?? 15));
  const past = status?.seasons.filter((x) => !x.current) ?? [];
  const [add, setAdd] = useState({ year: "", league_id: "", playoff_start_week: "15" });
  const [seasonMsg, setSeasonMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const pub = status?.publish;
  const [cf, setCf] = useState({
    account_id: pub?.account_id ?? "",
    project: pub?.project || "chip-fantasy",
    domain: pub?.domain ?? "",
    api_token: "",
    method: (pub?.method ?? "direct") as PublishMethod,
  });
  const viaGithub = cf.method === "github";
  const [cfMsg, setCfMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };

  const saveCookie = () =>
    run(async () => {
      onChange(await api.setCookie(cookie));
      setCookie("");
      const t = await api.testCookie();
      setMsg({ ok: t.ok, text: t.ok ? "Saved, and Yahoo accepted it." : `Saved, but: ${t.message}` });
    });

  const test = () =>
    run(async () => {
      const t = await api.testCookie();
      setMsg({ ok: t.ok, text: t.message });
    });

  const seasonRun = async (fn: () => Promise<string>) => {
    setBusy(true);
    setSeasonMsg(null);
    try {
      setSeasonMsg({ ok: true, text: await fn() });
    } catch (e) {
      setSeasonMsg({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };

  const saveLeague = () =>
    seasonRun(async () => {
      const moved = year !== status?.season;
      onChange(await api.setLeague({ league_id: league, season: year, playoff_start_week: Number(playoffWeek) || 0 }));
      return moved
        ? `Saved. ${year} is now the current season; ${status?.season} stays in the season picker.`
        : "Saved. Refresh to pull that league.";
    });

  const addSeason = () =>
    seasonRun(async () => {
      onChange(
        await api.saveSeason({ year: add.year.trim(), league_id: add.league_id.trim(), playoff_start_week: Number(add.playoff_start_week) || 15 }),
      );
      const y = add.year.trim();
      setAdd({ year: "", league_id: "", playoff_start_week: "15" });
      return `Added ${y}. Pick it in the season picker at the top, then Refresh league data to pull it.`;
    });

  const removeSeason = (y: string) =>
    seasonRun(async () => {
      onChange(await api.removeSeason(y));
      return `Removed ${y} from the picker. Its files are still in app_data/seasons/${y}/, so adding it back brings them back.`;
    });

  const leagueChanged =
    league !== status?.league_id || year !== status?.season || playoffWeek !== String(currentInfo?.playoff_start_week ?? 15);

  const saveCloudflare = async () => {
    setBusy(true);
    setCfMsg(null);
    try {
      onChange(await api.setCloudflare(cf));
      setCf((c) => ({ ...c, api_token: "" }));
      setCfMsg({ ok: true, text: "Saved. Use Publish to web at the top to upload." });
    } catch (e) {
      setCfMsg({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };
  const set = (k: keyof typeof cf) => (e: React.ChangeEvent<HTMLInputElement>) => setCf({ ...cf, [k]: e.target.value });

  return (
    <>
      <Section title="Yahoo login">
        <p>
          While Yahoo's API access is pending, the app reads your league's pages signed in as you, using your
          browser's cookie. It is saved only on this computer, in <code>yahoo_cookie.txt</code>.
        </p>
        <p className="muted">
          Cookie: {status?.cookie.set ? <>saved {ago(status.cookie.updated)}</> : "not set yet"}
        </p>
        <ol className="steps">
          <li>
            In Chrome or Edge, open{" "}
            <a href={`https://football.fantasysports.yahoo.com/f1/${status?.league_id ?? ""}`} target="_blank" rel="noreferrer">
              your league page
            </a>{" "}
            while signed in.
          </li>
          <li>Press F12, open the <b>Network</b> tab, then press F5 to reload.</li>
          <li>
            Click the first row (named after the league number). Under <b>Request Headers</b>, find <code>Cookie:</code>,
            right-click its value and copy it.
          </li>
          <li>Paste it below and click Save.</li>
        </ol>
        <textarea
          className="cookie"
          placeholder="A1=…; A3=…; B=…; …"
          value={cookie}
          onChange={(e) => setCookie(e.target.value)}
          rows={4}
          spellCheck={false}
        />
        <div className="row">
          <button className="primary" disabled={busy || !cookie.trim()} onClick={saveCookie}>
            Save cookie
          </button>
          <button disabled={busy || !status?.cookie.set} onClick={test}>
            Test current cookie
          </button>
          {msg && <span className={msg.ok ? "pos" : "neg"}>{msg.text}</span>}
        </div>
      </Section>
      <Section title="Seasons">
        <p>
          Each season of the league has its own league ID: the number in the league's URL
          (football.fantasysports.yahoo.com/f1/<b>199661</b>). The current season is the default in the season picker at
          the top; add older seasons below so everyone can look back at them. Each season's files are kept apart, in{" "}
          <code>app_data/seasons/&lt;year&gt;/</code>.
        </p>
        <h3>Current season</h3>
        <div className="row">
          <label className="select">
            Year <input value={year} onChange={(e) => setYear(e.target.value)} className="tiny" />
          </label>
          <label className="select">
            League ID <input value={league} onChange={(e) => setLeague(e.target.value)} className="short" />
          </label>
          <label className="select">
            Playoffs start in week{" "}
            <input value={playoffWeek} onChange={(e) => setPlayoffWeek(e.target.value)} className="tiny" />
          </label>
          <button disabled={busy || !leagueChanged} onClick={saveLeague}>
            Save
          </button>
        </div>
        <p className="muted small">
          When the league renews for a new year, change the year and league ID here. The old season moves to the list
          below with its data.
        </p>
        <h3>Past seasons</h3>
        {past.length ? (
          <table className="compact">
            <thead>
              <tr>
                <th>Year</th>
                <th>League ID</th>
                <th>Playoffs start</th>
                <th>Data</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {past.map((x) => (
                <tr key={x.year}>
                  <td>{x.year}</td>
                  <td>
                    <a href={`https://football.fantasysports.yahoo.com/${x.year}/f1/${x.league_id}`} target="_blank" rel="noreferrer">
                      {x.league_id}
                    </a>
                  </td>
                  <td>week {x.playoff_start_week}</td>
                  <td>{x.has_data ? "pulled" : "not pulled yet"}</td>
                  <td>
                    <button className="link" disabled={busy} onClick={() => removeSeason(x.year)}>
                      Remove
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="muted">None yet.</p>
        )}
        <p className="muted small">
          To find an old season's league ID, open the league on Yahoo and go to <b>League → History</b> (or your Yahoo
          Fantasy profile's past leagues), then open that season: its address ends in{" "}
          <code>/&lt;year&gt;/f1/&lt;league ID&gt;</code>. Before 2021 the NFL season was a week shorter, so check which
          week the playoffs started that year.
        </p>
        <div className="row">
          <label className="select">
            Year <input value={add.year} onChange={(e) => setAdd({ ...add, year: e.target.value })} className="tiny" placeholder="2025" />
          </label>
          <label className="select">
            League ID{" "}
            <input value={add.league_id} onChange={(e) => setAdd({ ...add, league_id: e.target.value })} className="short" />
          </label>
          <label className="select">
            Playoffs start in week{" "}
            <input
              value={add.playoff_start_week}
              onChange={(e) => setAdd({ ...add, playoff_start_week: e.target.value })}
              className="tiny"
            />
          </label>
          <button disabled={busy || !add.year.trim() || !add.league_id.trim()} onClick={addSeason}>
            Add season
          </button>
        </div>
        {seasonMsg && <p className={seasonMsg.ok ? "pos" : "neg"}>{seasonMsg.text}</p>}
      </Section>
      <Section title="Publish to the web (Cloudflare Pages)">
        <p>
          <b>Publish to web</b> uploads a read-only copy of these tabs and your latest data to Cloudflare Pages
          (free). Pulling data still happens here. Your cookie and these settings are never uploaded.
        </p>
        <ol className="steps">
          <li>
            Sign in at{" "}
            <a href="https://dash.cloudflare.com" target="_blank" rel="noreferrer">
              dash.cloudflare.com
            </a>{" "}
            (the account that has michaelkness.com). Your <b>account ID</b> is the 32-character code in the address
            bar after <code>dash.cloudflare.com/</code>, also under <b>Account ID</b> on the domain's Overview page.
          </li>
          <li>
            Make an API token:{" "}
            <a href="https://dash.cloudflare.com/profile/api-tokens" target="_blank" rel="noreferrer">
              My Profile → API Tokens
            </a>{" "}
            → <b>Create Token</b> → <b>Custom token</b>. Add one permission: <b>Account · Cloudflare Pages · Edit</b>.
            Create it and copy it (Cloudflare shows it only once).
          </li>
          <li>
            Pick how to upload. <b>From this computer</b> sends the files straight to Cloudflare. <b>Through GitHub</b>{" "}
            pushes them to this repo's <code>site</code> branch, and a GitHub Action uploads them from GitHub's servers.
            Use that one if uploads from here keep failing. It needs the token and account ID saved as GitHub secrets:
            in the repo on GitHub, <b>Settings → Secrets and variables → Actions → New repository secret</b>, add{" "}
            <code>CLOUDFLARE_API_TOKEN</code> and <code>CLOUDFLARE_ACCOUNT_ID</code>. Your <code>git push</code> login
            is used for the push.
          </li>
          <li>Fill in the boxes below, save, then click <b>Publish to web</b> at the top.</li>
          <li>
            After the first publish, put it on your domain: in Cloudflare open <b>Workers &amp; Pages</b> → your project →{" "}
            <b>Custom domains</b> → <b>Set up a domain</b> and enter e.g. <code>fantasy.michaelkness.com</code>. Cloudflare
            adds the DNS record. Then enter the same domain below so this app links to it.
          </li>
        </ol>
        <div className="form-grid">
          <span className="label">Upload</span>
          <div className="row tight">
            <label className="check">
              <input type="radio" checked={!viaGithub} onChange={() => setCf({ ...cf, method: "direct" })} /> From this
              computer
            </label>
            <label className="check">
              <input type="radio" checked={viaGithub} onChange={() => setCf({ ...cf, method: "github" })} /> Through GitHub
            </label>
          </div>
          {!viaGithub && (
            <>
          <label htmlFor="cf-account">Account ID</label>
          <input id="cf-account" className="wide" value={cf.account_id} onChange={set("account_id")} spellCheck={false} />
          <label htmlFor="cf-token">API token</label>
          <input
            id="cf-token"
            className="wide"
            type="password"
            autoComplete="off"
            placeholder={pub?.token_set ? "Saved (leave blank to keep it)" : "Paste the token"}
            value={cf.api_token}
            onChange={set("api_token")}
          />
            </>
          )}
          <label htmlFor="cf-project">Project name</label>
          <input id="cf-project" className="wide" value={cf.project} onChange={set("project")} spellCheck={false} />
          <label htmlFor="cf-domain">Custom domain</label>
          <input
            id="cf-domain"
            className="wide"
            placeholder="optional, e.g. fantasy.michaelkness.com"
            value={cf.domain}
            onChange={set("domain")}
            spellCheck={false}
          />
        </div>
        <div className="row">
          <button className="primary" disabled={busy || (!viaGithub && !cf.account_id.trim()) || !cf.project.trim()} onClick={saveCloudflare}>
            Save
          </button>
          {pub?.pages_url && (
            <span className="muted">
              Cloudflare address:{" "}
              <a href={pub.pages_url} target="_blank" rel="noreferrer">
                {pub.pages_url.replace("https://", "")}
              </a>
            </span>
          )}
          {cfMsg && <span className={cfMsg.ok ? "pos" : "neg"}>{cfMsg.text}</span>}
        </div>
      </Section>
    </>
  );
}
