import { useMemo, useState } from "react";
import { Row } from "../../api";
import { Empty, Loading, Section } from "../../components/States";
import { num, str, useDataset } from "../../hooks";

const UNITS: Record<string, (v: number) => string> = {
  "Longest win streak": (v) => `${v} in a row`,
  "Longest losing streak": (v) => `${v} in a row`,
  "Biggest blowout": (v) => `by ${v.toFixed(2)}`,
  "Closest game": (v) => `by ${v.toFixed(2)}`,
};
// Seasons are ranked by win % but read better as a record ("13-1").
const value = (r: Row) =>
  /^(Best|Worst) regular season$/.test(str(r.category))
    ? str(r.detail).split(",")[0]
    : (UNITS[str(r.category)] ?? ((v: number) => v.toFixed(2)))(num(r.value));

function Who({ r }: { r: Row }) {
  return (
    <span title={[r.team_name, r.opponent_team].filter(Boolean).map(str).join(" vs ")}>
      <strong>{str(r.manager)}</strong>
      {r.opponent ? ` vs ${str(r.opponent)}` : ""}
    </span>
  );
}

const when = (r: Row) => {
  if (str(r.category).includes("streak")) return str(r.detail);
  return `${str(r.year)}${r.week ? ` wk ${num(r.week)}` : ""}${r.detail ? ` · ${str(r.detail)}` : ""}`;
};

export default function RecordBook() {
  const { rows, error, loading } = useDataset("records");
  const [all, setAll] = useState(false);
  const groups = useMemo(() => {
    const by = new Map<string, Row[]>();
    for (const r of rows ?? []) by.set(str(r.category), [...(by.get(str(r.category)) ?? []), r]);
    return [...by];
  }, [rows]);
  if (loading) return <Loading />;
  if (!groups.length) return <Empty error={error} />;
  return (
    <Section
      title="Record book"
      note={
        <button onClick={() => setAll(!all)}>{all ? "Show top 3" : "Show top 10"}</button>
      }
    >
      <p className="muted small">
        Regular season and playoffs, without consolation and placement games. Whole-season records only count finished
        regular seasons. Hover a name for the team names.
      </p>
      <div className="record-grid">
        {groups.map(([category, rs]) => (
          <div className="record-card" key={category}>
            <h3>{category}</h3>
            <div className="record-top">{value(rs[0])}</div>
            <div>
              <Who r={rs[0]} />
            </div>
            <div className="muted small">{when(rs[0])}</div>
            <ol start={2}>
              {rs.slice(1, all ? 10 : 3).map((r) => (
                <li key={num(r.rank)}>
                  <span className="record-value">{value(r)}</span> <Who r={r} />
                  <div className="muted small">{when(r)}</div>
                </li>
              ))}
            </ol>
          </div>
        ))}
      </div>
    </Section>
  );
}
