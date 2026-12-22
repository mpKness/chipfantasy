import { useMemo } from "react";
import { Row } from "../../api";
import DataTable, { col } from "../../components/DataTable";
import Heatmap from "../../components/Heatmap";
import { Empty, Loading, Section } from "../../components/States";
import { num, str, useDataset } from "../../hooks";
import { record } from "./shared";

export default function Rivalries() {
  const h2h = useDataset("h2h");
  const managers = useDataset("managers");
  const by = useMemo(() => {
    const out: Record<string, Row> = {};
    for (const r of h2h.rows ?? []) out[JSON.stringify([r.manager, r.opponent])] = r;
    return out;
  }, [h2h.rows]);
  if (h2h.loading || managers.loading) return <Loading />;
  if (!h2h.rows?.length || !managers.rows?.length) return <Empty error={h2h.error} />;
  const names = managers.rows.map((r) => str(r.manager)).sort((a, b) => a.localeCompare(b));
  const foe = (who: string, rec: string) => (_v: unknown, r: Row) =>
    r[who] ? (
      <>
        <strong>{str(r[who])}</strong> <span className="muted">{str(r[rec])}</span>
      </>
    ) : (
      <span className="muted">nobody</span>
    );

  return (
    <>
      <Section title="Head to head" note="Read across: each manager's record against the one at the top. Playoffs included.">
        <Heatmap
          rows={names}
          cols={names}
          rowLabel="Manager"
          cell={(a, b) => {
            const r = by[JSON.stringify([a, b])];
            if (!r) return undefined;
            const po = num(r.playoff_wins) + num(r.playoff_losses);
            return {
              value: num(r.wins) - num(r.losses),
              label: record(r),
              title:
                `${a} vs ${b}: ${record(r)}, ${num(r.points_for).toFixed(1)}-${num(r.points_against).toFixed(1)} on points` +
                (po ? `, ${num(r.playoff_wins)}-${num(r.playoff_losses)} in the playoffs` : "") +
                `. Last: ${str(r.last_meeting)}`,
            };
          }}
        />
        <p className="muted small">Blue is a winning record, red a losing one. Hover a cell for points and the last meeting.</p>
      </Section>
      <Section title="Nemesis and favorite victim" note="The opponent each manager is furthest below, and above, .500 against.">
        <DataTable
          rows={managers.rows}
          search={false}
          csvName="rivalries"
          initialSort={[{ id: "manager", desc: false }]}
          columns={[
            col("manager", "Manager", { cell: (v) => <strong>{str(v)}</strong> }),
            col("nemesis", "Nemesis", { cell: foe("nemesis", "nemesis_record") }),
            col("favorite_victim", "Favorite victim", { cell: foe("favorite_victim", "favorite_victim_record") }),
          ]}
        />
      </Section>
    </>
  );
}
