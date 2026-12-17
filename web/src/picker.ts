// Google's folder picker. Picking a folder here is what gives the app (drive.file scope)
// permission to put files in a folder it didn't create.
import { drive } from "./api";

/* eslint-disable @typescript-eslint/no-explicit-any */
declare global {
  interface Window {
    gapi?: any;
    google?: any;
  }
}

let loading: Promise<void> | null = null;

function loadPickerScript(): Promise<void> {
  if (window.google?.picker) return Promise.resolve();
  loading ??= new Promise<void>((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://apis.google.com/js/api.js";
    s.onload = () => window.gapi.load("picker", { callback: () => resolve(), onerror: () => reject(new Error("Couldn't load Google's picker.")) });
    s.onerror = () => {
      loading = null;
      reject(new Error("Couldn't load Google's picker. Are you online?"));
    };
    document.head.appendChild(s);
  });
  return loading;
}

export async function pickFolder(): Promise<{ id: string; name: string } | null> {
  const cfg = await drive.picker();
  await loadPickerScript();
  const g = window.google.picker;
  return new Promise((resolve) => {
    const mine = new g.DocsView(g.ViewId.FOLDERS)
      .setIncludeFolders(true)
      .setSelectFolderEnabled(true)
      .setMimeTypes("application/vnd.google-apps.folder")
      .setOwnedByMe(true);
    const shared = new g.DocsView(g.ViewId.FOLDERS)
      .setIncludeFolders(true)
      .setSelectFolderEnabled(true)
      .setMimeTypes("application/vnd.google-apps.folder")
      .setOwnedByMe(false);
    // Start on the folder from Settings when this version of the picker can.
    for (const v of [mine, shared]) {
      try {
        if (cfg.folder_id && typeof v.setFileIds === "function") v.setFileIds(cfg.folder_id);
      } catch {
        /* older picker */
      }
    }
    const picker = new g.PickerBuilder()
      .setTitle("Pick the folder to export to")
      .addView(mine)
      .addView(shared)
      .setOAuthToken(cfg.access_token)
      .setDeveloperKey(cfg.api_key)
      .setAppId(cfg.app_id)
      .setOrigin(window.location.protocol + "//" + window.location.host)
      .setCallback((data: any) => {
        const action = data[g.Response.ACTION];
        if (action === g.Action.PICKED) {
          const doc = data[g.Response.DOCUMENTS][0];
          resolve({ id: doc[g.Document.ID], name: doc[g.Document.NAME] });
        } else if (action === g.Action.CANCEL) {
          resolve(null);
        }
      })
      .build();
    picker.setVisible(true);
  });
}
