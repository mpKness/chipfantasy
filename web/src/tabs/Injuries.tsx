import DataTable, { col } from "../components/DataTable";
import TeamBars from "../components/TeamBars";
import { Empty, Loading, Section } from "../components/States";
import { fmt, num, str, useDataset } from "../hooks";

export default function Injuries() {
  const { rows, error, loading } = useDataset("injuries");
  if (loading) return <Loading />;
  if (!rows?.length) return <Empty error={error} />;
  return (
    <>
      <Section
        title="Points lost to injury"
        note="Weeks a regular starter sat injured (IR, Out, Doubtful or Questionable on the NFL report), valued at his average in the games he played."
      >
        <TeamBars
          mode="magnitude"
          valueLabel="Points lost"
          data={rows.map((r) => ({
            team: str(r.team_name),
            value: num(r.regulars_points_lost),
            detail: `${num(r.regulars_weeks_missed)} weeks missed · ${str(r.biggest_losses)}`,
          }))}
        />
      </Section>
      <Section title="By team">
        <DataTable
          rows={rows}
          search={false}
          csvName="injuries"
          initialSort={[{ id: "rank", desc: false }]}
          columns={[
            col("rank", "#", { numeric: true }),
            col("team_name", "Team"),
            col("regulars_points_lost", "Pts lost (regulars)", { numeric: true, cell: (v) => fmt(v) }),
            col("regulars_weeks_missed", "Weeks", { numeric: true }),
            col("all_points_lost", "Pts lost (all)", { numeric: true, cell: (v) => fmt(v) }),
            col("dead_lineup_spots", "Injured starters left in", { numeric: true }),
            col("ir_slot_weeks", "IR slot weeks", { numeric: true }),
            col("injured_now", "Injured now"),
            col("biggest_losses", "Biggest losses"),
          ]}
        />
      </Section>
    </>
  );
}
