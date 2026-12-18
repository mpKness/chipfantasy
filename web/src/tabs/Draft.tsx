import { useMemo, useState } from "react";
import DataTable, { col } from "../components/DataTable";
import StackBars from "../components/StackBars";
import TeamBars from "../components/TeamBars";
import { Row } from "../api";
import { Badge, Empty, Loading, Section, Select } from "../components/States";
import { fmt, num, signed, str, uniq, useDataset } from "../hooks";

const VERDICT: Record<string, string> = { steal: "good", good: "good-soft", fair: "neutral", reach: "bad-soft", bust: "bad" };

function byRound(picks: Row[]): Row[] {
  const by: Record<number, Row[]> = {};
  for (const p of picks) if (num(p.is_keeper) !== 1) (by[num(p.round)] ??= []).push(p);
  return Object.entries(by).map(([round, ps]) => {
    const best = ps.reduce((a, b) => (num(b.surplus) > num(a.surplus) ? b : a));
    const pct = (f: (p: Row) => boolean) => Math.round((100 * ps.filter(f).length) / ps.length);
    return {
      round: Number(round),
      picks: ps.length,
      avg_points: +(ps.reduce((s, p) => s + num(p.season_points), 0) / ps.length).toFixed(1),
      avg_surplus: +(ps.reduce((s, p) => s + num(p.surplus), 0) / ps.length).toFixed(1),
      hit_pct: pct((p) => p.verdict === "steal" || p.verdict === "good"),
      bust_pct: pct((p) => p.verdict === "bust"),
      best_pick: `${str(best.player_name)} (${str(best.fantasy_team)}, ${signed(best.surplus, 0)})`,
    };
  });
}

const SOURCES = [
  { key: "draft_points", label: "Draft", color: "var(--series-1)" },
  { key: "keeper_points", label: "Keepers", color: "var(--series-2)" },
  { key: "pickup_points", label: "Pickups", color: "var(--series-3)" },
  { key: "trade_points", label: "Trades", color: "var(--series-4)" },
];

function Sources() {
  const { rows } = useDataset("sources");
  if (!rows?.length) return null;
  return (
    <Section
      title="Where each team's points came from"
      note="Started points by how the team got the player: drafted, kept, picked up or traded for (the latest move before that week)."
    >
      <StackBars data={rows.map((r) => ({ ...r, team: str(r.team_name) }) as Record<string, number | string>)} series={SOURCES} />
      <DataTable
        rows={rows}
        search={false}
        csvName="points_by_source"
        initialSort={[{ id: "draft_share", desc: true }]}
        columns={[
          col("team_name", "Team"),
          col("started_points", "Started pts", { numeric: true, cell: (v) => fmt(v) }),
          col("draft_share", "Draft %", { numeric: true, cell: (v) => fmt(v, 0) }),
          col("pickup_share", "Pickup %", { numeric: true, cell: (v) => fmt(v, 0) }),
          col("trade_share", "Trade %", { numeric: true, cell: (v) => fmt(v, 0) }),
          col("drafted_still_rostered", "Drafted still on team", {
            numeric: true,
            cell: (v, r) => `${num(v)} of ${num(r.drafted_players)}`,
          }),
          col("top_draft", "Top drafted"),
          col("top_pickup", "Top pickup"),
          col("top_trade", "Top trade"),
        ]}
      />
    </Section>
  );
}

export default function Draft() {
  const grades = useDataset("draft_grades");
  const picks = useDataset("draft_picks");
  const [team, setTeam] = useState("");
  const [verdict, setVerdict] = useState("");
  const teams = useMemo(() => uniq(picks.rows ?? [], "fantasy_team"), [picks.rows]);
  const shownPicks = useMemo(
    () => (picks.rows ?? []).filter((p) => (!team || p.fantasy_team === team) && (!verdict || p.verdict === verdict)),
    [picks.rows, team, verdict],
  );

  const rounds = useMemo(() => byRound(picks.rows ?? []), [picks.rows]);
  if (grades.loading || picks.loading) return <Loading />;
  if (!grades.rows?.length) return <Empty error={grades.error} />;

  return (
    <>
      <Section title="Draft score" note="Sum of each pick's value over what that draft slot usually returned. Keepers left out.">
        <TeamBars
          mode="diverging"
          valueLabel="Draft score"
          data={grades.rows.map((g) => ({ team: str(g.team), value: num(g.draft_score), detail: `Grade ${str(g.grade)} · best: ${str(g.best_pick)}` }))}
        />
      </Section>
      <Section title="Grades" note="Click a team to see its picks below.">
        <DataTable
          rows={grades.rows}
          search={false}
          csvName="draft_grades"
          initialSort={[{ id: "rank", desc: false }]}
          onRowClick={(r) => setTeam(team === r.team ? "" : str(r.team))}
          selected={(r) => r.team === team}
          columns={[
            col("rank", "#", { numeric: true }),
            col("team", "Team"),
            col("grade", "Grade", { cell: (v) => <strong>{str(v)}</strong> }),
            col("draft_score", "Score", { numeric: true, cell: (v) => <span className={num(v) >= 0 ? "pos" : "neg"}>{signed(v)}</span> }),
            col("steals", "Steals", { numeric: true }),
            col("busts", "Busts", { numeric: true }),
            col("season_points_drafted", "Pts drafted", { numeric: true, cell: (v) => fmt(v) }),
            col("best_pick", "Best pick"),
            col("worst_pick", "Worst pick"),
          ]}
        />
      </Section>
      {rounds.length > 0 && (
        <Section title="Hits by round" note="How each round of this draft paid off. Hit: a steal or good pick. Keepers left out.">
          <DataTable
            rows={rounds}
            search={false}
            pageSize={30}
            csvName="draft_rounds"
            initialSort={[{ id: "round", desc: false }]}
            columns={[
              col("round", "Round", { numeric: true }),
              col("picks", "Picks", { numeric: true }),
              col("avg_points", "Avg season pts", { numeric: true, cell: (v) => fmt(v) }),
              col("avg_surplus", "Avg surplus", { numeric: true, cell: (v) => <span className={num(v) >= 0 ? "pos" : "neg"}>{signed(v)}</span> }),
              col("hit_pct", "Hit %", { numeric: true }),
              col("bust_pct", "Bust %", { numeric: true }),
              col("best_pick", "Best pick"),
            ]}
          />
        </Section>
      )}
      <Sources />
      {picks.rows && (
        <Section title={team ? `${team}'s picks` : "Every pick"}>
          <DataTable
            rows={shownPicks}
            csvName="draft_picks"
            pageSize={200}
            initialSort={[{ id: "overall_pick", desc: false }]}
            toolbar={
              <>
                <Select label="Team" value={team} options={teams} onChange={setTeam} />
                <Select label="Verdict" value={verdict} options={["steal", "good", "fair", "reach", "bust"]} onChange={setVerdict} />
              </>
            }
            columns={[
              col("overall_pick", "Pick", { numeric: true }),
              col("round", "Rd", { numeric: true, cell: (_v, r) => `${r.round}.${String(r.round_pick).padStart(2, "0")}` }),
              col("fantasy_team", "Team"),
              col("player_name", "Player", { cell: (v, r) => <>{str(v)} {num(r.is_keeper) === 1 && <Badge kind="neutral">Keeper</Badge>}</> }),
              col("position", "Pos"),
              col("nfl_team", "NFL"),
              col("season_points", "Season pts", { numeric: true, cell: (v) => fmt(v) }),
              col("value", "Value", { numeric: true, cell: (v) => fmt(v) }),
              col("expected_value", "Expected", { numeric: true, cell: (v) => fmt(v) }),
              col("surplus", "Surplus", { numeric: true, cell: (v) => <span className={num(v) >= 0 ? "pos" : "neg"}>{signed(v)}</span> }),
              col("verdict", "Verdict", { cell: (v) => <Badge kind={VERDICT[str(v)] ?? "neutral"}>{str(v)}</Badge> }),
            ]}
          />
        </Section>
      )}
    </>
  );
}
