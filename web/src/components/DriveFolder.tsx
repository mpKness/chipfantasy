import { useEffect, useState } from "react";
import { drive, DriveFolder as Folder, DriveStatus, folderUrl } from "../api";
import { pickFolder } from "../picker";

// Shows the export folder, checks the app can reach it, and offers Choose folder / Create one.
export default function DriveFolder({ status, onChange }: { status: DriveStatus; onChange: (s: DriveStatus) => void }) {
  const [folder, setFolder] = useState<Folder | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState(false);

  useEffect(() => {
    if (!status.signed_in) return;
    let live = true;
    setChecking(true);
    drive
      .folder()
      .then((f) => live && (setFolder(f), setProblem(null)))
      .catch((e: Error) => live && (setFolder(null), setProblem(e.message)))
      .finally(() => live && setChecking(false));
    return () => {
      live = false;
    };
  }, [status.signed_in, status.folder_id]);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const choose = () =>
    run(async () => {
      const picked = await pickFolder();
      if (picked) onChange(await drive.saveSettings({ folder: picked.id, folder_name: picked.name }));
    });

  const create = () => run(async () => onChange(await drive.createFolder()));

  const name = folder?.name || status.folder_name || "Drive folder";
  return (
    <div className="drive-folder">
      <div>
        Exports go to{" "}
        <a href={folder?.link || folderUrl(status.folder_id)} target="_blank" rel="noreferrer">
          {name}
        </a>
        {checking && <span className="muted"> · checking…</span>}
        {folder && !checking && <span className="pos"> ✓</span>}
      </div>
      {problem && <div className="banner warn">{problem}</div>}
      {status.signed_in && (
        <div className="row">
          <button disabled={busy || !status.has_api_key} onClick={choose} title={status.has_api_key ? "" : "Add an API key in Settings first"}>
            Choose folder…
          </button>
          {problem && (
            <button disabled={busy} onClick={create}>
              Create a new "Chip Fantasy exports" folder instead
            </button>
          )}
          {!status.has_api_key && <span className="muted small">Choose folder needs the API key from step 6 in Settings.</span>}
        </div>
      )}
    </div>
  );
}
