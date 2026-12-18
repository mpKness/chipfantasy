import { useMemo, useState } from "react";
import { Row } from "../api";
import DataTable, { col } from "../components/DataTable";
import Heatmap from "../components/Heatmap";
import TeamBars from "../components/TeamBars";
import { Badge, Empty, Loading, Section, Select } from "../components/States";
import { fmt, num, signed, str, uniq, useDataset } from "../hooks";

const POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"];

function Lineups() {
  const luck = useDataset("luck");
  const weeks = useDataset("lineups");
  const positions = useDataset("positions");
  const calls = useMemo(
    () => (weeks.rows ?? []).filter((r) => num(r.worst_call_points) > 0),
    [weeks.rows],
  );
  const pos = useMemo(() => {
    const by: Record<string, Row> = {};
    for (const r of positions.rows ?? []) by[`${r.team_name}|${r.position}`] = r;
    return by;
  }, [positions.rows]);
  if (!luck.rows?.length) return null;
  const teams = luck.rows.map((r) => str(r.team_name)).sort((a, b) => a.localeCompare(b));
  const worst = [...luck.rows].sort((a, b) => num(a.worst_manager_rank) - num(b.worst_manager_rank))[0];
  const rec = (r: Row, p: string) =>
    `${num(r[`${p}wins`])}-${num(r[`${p}losses`])}${num(r[`${p}ties`]) ? `-${num(r[`${p}ties`])}` : ""}`;
  const cols = POSITIONS.filter((p) => (positions.rows ?? []).some((r) => r.position === p));
  return (
    <>
      <Section
        title="Points left on the bench"
        note="The best lineup each roster allowed that week (bench players included, IR not) minus what was started, summed over the season."
      >
        {worst && num(worst.wins_left_on_bench) > 0 && (
          <div className="award">
            <span className="award-icon" aria-hidden>🪑</span>
            <div>
              <strong>Worst manager award: {str(worst.team_name)}</strong>
              <div className="muted">
                Went {rec(worst, "")} but would have been {rec(worst, "best_lineup_")} starting the best lineup every week:{" "}
                {fmt(worst.wins_left_on_bench)} wins and {fmt(worst.bench_points_lost)} points left on the bench.
              </div>
            </div>
          </div>
        )}
        <TeamBars
          mode="magnitude"
          valueLabel="Bench points lost"
          data={luck.rows.map((r) => ({
            team: str(r.team_name),
            value: num(r.bench_points_lost),
            detail: `${fmt(r.lineup_efficiency)}% efficient · ${num(r.perfect_lineups)} perfect weeks · ${num(r.losses_lineup_cost)} losses the best lineup would have won`,
          }))}
        />
        <DataTable
          rows={luck.rows}
          search={false}
          csvName="lineup_efficiency"
          initialSort={[{ id: "worst_manager_rank", desc: false }]}
          columns={[
            col("worst_manager_rank", "Worst #", { numeric: true }),
            col("team_name", "Team"),
            col("wins", "Record", { cell: (_v, r) => rec(r, "") }),
            col("best_lineup_wins", "Best-lineup record", { cell: (_v, r) => rec(r, "best_lineup_") }),
            col("wins_left_on_bench", "Wins left", { numeric: true, cell: (v) => fmt(v) }),
            col("both_best_wins", "Both at best", { cell: (_v, r) => rec(r, "both_best_") }),
            col("points", "Scored", { numeric: true, cell: (v) => fmt(v) }),
            col("optimal_points", "Best possible", { numeric: true, cell: (v) => fmt(v) }),
            col("bench_points_lost", "Left on bench", { numeric: true, cell: (v) => fmt(v) }),
            col("lineup_efficiency", "Efficiency %", { numeric: true, cell: (v) => fmt(v) }),
            col("perfect_lineups", "Perfect weeks", { numeric: true }),
            col("losses_lineup_cost", "Losses it cost", { numeric: true }),
          ]}
        />
        <p className="muted small">
          Best-lineup record: your real score plus what the best lineup would have added, against your opponent's real
          score. Both at best: both teams' best lineups against each other. Worst # 1 left the most wins on the bench.
        </p>
      </Section>
      {calls.length > 0 && (
        <Section title="Worst start/sit calls" note="A benched player who outscored a starter he could have replaced.">
          <DataTable
            rows={calls}
            csvName="lineup_calls"
            pageSize={20}
            initialSort={[{ id: "worst_call_points", desc: true }]}
            columns={[
              col("week", "Wk", { numeric: true }),
              col("team_name", "Team"),
              col("slot", "Slot"),
              col("started_player", "Started"),
              col("started_points", "Pts", { numeric: true, cell: (v) => fmt(v, 2) }),
              col("benched_player", "Benched"),
              col("benched_points", "Pts", { numeric: true, cell: (v) => fmt(v, 2) }),
              col("worst_call_points", "Cost", { numeric: true, cell: (v) => <span className="neg">{signed(-num(v), 2)}</span> }),
              col("result", "Result", {
                cell: (v, r) => (
                  <>
                    {str(v)} {fmt(r.points, 1)}–{fmt(r.opponent_points, 1)}{" "}
                    {num(r.lost_to_lineup) === 1 && <Badge kind="bad">Cost the game</Badge>}
                  </>
                ),
              }),
            ]}
          />
        </Section>
      )}
      {cols.length > 0 && (
        <Section
          title="Points by position"
          note="Started points per week at each position minus the league average. Blue: stronger than average, red: weaker."
        >
          <Heatmap
            rows={teams}
            cols={cols}
            rowLabel="Team"
            cell={(t, p) => {
              const x = pos[`${t}|${p}`];
              if (!x) return undefined;
              return {
                value: num(x.vs_league),
                label: signed(Math.abs(num(x.vs_league)) < 0.05 ? 0 : x.vs_league),
                title: `${t} ${p}: ${fmt(x.points_per_week)} per week (league ${fmt(x.league_avg_per_week)}), rank ${num(x.rank)}`,
              };
            }}
          />
        </Section>
      )}
    </>
  );
}

export default function Players() {
  const { rows, error, loading } = useDataset("players");
  const [week, setWeek] = useState("");
  const [team, setTeam] = useState("");
  const [pos, setPos] = useState("");
  const [starters, setStarters] = useState(true);

  const opts = useMemo(
    () => ({
      weeks: uniq(rows ?? [], "week"),
      teams: uniq(rows ?? [], "team_name"),
      positions: uniq(rows ?? [], "primary_pos"),
    }),
    [rows],
  );

  const filtered = useMemo(
    () =>
      (rows ?? []).filter(
        (r) =>
          (!week || String(r.week) === week) &&
          (!team || r.team_name === team) &&
          (!pos || r.primary_pos === pos) &&
          (!starters || num(r.was_starter) === 1),
      ),
    [rows, week, team, pos, starters],
  );

  // Starters' actual minus projected, per team, for the chosen week/position.
  const bars = useMemo(() => {
    const by: Record<string, { pts: number; proj: number; beat: number; n: number }> = {};
    for (const r of rows ?? []) {
      if (num(r.was_starter) !== 1 || r.projected_points === null) continue;
      if ((week && String(r.week) !== week) || (pos && r.primary_pos !== pos)) continue;
      const t = (by[str(r.team_name)] ??= { pts: 0, proj: 0, beat: 0, n: 0 });
      t.pts += num(r.points);
      t.proj += num(r.projected_points);
      t.beat += num(r.beat_projection);
      t.n++;
    }
    return Object.entries(by).map(([t, s]) => ({
      team: t,
      value: s.pts - s.proj,
      detail: `${s.pts.toFixed(1)} scored vs ${s.proj.toFixed(1)} projected; ${Math.round((100 * s.beat) / s.n)}% of starts beat projection`,
    }));
  }, [rows, week, pos]);

  if (loading) return <Loading />;
  if (!rows?.length) return <Empty error={error} />;

  const scope = [week ? `week ${week}` : "season", pos].filter(Boolean).join(", ");
  return (
    <>
      <Section title="Starters vs projection" note={`Points scored by each team's starters minus Yahoo's projection (${scope}).`}>
        <TeamBars data={bars} mode="diverging" valueLabel="Actual − projected" />
      </Section>
      <Lineups />
      <Section title="Every player, every week">
        <DataTable
          rows={filtered}
          csvName="players"
          initialSort={[{ id: "points_vs_projected", desc: true }]}
          toolbar={
            <>
              <Select label="Week" value={week} options={opts.weeks} onChange={setWeek} />
              <Select label="Team" value={team} options={opts.teams} onChange={setTeam} />
              <Select label="Pos" value={pos} options={opts.positions} onChange={setPos} />
              <label className="check">
                <input type="checkbox" checked={starters} onChange={(e) => setStarters(e.target.checked)} /> Starters only
              </label>
            </>
          }
          columns={[
            col("week", "Wk", { numeric: true }),
            col("team_name", "Team"),
            col("player_name", "Player"),
            col("primary_pos", "Pos"),
            col("roster_slot", "Slot"),
            col("points", "Pts", { numeric: true, cell: (v) => fmt(v, 2) }),
            col("projected_points", "Proj", { numeric: true, cell: (v) => fmt(v, 2) }),
            col("points_vs_projected", "+/−", {
              numeric: true,
              cell: (v) => (v === null ? "" : <span className={num(v) >= 0 ? "pos" : "neg"}>{signed(v, 2)}</span>),
            }),
            col("opponent_name", "Opponent"),
            col("game_status", "Game"),
            col("injury_status", "Injury", {
              cell: (v, r) => (
                <>
                  {num(r.missed_game) === 1 && <Badge kind="bad">Missed</Badge>} {str(v)}
                </>
              ),
            }),
          ]}
        />
      </Section>
    </>
  );
}
