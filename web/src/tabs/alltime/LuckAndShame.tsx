import { ReactNode } from "react";
import DataTable, { col } from "../../components/DataTable";
import { Empty, Loading, Section } from "../../components/States";
import TeamBars from "../../components/TeamBars";
import { fmt, num, signed, str, useDataset } from "../../hooks";
import { record } from "./shared";

function Award({ icon, title, children }: { icon: string; title: string; children: ReactNode }) {
  return (
    <div className="award">
      <span className="award-icon" aria-hidden>
        {icon}
      </span>
      <div>
        <strong>{title}</strong>
        <div className="muted">{children}</div>
      </div>
    </div>
  );
}

export default function LuckAndShame() {
  const { rows, error, loading } = useDataset("managers");
  if (loading) return <Loading />;
  if (!rows?.length) return <Empty error={error} />;
  const lucky = rows.filter((r) => r.luck !== null);
  const benched = rows.filter((r) => r.worst_manager_rank !== null);
  const worst = benched.find((r) => num(r.worst_manager_rank) === 1);
  const heart = rows.find((r) => num(r.heartbreak_rank) === 1);

  return (
    <>
      {benched.length > 0 && (
        <Section
          title="Worst manager, lifetime"
          note="Wins left on the bench: the extra wins the best possible lineup would have brought every week, over all seasons."
        >
          {worst && num(worst.wins_left_on_bench) > 0 && (
            <Award icon="🪑" title={`Lifetime worst manager: ${str(worst.manager)}`}>
              {fmt(worst.wins_left_on_bench)} wins and {fmt(worst.bench_points_lost, 0)} points left on the bench in{" "}
              {num(worst.seasons)} {num(worst.seasons) === 1 ? "season" : "seasons"}.
            </Award>
          )}
          <DataTable
            rows={benched}
            search={false}
            csvName="worst_manager_lifetime"
            initialSort={[{ id: "worst_manager_rank", desc: false }]}
            columns={[
              col("worst_manager_rank", "Worst #", { numeric: true }),
              col("manager", "Manager", { cell: (v) => <strong>{str(v)}</strong> }),
              col("wins_left_on_bench", "Wins left on bench", { numeric: true, cell: (v) => fmt(v) }),
              col("bench_points_lost", "Points left on bench", { numeric: true, cell: (v) => fmt(v, 0) }),
              col("lineup_efficiency", "Lineup efficiency", { numeric: true, cell: (v) => (v === null ? "" : `${fmt(v)}%`) }),
              col("worst_manager_awards", "Season awards", { numeric: true }),
              col("seasons", "Seasons", { numeric: true }),
            ]}
          />
        </Section>
      )}
      {lucky.length > 0 && (
        <Section
          title="Career luck"
          note="Actual wins minus the wins each week's score deserved against the whole league, added up over every season."
        >
          <TeamBars
            mode="diverging"
            valueLabel="Luck"
            unit=" W"
            data={lucky.map((r) => ({
              team: str(r.manager),
              value: num(r.luck),
              detail: `${record(r)}, deserved ${fmt(r.expected_wins)} wins (${signed(r.luck)})`,
            }))}
          />
        </Section>
      )}
      <Section title="Heartbreak" note="Losses by under 5 points, and the best score that still lost. Playoffs included.">
        {heart && num(heart.heartbreak_losses) > 0 && (
          <Award icon="💔" title={`Heartbreak award: ${str(heart.manager)}`}>
            Lost {num(heart.heartbreak_losses)} {num(heart.heartbreak_losses) === 1 ? "game" : "games"} by under 5 points.
          </Award>
        )}
        <DataTable
          rows={rows}
          search={false}
          csvName="heartbreak"
          initialSort={[{ id: "heartbreak_rank", desc: false }]}
          columns={[
            col("heartbreak_rank", "#", { numeric: true }),
            col("manager", "Manager", { cell: (v) => <strong>{str(v)}</strong> }),
            col("heartbreak_losses", "Losses by under 5", { numeric: true }),
            col("best_points_in_loss", "Most points in a loss", { numeric: true, cell: (v) => fmt(v, 2) }),
            col("best_loss", "That game"),
          ]}
        />
      </Section>
    </>
  );
}
