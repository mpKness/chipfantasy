import { useMemo, useState } from "react";
import DataTable, { col } from "../components/DataTable";
import TeamBars from "../components/TeamBars";
import { Badge, Empty, Loading, Section, Select } from "../components/States";
import { fmt, num, signed, str, uniq, useDataset } from "../hooks";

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
