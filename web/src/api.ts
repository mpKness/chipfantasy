export type Row = Record<string, string | number | null>;

/** The season picker's "All time" choice, with its own files and tabs. */
export const ALL_TIME = "all";

/** True in the read-only copy published to Cloudflare (npm run build:viewer). */
export const VIEWER = import.meta.env.MODE === "viewer";

export type StepState = "waiting" | "running" | "done" | "warning" | "failed" | "skipped" | "cancelled";
export type RefreshState = "idle" | "running" | "done" | "warning" | "failed" | "login" | "cancelled";

export interface RefreshSnapshot {
  state: RefreshState;
  steps: { id: string; label: string; state: StepState; seconds: number | null; season?: string }[];
  log: string[];
  log_total: number;
  started: number | null;
  finished: number | null;
  message: string;
  /** The season being refreshed, e.g. "2026". */
  season?: string | null;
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

export type Datasets = Record<string, { step: string; exists: boolean; updated: number | null; file?: string }>;

export interface SeasonInfo {
  year: string;
  league_id: string;
  current: boolean;
  playoff_start_week?: number;
  has_data?: boolean;
}

export interface Status {
  league_id: string;
  /** The current season (the default in the season picker). */
  season: string;
  /** Newest first. */
  seasons: SeasonInfo[];
  /** Whether the all-time files exist. */
  alltime?: boolean;
  cookie: { set: boolean; updated: number | null };
  /** The files of the season that was asked for. */
  datasets: Datasets;
  steps: { id: string; label: string }[];
  refresh: RefreshSnapshot;
  publish?: PublishInfo;
  /** Viewer only: when this copy was published. */
  published?: number;
}

const idle: RefreshSnapshot = { state: "idle", steps: [], log: [], log_total: 0, started: null, finished: null, message: "" };

interface PublishedStatus {
  league_id: string;
  published: number;
  datasets: Datasets;
  season?: string;
  seasons?: (SeasonInfo & { datasets: Datasets })[];
  alltime?: { datasets: Datasets } | null;
}

// The viewer has no server: data/status.json sits next to index.html, with each season's
// files in data/<year>/ (copies published before seasons existed only have data/<name>.json).
let published: Promise<PublishedStatus> | null = null;
const viewerApi = {
  status: async (season?: string): Promise<Status> => {
    published ??= request<PublishedStatus>("GET", "data/status.json");
    const s = await published;
    const seasons = s.seasons ?? [];
    const picked = seasons.find((x) => x.year === season) ?? seasons.find((x) => x.year === s.season);
    return {
      league_id: picked?.league_id ?? s.league_id,
      season: s.season ?? "",
      seasons: seasons.map(({ datasets: _d, ...info }) => ({ ...info, has_data: true })),
      alltime: Boolean(s.alltime),
      datasets: (season === ALL_TIME ? s.alltime?.datasets : picked?.datasets) ?? s.datasets,
      published: s.published,
      cookie: { set: true, updated: null },
      steps: [],
      refresh: idle,
    };
  },
  data: async (name: string, season?: string): Promise<Row[]> => {
    try {
      return await request<Row[]>("GET", season ? `data/${season}/${name}.json` : `data/${name}.json`);
    } catch {
      if (season === ALL_TIME) throw new Error("No all-time stats have been published.");
      throw new Error(season ? `No ${season} data has been published.` : "No data yet: this hasn't been published.");
    }
  },
};

/** Year and league ID from a Yahoo league address, like
 * football.fantasysports.yahoo.com/2025/f1/418123/4 (a past season) or …/f1/199661 (the current one). */
export function parseLeagueLink(text: string): { year?: string; league_id?: string } {
  const t = text.trim();
  if (/^\d+$/.test(t)) return { league_id: t };
  const m = t.match(/(?:\/(\d{4}))?\/f1\/(\d+)/);
  return m ? { year: m[1], league_id: m[2] } : {};
}

const q = (season?: string) => (season ? `?season=${encodeURIComponent(season)}` : "");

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
  status: VIEWER ? viewerApi.status : (season?: string) => request<Status>("GET", `/api/status${q(season)}`),
  data: VIEWER
    ? viewerApi.data
    : (name: string, season?: string) => request<Row[]>("GET", `/api/data/${name}${q(season)}`),
  startRefresh: (steps: string[], seasons: string[]) =>
    request<RefreshSnapshot>("POST", "/api/refresh", { steps, seasons }),
  refresh: (since: number) => request<RefreshSnapshot>("GET", `/api/refresh?since=${since}`),
  cancelRefresh: () => request<RefreshSnapshot>("POST", "/api/refresh/cancel"),
  setCookie: (cookie: string) => request<Status>("POST", "/api/cookie", { cookie }),
  testCookie: () => request<{ ok: boolean; message: string }>("POST", "/api/cookie/test"),
  setLeague: (body: { league_id: string; season: string; playoff_start_week: number }) =>
    request<Status>("POST", "/api/settings", body),
  saveSeason: (body: { year: string; league_id: string; playoff_start_week: number }) =>
    request<Status>("POST", "/api/settings/seasons", body),
  removeSeason: (year: string) => request<Status>("DELETE", `/api/settings/seasons/${encodeURIComponent(year)}`),
  /** Say who managed a team in a season (team = its id, or its name); "" goes back to Yahoo's name. */
  setManager: (body: { year: string; team: string; manager: string }) => request<Row[]>("POST", "/api/managers", body),
  startPublish: () => request<PublishSnapshot>("POST", "/api/publish"),
  publish: (since: number) => request<PublishSnapshot>("GET", `/api/publish?since=${since}`),
  setCloudflare: (body: { account_id: string; project: string; domain: string; api_token: string; method: PublishMethod }) =>
    request<Status>("POST", "/api/settings/cloudflare", body),
};
