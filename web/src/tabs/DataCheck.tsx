import DataTable, { col } from "../components/DataTable";
import { Badge, Empty, Loading, Section } from "../components/States";
import { str, useDataset } from "../hooks";

const KIND: Record<string, string> = { error: "bad", warning: "bad-soft", info: "neutral" };
const ORDER: Record<string, number> = { error: 0, warning: 1, info: 2 };

export default function DataCheck() {
  const { rows, error, loading } = useDataset("data_checks");
  if (loading) return <Loading />;
  if (!rows?.length) return <Empty error={error} />;
  const count = (s: string) => rows.filter((r) => r.severity === s).length;
  const errors = count("error");
  const warnings = count("warning");
  return (
    <Section
      title="Data check"
      note="Runs after every refresh. Looks for anything in the matchups and players data that doesn't add up: missing or doubled-up teams, scores that don't match the starters, games that aren't over yet, and more."
    >
      <p>
        {errors === 0 && warnings === 0 ? (
          <Badge kind="good">No problems found</Badge>
        ) : (
          <>
            {errors > 0 && <Badge kind="bad">{errors} {errors === 1 ? "error" : "errors"}</Badge>}{" "}
            {warnings > 0 && <Badge kind="bad-soft">{warnings} {warnings === 1 ? "warning" : "warnings"}</Badge>}
          </>
        )}
      </p>
      <DataTable
        rows={rows}
        csvName="data_checks"
        columns={[
          {
            ...col("severity", "Severity", { cell: (v) => <Badge kind={KIND[str(v)] ?? "neutral"}>{str(v)}</Badge> }),
            sortingFn: (a, b) => (ORDER[str(a.original.severity)] ?? 9) - (ORDER[str(b.original.severity)] ?? 9),
          },
          col("check", "Check"),
          col("week", "Week", { numeric: true }),
          col("team", "Team"),
          col("detail", "What's wrong"),
        ]}
      />
    </Section>
  );
}
