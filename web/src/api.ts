export type Row = Record<string, string | number | null>;

/** True in the read-only copy published to Cloudflare (npm run build:viewer). */
export const VIEWER = import.meta.env.MODE === "viewer";

export type StepState = "waiting" | "running" | "done" | "warning" | "failed" | "skipped" | "cancelled";
export type RefreshState = "idle" | "running" | "done" | "warning" | "failed" | "login" | "cancelled";

export interface RefreshSnapshot {
  state: RefreshState;
  steps: { id: string; label: string; state: StepState; seconds: number | null }[];
  log: string[];
  log_total: number;
  started: number | null;
  finished: number | null;
  message: string;
}

export interface PublishSnapshot extends Omit<RefreshSnapshot, "state"> {
  state: "idle" | "running" | "done" | "failed";
  url: string;
}

export type PublishMethod = "direct" | "github";

export interface PublishInfo {
  method: PublishMethod;
  account_id: string;
  token_set: boolean;
  project: string;
  domain: string;
  url: string;
  pages_url: string;
  last: number | null;
  missing: string[];
  job: PublishSnapshot;
}

export interface Status {
  league_id: string;
  cookie: { set: boolean; updated: number | null };
  datasets: Record<string, { step: string; exists: boolean; updated: number | null; file?: string }>;
  steps: { id: string; label: string }[];
  refresh: RefreshSnapshot;
  publish?: PublishInfo;
  /** Viewer only: when this copy was published. */
  published?: number;
}

const idle: RefreshSnapshot = { state: "idle", steps: [], log: [], log_total: 0, started: null, finished: null, message: "" };

// The viewer has no server: data/status.json and data/<name>.json sit next to index.html.
const viewerApi = {
  status: async (): Promise<Status> => {
    const s = await request<{ league_id: string; published: number; datasets: Status["datasets"] }>("GET", "data/status.json");
    return { ...s, cookie: { set: true, updated: null }, steps: [], refresh: idle };
  },
  data: async (name: string): Promise<Row[]> => {
    try {
      return await request<Row[]>("GET", `data/${name}.json`);
    } catch {
      throw new Error("No data yet: this hasn't been published.");
    }
  },
};

async function request<T>(method: string, url: string, body?: unknown): Promise<T> {
  const res = await fetch(url, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const j = await res.json();
      if (j.detail) msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* not JSON */
    }
    throw new Error(msg);
  }
  return res.json();
}

export const api = {
  status: VIEWER ? viewerApi.status : () => request<Status>("GET", "/api/status"),
  data: VIEWER ? viewerApi.data : (name: string) => request<Row[]>("GET", `/api/data/${name}`),
  startRefresh: (steps: string[]) => request<RefreshSnapshot>("POST", "/api/refresh", { steps }),
  refresh: (since: number) => request<RefreshSnapshot>("GET", `/api/refresh?since=${since}`),
  cancelRefresh: () => request<RefreshSnapshot>("POST", "/api/refresh/cancel"),
  setCookie: (cookie: string) => request<Status>("POST", "/api/cookie", { cookie }),
  testCookie: () => request<{ ok: boolean; message: string }>("POST", "/api/cookie/test"),
  setLeague: (league_id: string) => request<Status>("POST", "/api/settings", { league_id }),
  startPublish: () => request<PublishSnapshot>("POST", "/api/publish"),
  publish: (since: number) => request<PublishSnapshot>("GET", `/api/publish?since=${since}`),
  setCloudflare: (body: { account_id: string; project: string; domain: string; api_token: string; method: PublishMethod }) =>
    request<Status>("POST", "/api/settings/cloudflare", body),
};
