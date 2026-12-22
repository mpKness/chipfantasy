import { Row } from "../../api";
import { num } from "../../hooks";

/** 9-5, or 9-4-1 with a tie. */
export const record = (r: Row) => `${num(r.wins)}-${num(r.losses)}${num(r.ties) ? `-${num(r.ties)}` : ""}`;

/** 0.643 → 64.3% */
export const pct = (v: unknown) => (v === null || v === undefined ? "" : `${(num(v) * 100).toFixed(1)}%`);
