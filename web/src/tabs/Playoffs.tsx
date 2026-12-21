import { useMemo } from "react";
import { Row } from "../api";
import DataTable, { col } from "../components/DataTable";
import { Badge, Empty, Loading, Section } from "../components/States";
import { fmt, num, str, useDataset } from "../hooks";

const ROUND_ORDER = ["Bye", "Round of 16", "Quarterfinal", "Semifinal", "Championship"];

function Side({ g, n }: { g: Row; n: 1 | 2 }) {
  const team = str(g[`team${n}`]);
  const seed = g[`team${n}_seed`];
  const won = !!team && g.winner === team && g.status !== "projected";
  const lost = !!team && g.loser === team;
  return (
    <div className={"bracket-side" + (won ? " won" : "") + (lost ? " lost" : "")}>
      <span className="bracket-seed">{seed === null || seed === undefined ? "" : num(seed)}</span>
      <span className="bracket-team">{team || <span className="muted">Bye</span>}</span>
      <span className="bracket-score">{g[`team${n}_points`] === null ? "" : fmt(g[`team${n}_points`], 2)}</span>
    </div>
  );
}

function Game({ g }: { g: Row }) {
  const bye = str(g.round) === "Bye";
  const label =
    g.status === "projected" ? "If the playoffs started today" : g.status === "in_progress" ? "In progress" : g.status === "not_started" ? "Not started" : "";
  return (
    <div className={"bracket-game" + (bye ? " bye" : "")}>
      <Side g={g} n={1} />
      {!bye && <Side g={g} n={2} />}
      {bye && <div className="muted small bracket-note">First-round bye</div>}
      {label && !bye && <div className="muted small bracket-note">{label}</div>}
    </div>
  );
}

export default function Playoffs() {
  const bracket = useDataset("bracket");
  const whatif = useDataset("whatif");
  const rows = bracket.rows ?? [];

  // One column per week (or one for the projection), bracket games only; byes stay in their week.
  const columns = useMemo(() => {
    const main = rows.filter((g) => g.bracket === "playoffs");
    const weeks = [...new Set(main.map((g) => str(g.week)))];
    return weeks.map((w) => {
      const games = main.filter((g) => str(g.week) === w);
      const round = games.find((g) => g.round !== "Bye")?.round ?? "Bye";
      // Byes first, then by the higher seed.
      games.sort(
        (a, b) =>
          ROUND_ORDER.indexOf(str(a.round)) - ROUND_ORDER.indexOf(str(b.round)) || num(a.team1_seed) - num(b.team1_seed),
      );
      return { week: w, round: str(round), games };
    });
  }, [rows]);
  const placement = rows.filter((g) => g.bracket === "placement" || g.bracket === "unknown");
  const consolation = rows.filter((g) => g.bracket === "consolation");
  const teams = useMemo(() => [...(whatif.rows ?? [])].sort((a, b) => num(a.seed) - num(b.seed)), [whatif.rows]);
  const champ = teams.find((t) => t.playoff_result === "Champion");
  const projected = rows.some((g) => g.status === "projected");

  if (bracket.loading) return <Loading />;
  if (!rows.length) return <Empty error={bracket.error} />;

  return (
    <>
      {champ && (
        <div className="award">
          <span className="award-icon">🏆</span>
          <div>
            <strong>{str(champ.team_name)}</strong> won the title as the {num(champ.seed)} seed
            <div className="muted small">
              Regular season {num(champ.wins)}-{num(champ.losses)}
              {num(champ.ties) ? `-${num(champ.ties)}` : ""}, {fmt(champ.points)} points
            </div>
          </div>
        </div>
      )}
      <Section
        title={projected ? "Playoff picture" : "Playoff bracket"}
        note={
          projected
            ? "The playoffs haven't started, so this is the first round if the season ended today."
            : "Seeds come from the regular-season record; ties go to head-to-head, then points for. Winners in bold."
        }
      >
        <div className="bracket">
          {columns.map((c) => (
            <div className="bracket-col" key={c.week}>
              <div className="bracket-round">
                <strong>{c.round === "Bye" ? "First round" : c.round}</strong>
                {c.week && <span className="muted small"> · Week {c.week}</span>}
              </div>
              {c.games.map((g, i) => (
                <Game key={i} g={g} />
              ))}
            </div>
          ))}
        </div>
      </Section>
      {placement.length > 0 && (
        <Section title="Placement games" note="Eliminated playoff teams playing for 3rd and 5th.">
          <div className="bracket-list">
            {placement.map((g, i) => (
              <div key={i}>
                <div className="muted small">
                  {str(g.round)} · Week {str(g.week)}
                </div>
                <Game g={g} />
              </div>
            ))}
          </div>
        </Section>
      )}
      {teams.length > 0 && (
        <Section title="Where everyone finished">
          <DataTable
            rows={teams}
            search={false}
            csvName="playoff_results"
            initialSort={[{ id: "seed", desc: false }]}
            columns={[
              col("seed", "Seed", { numeric: true }),
              col("team_name", "Team"),
              col("wins", "Record", {
                cell: (_v, r) => `${num(r.wins)}-${num(r.losses)}${num(r.ties) ? `-${num(r.ties)}` : ""}`,
              }),
              col("points", "Points for", { numeric: true, cell: (v) => fmt(v) }),
              col("playoff_result", "Playoffs", {
                cell: (v) => {
                  const s = str(v);
                  const kind = s === "Champion" ? "good" : s === "Missed playoffs" ? "neutral" : s.startsWith("Lost") ? "bad-soft" : "good-soft";
                  return s ? <Badge kind={kind}>{s}</Badge> : "";
                },
              }),
            ]}
          />
        </Section>
      )}
      {consolation.length > 0 && (
        <Section title="Consolation games" note="Teams that missed the playoffs.">
          <DataTable
            rows={consolation}
            search={false}
            csvName="consolation"
            initialSort={[{ id: "week", desc: false }]}
            columns={[
              col("week", "Wk", { numeric: true }),
              col("team1", "Team", { cell: (v, r) => (r.winner === v ? <strong>{str(v)}</strong> : str(v)) }),
              col("team1_points", "Pts", { numeric: true, cell: (v) => fmt(v, 2) }),
              col("team2", "Opponent", { cell: (v, r) => (r.winner === v ? <strong>{str(v)}</strong> : str(v)) }),
              col("team2_points", "Pts", { numeric: true, cell: (v) => fmt(v, 2) }),
              col("margin", "Margin", { numeric: true, cell: (v) => fmt(v, 2) }),
            ]}
          />
        </Section>
      )}
    </>
  );
}
