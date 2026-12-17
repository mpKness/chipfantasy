import { useState } from "react";
import { api, Status } from "../api";
import { Section } from "../components/States";
import { ago } from "../hooks";
import DriveSettings from "./DriveSettings";

export default function Settings({ status, onChange }: { status: Status | null; onChange: (s: Status) => void }) {
  const [cookie, setCookie] = useState("");
  const [league, setLeague] = useState(status?.league_id ?? "");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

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

  const saveLeague = () =>
    run(async () => {
      onChange(await api.setLeague(league));
      setMsg({ ok: true, text: "League ID saved. Refresh to pull that league." });
    });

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
      <Section title="League">
        <p className="muted">The number in your league's URL (football.fantasysports.yahoo.com/f1/<b>199661</b>). It changes every season.</p>
        <div className="row">
          <input value={league} onChange={(e) => setLeague(e.target.value)} className="short" />
          <button disabled={busy || league === status?.league_id} onClick={saveLeague}>
            Save
          </button>
        </div>
      </Section>
      <DriveSettings />
    </>
  );
}
