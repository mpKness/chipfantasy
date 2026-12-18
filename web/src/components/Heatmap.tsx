import { ReactNode } from "react";

export interface HeatCell {
  value: number;
  label: ReactNode;
  title?: string;
  /** Outline the cell, e.g. the team's own schedule. */
  mark?: boolean;
}

interface Props {
  rows: string[];
  cols: string[];
  cell: (row: string, col: string) => HeatCell | undefined;
  rowLabel: string;
  /** Value at which the color is strongest; 0 is always neutral. */
  max?: number;
  colLabel?: (c: string) => ReactNode;
}

// A team × something grid. Blue above zero, red below, gray-free midpoint;
// the number stays in the cell so color is never the only signal.
export default function Heatmap({ rows, cols, cell, rowLabel, max, colLabel }: Props) {
  const scale =
    max ?? Math.max(1e-9, ...rows.flatMap((r) => cols.map((c) => Math.abs(cell(r, c)?.value ?? 0))));
  const bg = (v: number) => {
    const pct = Math.round(Math.min(1, Math.abs(v) / scale) * 55);
    return pct === 0 ? undefined : `color-mix(in srgb, var(${v > 0 ? "--pos" : "--neg"}) ${pct}%, transparent)`;
  };
  return (
    <div className="table-scroll">
      <table className="heatmap">
        <thead>
          <tr>
            <th>{rowLabel}</th>
            {cols.map((c) => (
              <th key={c} className="num">
                {colLabel ? colLabel(c) : c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r}>
              <td>{r}</td>
              {cols.map((c) => {
                const x = cell(r, c);
                return (
                  <td
                    key={c}
                    className={"num" + (x?.mark ? " heat-mark" : "")}
                    style={{ background: x ? bg(x.value) : undefined }}
                    title={x?.title}
                  >
                    {x?.label ?? ""}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
