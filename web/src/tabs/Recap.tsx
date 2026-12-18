import { useMemo, useState } from "react";
import { Row } from "../api";
import DataTable, { col } from "../components/DataTable";
import { Badge, Empty, Loading, Section, Select } from "../components/States";
import { fmt, num, signed, str, useDataset } from "../hooks";

const record = (r: Row, p = "") =>
  `${num(r[`${p}wins`])}-${num(r[`${p}losses`])}${num(r[`${p}ties`]) ? `-${num(r[`${p}ties`])}` : ""}`;

const ordinal = (n: number) => `${n}${n % 100 >= 11 && n % 100 <= 13 ? "th" : ["th", "st", "nd", "rd"][n % 10] ?? "th"}`;

// Rank chip: top third good, bottom third bad, the rest neutral; always shows the rank as text.
function RankChip({ rank, of }: { rank: unknown; of: number }) {
  if (rank === null || rank === undefined || rank === "") return <span className="muted small">n/a</span>;
  const r = num(rank);
  const kind = r <= of / 3 ? "good" : r > (2 * of) / 3 ? "bad" : "neutral";
  return <Badge kind={kind}>{ordinal(r)}</Badge>;
}

function Factor({ label, value, rank, of }: { label: string; value: string; rank: unknown; of: number }) {
  return (
    <div className="factor">
      <div className="muted small">{label}</div>
      <div className="factor-value">{value || "–"}</div>
      <RankChip rank={rank} of={of} />
    </div>
  );
}

function TeamCard({ r, of, selected, onClick }: { r: Row; of: number; selected: boolean; onClick: () => void }) {
  return (
    <div className={"recap-card" + (selected ? " selected" : "")} onClick={onClick} role="button" tabIndex={0}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onClick()}>
      <div className="recap-head">
        <span className="recap-rank">{ordinal(num(r.standing))}</span>
        <strong>{str(r.team_name)}</strong>
        <span className="muted">{record(r)}</span>
      </div>
      <p className="recap-summary">{str(r.summary)}</p>
      <div className="factors">
        <Factor label="Draft" value={str(r.draft_grade)} rank={r.draft_rank} of={of} />
        <Factor label="Moves" value={r.moves_value === null ? "" : signed(r.moves_value, 0)} rank={r.moves_rank} of={of} />
        <Factor label="Lineups" value={r.lineup_efficiency === null ? "" : `${fmt(r.lineup_efficiency)}%`} rank={r.lineup_rank} of={of} />
        <Factor label="Injuries" value={r.injury_net_lost === null ? "" : num(r.injury_net_lost) >= 0.5 ? `−${fmt(r.injury_net_lost, 0)}` : "0"} rank={r.injury_rank} of={of} />
        <Factor label="Luck" value={`${signed(r.luck)} W`} rank={r.luck_rank} of={of} />
      </div>
      <dl className="recap-facts">
        <dt>MVP</dt>
        <dd>{str(r.mvp)}</dd>
        <dt>Best-lineup record</dt>
        <dd>
          {record(r, "best_lineup_")}
          {num(r.wins_left_on_bench) > 0 && <span className="muted"> ({fmt(r.wins_left_on_bench)} wins left on the bench)</span>}
        </dd>
        <dt>Best week</dt>
        <dd>{str(r.best_week)}</dd>
        <dt>Worst week</dt>
        <dd>{str(r.worst_week)}</dd>
        {str(r.best_move) && (
          <>
            <dt>Best move</dt>
            <dd>{str(r.best_move)}</dd>
          </>
        )}
        {str(r.worst_call) && (
          <>
            <dt>Worst call</dt>
            <dd>{str(r.worst_call)}</dd>
          </>
        )}
      </dl>
    </div>
  );
}

export default function Recap() {
  const recap = useDataset("recap");
  const lineups = useDataset("lineups");
  const [team, setTeam] = useState("");
  const rows = useMemo(() => [...(recap.rows ?? [])].sort((a, b) => num(a.standing) - num(b.standing)), [recap.rows]);
  const weeks = useMemo(() => (lineups.rows ?? []).filter((r) => r.team_name === team), [lineups.rows, team]);
  if (recap.loading) return <Loading />;
  if (!rows.length) return <Empty error={recap.error} />;
  const of = rows.length;
  const shown = team ? rows.filter((r) => r.team_name === team) : rows;

  return (
    <>
      <Section
        title="Season recaps"
        note={
          <Select label="Team" value={team} options={rows.map((r) => str(r.team_name))} onChange={setTeam} />
        }
      >
        <p className="muted small">
          Each team's season split into the draft (grade), moves (value from pickups, drops and trades), lineup calls
          (share of the best possible lineup), injuries (net points lost) and luck (wins over all-play expected). The
          chip is the league rank, 1st is best. Click a team for its week-by-week results.
        </p>
        <div className="recap-grid">
          {shown.map((r) => (
            <TeamCard key={str(r.team_name)} r={r} of={of} selected={r.team_name === team}
              onClick={() => setTeam(team === r.team_name ? "" : str(r.team_name))} />
          ))}
        </div>
      </Section>
      {team && weeks.length > 0 && (
        <Section title={`${team}, week by week`}>
          <DataTable
            rows={weeks}
            search={false}
            pageSize={25}
            csvName="recap_weeks"
            initialSort={[{ id: "week", desc: false }]}
            columns={[
              col("week", "Wk", { numeric: true }),
              col("opponent_name", "Opponent"),
              col("result", "Result", {
                cell: (v, r) => (
                  <>
                    <Badge kind={v === "W" ? "good" : v === "L" ? "bad" : "neutral"}>{str(v)}</Badge> {fmt(r.points)}–{fmt(r.opponent_points)}
                  </>
                ),
              }),
              col("optimal_points", "Best possible", { numeric: true, cell: (v) => fmt(v) }),
              col("points_left", "Left on bench", { numeric: true, cell: (v) => fmt(v) }),
              col("best_lineup_result", "With best lineup", {
                cell: (v, r) => (v !== r.result ? <strong>{str(v)}</strong> : str(v)),
              }),
              col("week_rank", "Week rank", { numeric: true }),
              col("all_play_wins", "All-play", { cell: (_v, r) => `${num(r.all_play_wins)}-${num(r.all_play_losses)}` }),
              col("worst_call", "Worst call"),
            ]}
          />
        </Section>
      )}
    </>
  );
}
