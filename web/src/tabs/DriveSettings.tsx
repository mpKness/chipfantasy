import { useEffect, useState } from "react";
import { drive, DriveStatus } from "../api";
import DriveFolder from "../components/DriveFolder";
import { Section } from "../components/States";

// Set once: ?drive=connected or ?drive_error=... after Google sends you back here.
function takeSignInResult(): { ok: boolean; text: string } | null {
  const q = new URLSearchParams(window.location.search);
  const res = q.get("drive") === "connected"
    ? { ok: true, text: "Signed in to Google." }
    : q.get("drive_error")
      ? { ok: false, text: q.get("drive_error")! }
      : null;
  if (res) window.history.replaceState(null, "", window.location.pathname + window.location.hash);
  return res;
}
const initialResult = takeSignInResult();

export default function DriveSettings() {
  const [status, setStatus] = useState<DriveStatus | null>(null);
  const [clientJson, setClientJson] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [msg, setMsg] = useState(initialResult);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    drive.status().then(setStatus).catch((e: Error) => setMsg({ ok: false, text: e.message }));
  }, []);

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

  const saveClient = () =>
    run(async () => {
      setStatus(await drive.saveClient(clientJson, apiKey.trim() ? apiKey : undefined));
      setClientJson("");
      setApiKey("");
      setMsg({ ok: true, text: "Saved. Now click Sign in with Google." });
    });

  if (!status) return null;
  return (
    <Section
      title="Google Drive"
      note="For the Export to Drive button. The app can only see and change files it creates, plus the one folder you pick for it."
    >
      {status.signed_in ? (
        <>
          <p>
            Signed in{status.email ? <> as <b>{status.email}</b></> : null}.{" "}
            <button className="link" disabled={busy} onClick={() => run(async () => setStatus(await drive.logout()))}>
              Disconnect
            </button>
          </p>
          <DriveFolder status={status} onChange={setStatus} />
        </>
      ) : status.configured ? (
        <div className="row">
          <a className="button primary" href="/api/drive/login">
            Sign in with Google
          </a>
          <span className="muted small">Google will warn the app is unverified: click Advanced, then Go to Chip Fantasy.</span>
        </div>
      ) : (
        <p>
          One-time setup (about 5 minutes): make a free Google Cloud project that gives this app its own sign-in. The full steps are
          in the README under <b>Export to Google Drive</b>; the short version:
        </p>
      )}

      <details open={!status.configured}>
        <summary>{status.configured ? "Change the Google client or API key" : "Setup steps"}</summary>
        <ol className="steps">
          <li>
            Open{" "}
            <a href="https://console.cloud.google.com/projectcreate" target="_blank" rel="noreferrer">
              Google Cloud
            </a>{" "}
            and create a project called <code>Chip Fantasy</code>.
          </li>
          <li>
            Turn on the{" "}
            <a href="https://console.cloud.google.com/apis/library/drive.googleapis.com" target="_blank" rel="noreferrer">
              Google Drive API
            </a>{" "}
            and the{" "}
            <a href="https://console.cloud.google.com/apis/library/picker.googleapis.com" target="_blank" rel="noreferrer">
              Google Picker API
            </a>{" "}
            (click Enable on each).
          </li>
          <li>
            On the{" "}
            <a href="https://console.cloud.google.com/auth/overview" target="_blank" rel="noreferrer">
              Google Auth Platform
            </a>{" "}
            page click Get started: app name <code>Chip Fantasy</code>, your email, audience <b>External</b>.
          </li>
          <li>
            Under <b>Audience</b>, click <b>Publish app</b> (otherwise Google signs you out every 7 days).
          </li>
          <li>
            Under <b>Clients</b>, Create client, type <b>Desktop app</b>. Download its JSON and paste the whole file below.
          </li>
          <li>
            On{" "}
            <a href="https://console.cloud.google.com/apis/credentials" target="_blank" rel="noreferrer">
              Credentials
            </a>
            , Create credentials, API key. Restrict it to the Google Picker API and paste it below (for Choose folder).
          </li>
        </ol>
        <textarea
          className="cookie"
          placeholder='{"installed":{"client_id":"…apps.googleusercontent.com", … }}'
          value={clientJson}
          onChange={(e) => setClientJson(e.target.value)}
          rows={4}
          spellCheck={false}
        />
        <div className="row">
          <input
            className="key"
            placeholder={status.has_api_key ? "API key saved (paste to replace)" : "API key (AIza…)"}
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            spellCheck={false}
          />
          <button className="primary" disabled={busy || (!clientJson.trim() && !apiKey.trim())} onClick={saveClient}>
            Save
          </button>
        </div>
      </details>

      {msg && <div className={`banner ${msg.ok ? "ok" : "warn"}`}>{msg.text}</div>}
    </Section>
  );
}
