import { useMemo, useState } from "react";
import DataTable, { col } from "../../components/DataTable";
import { Empty, Loading, Section, Select } from "../../components/States";
import { fmt, num, signed, str, uniq, useDataset } from "../../hooks";

const MOVES = [
  { kind: "Draft steal", title: "Best draft steals", note: "Season value above what that draft slot usually returns. Keepers don't count." },
  { kind: "Draft bust", title: "Worst draft busts", note: "The same, from the other end." },
  { kind: "Pickup", title: "Best pickups", note: "Points above a replacement player in the weeks he was started." },
  { kind: "Trade", title: "Most lopsided trades", note: "How much more the winner's side was worth in started games." },
];

export default function Legends() {
  const players = useDataset("players");
  const moves = useDataset("moves");
  const [manager, setManager] = useState("");
  const names = useMemo(() => uniq(players.rows ?? [], "manager"), [players.rows]);
  if (players.loading || moves.loading) return <Loading />;
  if (!players.rows?.length && !moves.rows?.length) return <Empty error={players.error} />;
  const mine = (players.rows ?? []).filter((r) => !manager || r.manager === manager);
  // Everyone: one legend each. One manager: their top 15.
  const legends = mine.filter((r) => num(r.points) > 0 && num(r.rank) <= (manager ? 15 : 1));
  const keepers = mine.filter((r) => num(r.seasons) > 1);

  return (
    <>
      {names.length > 0 && (
        <Section
          title="Franchise legends"
          note={<Select label="Manager" value={manager} options={names} onChange={setManager} allLabel="Everyone's #1" />}
        >
          <p className="muted small">Points each player scored in a manager's starting lineup, over every season.</p>
          <DataTable
            key={manager}
            rows={legends}
            search={false}
            csvName="franchise_legends"
            initialSort={[{ id: "points", desc: true }]}
            columns={[
              col("manager", "Manager", { cell: (v) => <strong>{str(v)}</strong> }),
              col("player_name", "Player"),
              col("position", "Pos"),
              col("points", "Points", { numeric: true, cell: (v) => fmt(v) }),
              col("starts", "Starts", { numeric: true }),
              col("best_season", "Best season"),
              col("years", "Years"),
            ]}
          />
        </Section>
      )}
      {keepers.length > 0 && (
        <Section title="Can't quit you" note="Players a manager has rostered in more than one season.">
          <DataTable
            key={manager}
            rows={keepers}
            pageSize={10}
            csvName="cant_quit_you"
            initialSort={[{ id: "seasons", desc: true }, { id: "points", desc: true }]}
            columns={[
              col("manager", "Manager", { cell: (v) => <strong>{str(v)}</strong> }),
              col("player_name", "Player"),
              col("position", "Pos"),
              col("seasons", "Seasons", { numeric: true }),
              col("years", "Years"),
              col("starts", "Starts", { numeric: true }),
              col("points", "Points", { numeric: true, cell: (v) => fmt(v) }),
            ]}
          />
        </Section>
      )}
      <div className="moves-grid">
        {MOVES.map(({ kind, title, note }) => {
          const rows = (moves.rows ?? []).filter((r) => r.kind === kind && (!manager || r.manager === manager));
          if (!rows.length) return null;
          return (
            <Section key={kind} title={title} note={note}>
              <ol className="move-list">
                {rows.map((r) => (
                  <li key={num(r.rank)} value={num(r.rank)}>
                    <span className={"move-value " + (num(r.value) > 0 ? "pos" : "neg")}>{signed(r.value, 0)}</span>
                    <div>
                      <strong>{str(r.manager)}</strong> <span className="muted">{str(r.year)}</span>
                      <div className="small">{str(r.description)}</div>
                    </div>
                  </li>
                ))}
              </ol>
            </Section>
          );
        })}
      </div>
    </>
  );
}
