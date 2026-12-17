import { useMemo, useState } from "react";
import DataTable, { col } from "../components/DataTable";
import TeamBars from "../components/TeamBars";
import { Badge, Empty, Loading, Section, Select } from "../components/States";
import { fmt, num, signed, str, uniq, useDataset } from "../hooks";

const VERDICT: Record<string, string> = { steal: "good", good: "good-soft", fair: "neutral", reach: "bad-soft", bust: "bad" };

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
