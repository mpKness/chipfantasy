import { Bar, BarChart, Cell, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis, ReferenceLine } from "recharts";

export interface BarDatum {
  team: string;
  value: number;
  detail?: string;
}

interface Props {
  data: BarDatum[];
  /** "magnitude": one blue for every bar. "diverging": blue above zero, red below. */
  mode: "magnitude" | "diverging";
  unit?: string;
  valueLabel: string;
  digits?: number;
}

// Single horizontal bar per team, sorted biggest first.
export default function TeamBars({ data, mode, unit = "", valueLabel, digits = 1 }: Props) {
  const sorted = [...data].sort((a, b) => b.value - a.value);
  const height = Math.max(160, sorted.length * 30 + 40);
  const fmt = (v: number) => (mode === "diverging" && v > 0 ? "+" : "") + v.toFixed(digits) + unit;
  return (
    <div className="chart" style={{ height }} role="img" aria-label={`${valueLabel} by team`}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={sorted} layout="vertical" margin={{ top: 4, right: 56, bottom: 4, left: 8 }} barCategoryGap={4}>
          <CartesianGrid horizontal={false} stroke="var(--grid)" />
          <XAxis type="number" padding={{ left: mode === "diverging" ? 48 : 0, right: 0 }} tick={{ fill: "var(--text-secondary)", fontSize: 12 }} stroke="var(--axis)" tickFormatter={(v) => `${v}${unit}`} />
          <YAxis type="category" dataKey="team" width={190} tick={{ fill: "var(--text-primary)", fontSize: 12 }} stroke="var(--axis)" interval={0} />
          {mode === "diverging" && <ReferenceLine x={0} stroke="var(--axis-strong)" />}
          <Tooltip
            cursor={{ fill: "var(--hover)" }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const d = payload[0].payload as BarDatum;
              return (
                <div className="tooltip">
                  <strong>{d.team}</strong>
                  <div>
                    {valueLabel}: <b>{fmt(d.value)}</b>
                  </div>
                  {d.detail && <div className="muted">{d.detail}</div>}
                </div>
              );
            }}
          />
          <Bar
            dataKey="value"
            radius={[0, 4, 4, 0]}
            isAnimationActive={false}
            label={{ position: "right", fill: "var(--text-secondary)", fontSize: 11, formatter: (v: unknown) => fmt(Number(v)) }}
          >
            {sorted.map((d) => (
              <Cell
                key={d.team}
                fill={mode === "diverging" && d.value < 0 ? "var(--neg)" : "var(--pos)"}
                // @ts-expect-error recharts passes radius through to the shape
                radius={d.value < 0 ? [4, 0, 0, 4] : [0, 4, 4, 0]}
              />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
