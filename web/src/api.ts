export type Row = Record<string, string | number | null>;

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

export interface Status {
  league_id: string;
  cookie: { set: boolean; updated: number | null };
  datasets: Record<string, { step: string; exists: boolean; updated: number | null }>;
  steps: { id: string; label: string }[];
  refresh: RefreshSnapshot;
}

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
  status: () => request<Status>("GET", "/api/status"),
  data: (name: string) => request<Row[]>("GET", `/api/data/${name}`),
  startRefresh: (steps: string[]) => request<RefreshSnapshot>("POST", "/api/refresh", { steps }),
  refresh: (since: number) => request<RefreshSnapshot>("GET", `/api/refresh?since=${since}`),
  cancelRefresh: () => request<RefreshSnapshot>("POST", "/api/refresh/cancel"),
  setCookie: (cookie: string) => request<Status>("POST", "/api/cookie", { cookie }),
  testCookie: () => request<{ ok: boolean; message: string }>("POST", "/api/cookie/test"),
  setLeague: (league_id: string) => request<Status>("POST", "/api/settings", { league_id }),
};
