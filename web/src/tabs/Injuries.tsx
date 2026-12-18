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
            col("regulars_net_points_lost", "Net lost", { numeric: true, cell: (v) => fmt(v) }),
            col("wins_lost_to_injury", "Wins lost", { numeric: true }),
            col("biggest_losses", "Biggest losses"),
          ]}
        />
        <p className="muted small">
          Net lost: each injured week valued at his average minus what a replacement-level player at his position
          scored that season (roughly what a fill-in gives you). Wins lost: losses the net loss that week would have
          turned into wins.
        </p>
      </Section>
      {rows.some((r) => num(r.wins_lost_to_injury) > 0) && (
        <Section title="Games injuries cost" note="Losses where the injured regulars' net loss was bigger than the margin.">
          <DataTable
            rows={rows.flatMap((r) =>
              str(r.games_lost_to_injury)
                .split("; ")
                .filter(Boolean)
                .map((g) => ({ team_name: r.team_name, game: g })),
            )}
            search={false}
            csvName="games_lost_to_injury"
            columns={[col("team_name", "Team"), col("game", "Game")]}
          />
        </Section>
      )}
    </>
  );
}
