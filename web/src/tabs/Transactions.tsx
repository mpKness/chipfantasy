import { useMemo, useState } from "react";
import DataTable, { col } from "../components/DataTable";
import TeamBars from "../components/TeamBars";
import { Badge, Empty, Loading, Section, Select } from "../components/States";
import { fmt, num, signed, str, uniq, useDataset } from "../hooks";

const TYPE: Record<string, [string, string]> = {
  add: ["Pickup", "good-soft"],
  drop: ["Drop", "bad-soft"],
  trade_in: ["Trade (got)", "neutral"],
  trade_out: ["Trade (sent)", "neutral"],
};

export default function Transactions() {
  const teams = useDataset("transaction_teams");
  const moves = useDataset("transactions");
  const [team, setTeam] = useState("");
  const [type, setType] = useState("");
  const teamNames = useMemo(() => uniq(moves.rows ?? [], "team"), [moves.rows]);
  const shown = useMemo(
    () => (moves.rows ?? []).filter((m) => (!team || m.team === team) && (!type || m.type === type)),
    [moves.rows, team, type],
  );

  if (teams.loading || moves.loading) return <Loading />;
  if (!teams.rows?.length) return <Empty error={teams.error} />;

  return (
    <>
      <Section
        title="Value from moves"
        note="Started points over replacement level from pickups, minus what dropped players did for the next team, plus or minus trades."
      >
        <TeamBars
          mode="diverging"
          valueLabel="Total value"
          data={teams.rows.map((t) => ({
            team: str(t.team),
            value: num(t.total_value),
            detail: `${num(t.adds)} adds, ${num(t.drops)} drops · ${str(t.best_move)}`,
          }))}
        />
      </Section>
      <Section title="By team" note="Click a team to see its moves below.">
        <DataTable
          rows={teams.rows}
          search={false}
          csvName="transaction_teams"
          initialSort={[{ id: "rank", desc: false }]}
          onRowClick={(r) => setTeam(team === r.team ? "" : str(r.team))}
          selected={(r) => r.team === team}
          columns={[
            col("rank", "#", { numeric: true }),
            col("team", "Team"),
            col("total_value", "Total", { numeric: true, cell: (v) => <span className={num(v) >= 0 ? "pos" : "neg"}>{signed(v)}</span> }),
            col("pickup_value", "Pickups", { numeric: true, cell: (v) => signed(v) }),
            col("drop_cost", "Drops", { numeric: true, cell: (v) => signed(v) }),
            col("trade_value", "Trades", { numeric: true, cell: (v) => signed(v) }),
            col("transactions", "Moves", { numeric: true }),
            col("best_move", "Best move"),
            col("worst_move", "Worst move"),
          ]}
        />
      </Section>
      {moves.rows && (
        <Section title={team ? `${team}'s moves` : "Every move"}>
          <DataTable
            rows={shown}
            csvName="transactions"
            initialSort={[{ id: "value_for_team", desc: true }]}
            toolbar={
              <>
                <Select label="Team" value={team} options={teamNames} onChange={setTeam} />
                <Select label="Type" value={type} options={Object.keys(TYPE)} onChange={setType} />
              </>
            }
            columns={[
              col("week", "Wk", { numeric: true }),
              col("date", "Date"),
              col("team", "Team"),
              col("type", "Move", { cell: (v) => <Badge kind={TYPE[str(v)]?.[1] ?? "neutral"}>{TYPE[str(v)]?.[0] ?? str(v)}</Badge> }),
              col("player_name", "Player"),
              col("position", "Pos"),
              col("other_team", "Other team"),
              col("weeks_on_team", "Weeks kept", { numeric: true }),
              col("weeks_started", "Starts", { numeric: true }),
              col("started_points", "Started pts", { numeric: true, cell: (v) => fmt(v) }),
              col("value_for_team", "Value", { numeric: true, cell: (v) => <span className={num(v) >= 0 ? "pos" : "neg"}>{signed(v)}</span> }),
            ]}
          />
        </Section>
      )}
    </>
  );
}
