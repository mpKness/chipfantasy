import { useMemo } from "react";
import { Row } from "../../api";
import DataTable, { col } from "../../components/DataTable";
import { Badge, Empty, Loading, Section } from "../../components/States";
import { fmt, num, str, uniq, useDataset } from "../../hooks";
import { pct, record } from "./shared";

const count = (icon: string, years: string) => (v: unknown, r: Row) =>
  num(v) ? (
    <span title={str(r[years])}>
      {icon.repeat(Math.min(num(v), 5))} {num(v)}
    </span>
  ) : (
    <span className="muted">–</span>
  );

// Where a season ended, short enough for a grid cell.
function Finish({ r }: { r?: Row }) {
  if (!r) return <span className="muted">–</span>;
  const result = str(r.result);
  const kind =
    result === "Champion" ? "good" : num(r.last_place) ? "bad" : num(r.made_playoffs) ? "good-soft" : "neutral";
  const label =
    result === "Champion" ? "🏆 Champion" : num(r.last_place) ? "Last place" : result === "Missed playoffs" ? "Missed" : result;
  return (
    <span title={str(r.team_name)}>
      <Badge kind={kind}>{label || "In progress"}</Badge>{" "}
      <span className="muted small">
        {record(r)}
        {r.seed ? `, #${num(r.seed)} seed` : ""}
      </span>
    </span>
  );
}

export default function TrophyCase() {
  const managers = useDataset("managers");
  const seasons = useDataset("seasons");
  const years = useMemo(() => uniq(seasons.rows ?? [], "year").reverse(), [seasons.rows]);
  if (managers.loading || seasons.loading) return <Loading />;
  if (!managers.rows?.length) return <Empty error={managers.error} />;
  const rows = managers.rows;
  const at = (manager: string, year: string) => seasons.rows?.find((r) => r.manager === manager && r.year === year);
  const champs = (seasons.rows ?? []).filter((r) => r.result === "Champion");

  return (
    <>
      {champs.length > 0 && (
        <div className="champs">
          {champs.map((r) => (
            <div className="champ" key={str(r.year)}>
              <div className="champ-year">🏆 {str(r.year)}</div>
              <strong>{str(r.manager)}</strong>
              <div className="muted small">
                {str(r.team_name)}, {record(r)}
              </div>
            </div>
          ))}
        </div>
      )}
      <Section title="Trophy case" note="Last place is the bottom seed after the regular season. Hover a count for the years.">
        <DataTable
          rows={rows}
          search={false}
          csvName="trophy_case"
          initialSort={[{ id: "trophy_rank", desc: false }]}
          columns={[
            col("trophy_rank", "#", { numeric: true }),
            col("manager", "Manager", { cell: (v) => <strong>{str(v)}</strong> }),
            col("titles", "Titles", { cell: count("🏆", "title_years") }),
            col("runner_ups", "Runner-up", { numeric: true }),
            col("playoff_trips", "Playoff trips", { numeric: true }),
            col("playoff_wins", "Playoff record", { cell: (_v, r) => `${num(r.playoff_wins)}-${num(r.playoff_losses)}` }),
            col("last_places", "Last place", { cell: count("🚽", "last_place_years") }),
            col("seasons", "Seasons", { numeric: true }),
          ]}
        />
      </Section>
      <Section title="All-time standings" note="Regular season only, every season added up.">
        <DataTable
          rows={rows}
          search={false}
          csvName="all_time_standings"
          initialSort={[{ id: "rank", desc: false }]}
          columns={[
            col("rank", "#", { numeric: true }),
            col("manager", "Manager", { cell: (v) => <strong>{str(v)}</strong> }),
            col("wins", "Record", { cell: (_v, r) => record(r) }),
            col("win_pct", "Win %", { numeric: true, cell: (v) => pct(v) }),
            col("points", "Points", { numeric: true, cell: (v) => num(v).toLocaleString(undefined, { maximumFractionDigits: 0 }) }),
            col("points_per_game", "Per game", { numeric: true, cell: (v) => fmt(v) }),
            col("seasons", "Seasons", { numeric: true }),
            col("team_name", "Latest team name"),
          ]}
        />
      </Section>
      <Section title="Every finish" note="Hover a finish for that year's team name.">
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Manager</th>
                {years.map((y) => (
                  <th key={y}>{y}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((m) => (
                <tr key={str(m.manager)}>
                  <td>
                    <strong>{str(m.manager)}</strong>
                  </td>
                  {years.map((y) => (
                    <td key={y}>
                      <Finish r={at(str(m.manager), y)} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
    </>
  );
}
