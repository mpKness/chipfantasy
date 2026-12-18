import { useMemo, useState } from "react";
import { Row } from "../api";
import DataTable, { col } from "../components/DataTable";
import Heatmap from "../components/Heatmap";
import TeamBars from "../components/TeamBars";
import { Badge, Empty, Loading, Section, Select } from "../components/States";
import { fmt, num, signed, str, useDataset } from "../hooks";

interface Standing {
  team: string; w: number; l: number; t: number; pf: number; pa: number; proj: number; beatProj: number; games: number;
}

// Files from before the status column wrote unplayed weeks as 0-0 ties.
const status = (m: Row): string =>
  str(m.status) || (num(m.team1_points) === 0 && num(m.team2_points) === 0 ? "not_started" : "final");
const isPlayoffs = (m: Row) => num(m.is_playoffs) === 1;
// Same rule as records.counts_toward_record in the scripts.
const counts = (m: Row) => status(m) === "final" && !isPlayoffs(m);
const STATUS_LABEL: Record<string, string> = { not_started: "Not started", in_progress: "In progress" };

function standings(rows: Row[]): Row[] {
  const by: Record<string, Standing> = {};
  const get = (t: string) => (by[t] ??= { team: t, w: 0, l: 0, t: 0, pf: 0, pa: 0, proj: 0, beatProj: 0, games: 0 });
  for (const m of rows.filter(counts)) {
    const sides: [string, string][] = [["team1", "team2"], ["team2", "team1"]];
    for (const [me, opp] of sides) {
      const s = get(str(m[me]));
      const pts = num(m[`${me}_points`]);
      s.games++;
      s.pf += pts;
      s.pa += num(m[`${opp}_points`]);
      if (m[`${me}_projected`] !== null) {
        s.proj += num(m[`${me}_projected`]);
        if (pts > num(m[`${me}_projected`])) s.beatProj++;
      }
      if (m.winner === "TIE") s.t++;
      else if (m.winner === m[me]) s.w++;
      else s.l++;
    }
  }
  return Object.values(by)
    .sort((a, b) => b.w + b.t / 2 - (a.w + a.t / 2) || b.pf - a.pf)
    .map((s, i) => ({
      rank: i + 1,
      team: s.team,
      record: `${s.w}-${s.l}${s.t ? `-${s.t}` : ""}`,
      wins: s.w + s.t / 2,
      pf: +s.pf.toFixed(1),
      pa: +s.pa.toFixed(1),
      avg: +(s.pf / s.games).toFixed(1),
      vs_proj: +(s.pf - s.proj).toFixed(1),
      beat_proj: `${s.beatProj}/${s.games}`,
    }));
}

const record = (w: unknown, l: unknown, t: unknown) => `${num(w)}-${num(l)}${num(t) ? `-${num(t)}` : ""}`;

function Luck() {
  const luck = useDataset("luck");
  const sched = useDataset("schedules");
  const grid = useMemo(() => {
    const by: Record<string, Row> = {};
    for (const r of sched.rows ?? []) by[`${r.team_name}|${r.schedule_of}`] = r;
    return by;
  }, [sched.rows]);
  if (!luck.rows?.length) return null;
  const teams = luck.rows.map((r) => str(r.team_name)).sort((a, b) => a.localeCompare(b));
  const actualWins = Object.fromEntries(luck.rows.map((r) => [str(r.team_name), num(r.wins) + num(r.ties) / 2]));
  return (
    <>
      <Section
        title="Luck"
        note="Actual wins minus all-play expected wins: how often your score would have won if you'd played every team every week."
      >
        <TeamBars
          mode="diverging"
          valueLabel="Luck (wins)"
          digits={2}
          data={luck.rows.map((r) => ({
            team: str(r.team_name),
            value: num(r.luck),
            detail: `${record(r.wins, r.losses, r.ties)} actual · ${record(r.all_play_wins, r.all_play_losses, r.all_play_ties)} all-play · ${fmt(r.expected_wins, 2)} expected wins`,
          }))}
        />
        <DataTable
          rows={luck.rows}
          search={false}
          csvName="luck"
          initialSort={[{ id: "luck", desc: true }]}
          columns={[
            col("team_name", "Team"),
            { ...col("wins", "Record", { cell: (_v, r) => record(r.wins, r.losses, r.ties) }) },
            col("all_play_wins", "All-play", { cell: (_v, r) => record(r.all_play_wins, r.all_play_losses, r.all_play_ties) }),
            col("all_play_pct", "All-play %", { numeric: true, cell: (v) => fmt(v) }),
            col("expected_wins", "Expected W", { numeric: true, cell: (v) => fmt(v, 2) }),
            col("luck", "Luck", { numeric: true, cell: (v) => <span className={num(v) >= 0 ? "pos" : "neg"}>{signed(v, 2)}</span> }),
            col("schedule_luck", "Schedule luck", { numeric: true, cell: (v) => <span className={num(v) >= 0 ? "pos" : "neg"}>{signed(v, 2)}</span> }),
            col("close_wins", "Close games", { numeric: true, cell: (_v, r) => `${num(r.close_wins)}-${num(r.close_losses)}` }),
            col("high_score_weeks", "Top score", { numeric: true }),
            col("low_score_weeks", "Low score", { numeric: true }),
            col("avg_points", "Avg", { numeric: true, cell: (v) => fmt(v) }),
            col("points_stdev", "Swing (±)", { numeric: true, cell: (v) => fmt(v) }),
          ]}
        />
        <p className="muted small">
          Close games: decided by under 10 points. Top / low score: weeks with the league's highest or lowest score.
          Swing: standard deviation of weekly score (lower is steadier).
        </p>
      </Section>
      {sched.rows?.length ? (
        <Section
          title="Schedule swap"
          note="Each row's record if it had played the column team's schedule. Outlined: the real one. Blue: better than real, red: worse."
        >
          <Heatmap
            rows={teams}
            cols={teams}
            rowLabel="Team ↓ with schedule of →"
            colLabel={(c) => <span title={c}>{c.length > 10 ? c.slice(0, 9) + "…" : c}</span>}
            cell={(r, c) => {
              const x = grid[`${r}|${c}`];
              if (!x) return undefined;
              const w = num(x.wins) + num(x.ties) / 2;
              return {
                value: w - actualWins[r],
                label: record(x.wins, x.losses, x.ties),
                title: `${r} with ${c}'s schedule: ${record(x.wins, x.losses, x.ties)}`,
                mark: r === c,
              };
            }}
          />
        </Section>
      ) : null}
    </>
  );
}

export default function Matchups() {
  const { rows, error, loading } = useDataset("matchups");
  const weeks = useMemo(() => [...new Set((rows ?? []).map((r) => num(r.week)))].sort((a, b) => a - b), [rows]);
  const [week, setWeek] = useState<string>("");
  const table = useMemo(() => standings(rows ?? []), [rows]);
  if (loading) return <Loading />;
  if (!rows?.length) return <Empty error={error} />;
  const shownWeek = week || String(weeks[weeks.length - 1]);
  const games = rows.filter((r) => String(r.week) === shownWeek);
  const leftWeeks = [...new Set(rows.filter((r) => !counts(r)).map((r) => num(r.week)))].sort((a, b) => a - b);
  const why = [
    rows.some(isPlayoffs) && "playoffs",
    rows.some((r) => status(r) !== "final") && "not over yet",
  ].filter(Boolean);
  const standingsNote =
    "Regular-season games that are over. Ties count as half a win." +
    (leftWeeks.length ? ` Left out: week ${leftWeeks.join(", ")} (${why.join(", ")}).` : "");

  return (
    <>
      <Section
        title={`Week ${shownWeek}`}
        note={<Select label="Week" value={shownWeek} options={weeks.map(String)} onChange={setWeek} allLabel={null} />}
      >
        <div className="games">
          {games.map((g) => (
            <div className="game" key={str(g.matchup_index)}>
              {(STATUS_LABEL[status(g)] || isPlayoffs(g)) && (
                <div className="game-status">
                  {STATUS_LABEL[status(g)] && <Badge kind="neutral">{STATUS_LABEL[status(g)]}</Badge>}{" "}
                  {isPlayoffs(g) && <Badge kind="neutral">Playoffs</Badge>}
                </div>
              )}
              {(["team1", "team2"] as const).map((t) => {
                const won = status(g) === "final" && g.winner === g[t];
                const pts = num(g[`${t}_points`]);
                const proj = g[`${t}_projected`];
                return (
                  <div className={"side" + (won ? " won" : "")} key={t}>
                    <span className="team">{str(g[t])}</span>
                    <span className="pts">{fmt(pts, 2)}</span>
                    <span className="proj muted">
                      {proj !== null && <>proj {fmt(proj, 2)} ({signed(pts - num(proj))})</>}
                    </span>
                  </div>
                );
              })}
            </div>
          ))}
        </div>
      </Section>
      <Section title="Standings" note={standingsNote}>
        <DataTable
          rows={table}
          search={false}
          initialSort={[{ id: "rank", desc: false }]}
          csvName="standings"
          columns={[
            col("rank", "#", { numeric: true }),
            col("team", "Team"),
            { ...col("record", "Record"), sortingFn: (a, b) => num(a.original.wins) - num(b.original.wins) },
            col("pf", "Points for", { numeric: true, cell: (v) => fmt(v) }),
            col("pa", "Points against", { numeric: true, cell: (v) => fmt(v) }),
            col("avg", "Avg / week", { numeric: true, cell: (v) => fmt(v) }),
            col("vs_proj", "vs projection", { numeric: true, cell: (v) => <span className={num(v) >= 0 ? "pos" : "neg"}>{signed(v)}</span> }),
            col("beat_proj", "Weeks beat proj."),
          ]}
        />
      </Section>
      <Luck />
    </>
  );
}
