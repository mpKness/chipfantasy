import { useMemo } from "react";
import { Row } from "../api";
import { Badge, Empty, Loading, Section } from "../components/States";
import { fmt, num, str, useDataset } from "../hooks";

const SCENARIOS = [
  { key: "all_play", label: "All-play", unit: "exp. W", help: "Expected wins from playing every team every week" },
  { key: "best_lineup", label: "Best lineup", unit: "W", help: "Wins if it had started its best possible lineup" },
  { key: "both_best", label: "Both best", unit: "W", help: "Wins if both teams had started their best lineups" },
  { key: "schedule", label: "Avg schedule", unit: "W", help: "Average wins over all 12 teams' schedules" },
  { key: "points", label: "Points for", unit: "pts", help: "Points scored, ignoring wins" },
];

const VERDICT_KIND: Record<string, string> = {
  Robbed: "bad",
  Lucky: "good",
  "Earned it": "good-soft",
  Bubble: "neutral",
  Fair: "neutral",
};

function Cell({ r, k, cut }: { r: Row; k: string; cut: number }) {
  const seed = r[`${k}_seed`];
  if (seed === null || seed === undefined) return <td className="muted">–</td>;
  const s = num(seed);
  const moved = num(r.seed) - s; // positive = better seed than in reality
  const inNow = s <= cut;
  return (
    <td className={"whatif-cell " + (inNow ? "in" : "out")} title={`${fmt(r[`${k}_value`])}`}>
      <strong>{s}</strong>
      {moved !== 0 && <span className="small"> {moved > 0 ? `▲${moved}` : `▼${-moved}`}</span>}
      <div className="small muted">{fmt(r[`${k}_value`], k === "points" ? 0 : 1)}</div>
    </td>
  );
}

export default function WhatIf() {
  const { rows, error, loading } = useDataset("whatif");
  const teams = useMemo(() => [...(rows ?? [])].sort((a, b) => num(a.seed) - num(b.seed)), [rows]);
  if (loading) return <Loading />;
  if (!teams.length) return <Empty error={error} />;
  const cut = teams.filter((t) => num(t.made_playoffs) === 1).length;
  const shown = SCENARIOS.filter((s) => teams.some((t) => t[`${s.key}_seed`] !== null && t[`${s.key}_seed`] !== undefined));
  const robbed = teams.filter((t) => t.verdict === "Robbed");
  const lucky = teams.filter((t) => t.verdict === "Lucky");

  return (
    <>
      {(robbed.length > 0 || lucky.length > 0) && (
        <div className="whatif-callouts">
          {robbed.map((t) => (
            <div className="award" key={str(t.team_name)}>
              <span className="award-icon">🚨</span>
              <div>
                <strong>{str(t.team_name)} got robbed.</strong>
                <div className="muted small">{str(t.note)}</div>
              </div>
            </div>
          ))}
          {lucky.map((t) => (
            <div className="award" key={str(t.team_name)}>
              <span className="award-icon">🍀</span>
              <div>
                <strong>{str(t.team_name)} snuck in.</strong>
                <div className="muted small">{str(t.note)}</div>
              </div>
            </div>
          ))}
        </div>
      )}
      <Section
        title="What-if seeding"
        note={`Each column re-ranks the regular season a different way and takes the top ${cut}. Shaded = in the playoffs.`}
      >
        <div className="legend">
          {shown.map((s) => (
            <span key={s.key}>
              <strong>{s.label}:</strong> {s.help}
            </span>
          ))}
        </div>
        <div className="table-scroll">
          <table className="whatif">
            <thead>
              <tr>
                <th>Seed</th>
                <th>Team</th>
                <th>Record</th>
                {shown.map((s) => (
                  <th key={s.key} title={s.help}>
                    {s.label}
                  </th>
                ))}
                <th>In under</th>
                <th>Verdict</th>
              </tr>
            </thead>
            <tbody>
              {teams.map((t, i) => (
                <tr key={str(t.team_name)} className={i === cut - 1 ? "cutline" : ""}>
                  <td className="num">{num(t.seed)}</td>
                  <td>
                    <strong>{str(t.team_name)}</strong>
                    {str(t.playoff_result) && str(t.playoff_result) !== "Missed playoffs" && (
                      <div className="small muted">{str(t.playoff_result)}</div>
                    )}
                  </td>
                  <td className="num">
                    {num(t.wins)}-{num(t.losses)}
                    {num(t.ties) ? `-${num(t.ties)}` : ""}
                  </td>
                  {shown.map((s) => (
                    <Cell key={s.key} r={t} k={s.key} cut={cut} />
                  ))}
                  <td className="num">
                    {num(t.scenarios_in)} of {shown.length}
                  </td>
                  <td title={str(t.note)}>
                    {str(t.verdict) && <Badge kind={VERDICT_KIND[str(t.verdict)] ?? "neutral"}>{str(t.verdict)}</Badge>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted small">
          The arrows show how many spots a team moves from its real seed. Ties in any column go to points for, like the
          real standings. Robbed: missed but in under most rankings. Lucky: made it but out under most. Hover a verdict
          for the details.
        </p>
      </Section>
    </>
  );
}
