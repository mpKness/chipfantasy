import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

export interface StackSeries {
  key: string;
  label: string;
  color: string;
}

interface Props {
  data: Record<string, number | string>[];
  series: StackSeries[];
  /** Field holding the team name. */
  category?: string;
  unit?: string;
}

// One stacked horizontal bar per team; segments in fixed series order with a 2px surface gap.
export default function StackBars({ data, series, category = "team", unit = "" }: Props) {
  const total = (d: Record<string, number | string>) => series.reduce((s, x) => s + (Number(d[x.key]) || 0), 0);
  const sorted = [...data].sort((a, b) => total(b) - total(a));
  const height = Math.max(160, sorted.length * 30 + 40);
  const last = series.length - 1;
  return (
    <>
      <div className="legend">
        {series.map((s) => (
          <span key={s.key}>
            <i style={{ background: s.color }} /> {s.label}
          </span>
        ))}
      </div>
      <div className="chart" style={{ height }} role="img" aria-label={series.map((s) => s.label).join(", ") + " by team"}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={sorted} layout="vertical" margin={{ top: 4, right: 24, bottom: 4, left: 8 }} barCategoryGap={4}>
            <CartesianGrid horizontal={false} stroke="var(--grid)" />
            <XAxis type="number" tick={{ fill: "var(--text-secondary)", fontSize: 12 }} stroke="var(--axis)" tickFormatter={(v) => `${v}${unit}`} />
            <YAxis type="category" dataKey={category} width={190} tick={{ fill: "var(--text-primary)", fontSize: 12 }} stroke="var(--axis)" interval={0} />
            <Tooltip
              cursor={{ fill: "var(--hover)" }}
              content={({ active, payload }) => {
                if (!active || !payload?.length) return null;
                const d = payload[0].payload as Record<string, number | string>;
                const t = total(d);
                return (
                  <div className="tooltip">
                    <strong>{String(d[category])}</strong>
                    {series.map((s) => (
                      <div key={s.key}>
                        {s.label}: <b>{(Number(d[s.key]) || 0).toFixed(1)}{unit}</b>
                        {t > 0 && <span className="muted"> ({Math.round((100 * (Number(d[s.key]) || 0)) / t)}%)</span>}
                      </div>
                    ))}
                  </div>
                );
              }}
            />
            {series.map((s, i) => (
              <Bar
                key={s.key}
                dataKey={s.key}
                stackId="a"
                fill={s.color}
                stroke="var(--surface)"
                strokeWidth={2}
                radius={i === last ? [0, 4, 4, 0] : 0}
                isAnimationActive={false}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}
