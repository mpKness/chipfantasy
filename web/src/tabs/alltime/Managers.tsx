import { useMemo, useState } from "react";
import { api, Row, VIEWER } from "../../api";
import { Badge, Empty, Loading, Section } from "../../components/States";
import { str, uniq, useDataset } from "../../hooks";
import { record } from "./shared";

/** A nudge on the other all-time tabs while some teams aren't matched to a manager for sure. */
export function NameCheck({ onFix }: { onFix: () => void }) {
  const { rows } = useDataset("seasons");
  const n = (rows ?? []).filter((r) => r.check).length;
  if (!n) return null;
  return (
    <div className="banner warn">
      {n === 1 ? "1 team isn't" : `${n} teams aren't`} matched to a manager for sure, so career totals may be split up.{" "}
      <button className="link" onClick={onFix}>
        Check the names
      </button>
    </div>
  );
}

function NameEditor({ r, onSaved }: { r: Row; onSaved: () => void }) {
  const [name, setName] = useState(str(r.manager));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const save = async (manager: string) => {
    setBusy(true);
    setError("");
    try {
      await api.setManager({ year: str(r.year), team: str(r.team_id) || str(r.team_name), manager });
      onSaved();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <form
      className="row tight name-editor"
      onSubmit={(e) => {
        e.preventDefault();
        save(name);
      }}
    >
      <input
        value={name}
        onChange={(e) => setName(e.target.value)}
        list="manager-names"
        aria-label={`Manager of ${str(r.team_name)} in ${str(r.year)}`}
        maxLength={60}
      />
      {name.trim() !== str(r.manager) && (
        <button type="submit" disabled={busy || !name.trim()}>
          Save
        </button>
      )}
      {r.check && name.trim() === str(r.manager) && r.matched_by !== "you" && (
        <button type="submit" disabled={busy}>
          That's right
        </button>
      )}
      {r.matched_by === "you" && name.trim() === str(r.manager) && (
        <button type="button" className="link" disabled={busy} onClick={() => save("")}>
          Undo
        </button>
      )}
      {error && <span className="neg small">{error}</span>}
    </form>
  );
}

export default function Managers({ onChange }: { onChange: () => void }) {
  const { rows, error, loading } = useDataset("seasons");
  const years = useMemo(() => uniq(rows ?? [], "year").reverse(), [rows]);
  // Keep the page up while it reloads after a save, so it doesn't jump back to the top.
  if (loading && !rows) return <Loading />;
  if (!rows?.length) return <Empty error={error} />;
  const nameless = years.filter((y) => rows.filter((r) => r.year === y).every((r) => !r.yahoo_name));

  return (
    <>
      {!VIEWER && (
        <Section title="Who's who">
          <p>
            Team names change every year, so all-time stats follow the manager's Yahoo name. If someone changed their
            Yahoo name or took over a team, type the right name below: teams with the same name count as one person.
          </p>
          {nameless.length > 0 && (
            <div className="banner info">
              {nameless.join(", ")} {nameless.length === 1 ? "was" : "were"} pulled before the app saved manager names.
              Refresh {nameless.length === 1 ? "it" : "them"} once (Refresh league data, then tick the year) to get them
              from Yahoo, or type them in.
            </div>
          )}
          <datalist id="manager-names">
            {uniq(rows, "manager").map((m) => (
              <option key={m} value={m} />
            ))}
          </datalist>
        </Section>
      )}
      {years.map((y) => (
        <Section key={y} title={y}>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Manager</th>
                  <th>Team</th>
                  <th>Record</th>
                  <th>Finish</th>
                  {!VIEWER && <th>Match</th>}
                </tr>
              </thead>
              <tbody>
                {rows
                  .filter((r) => r.year === y)
                  .map((r) => (
                    <tr key={str(r.team_id) || str(r.team_name)}>
                      <td>
                        {VIEWER ? (
                          <strong>{str(r.manager)}</strong>
                        ) : (
                          <NameEditor key={str(r.manager) + str(r.matched_by)} r={r} onSaved={onChange} />
                        )}
                      </td>
                      <td>{str(r.team_name)}</td>
                      <td>{record(r)}</td>
                      <td>{str(r.result)}</td>
                      {!VIEWER && (
                        <td>
                          {r.check ? (
                            <Badge kind="bad">{str(r.check)}</Badge>
                          ) : r.matched_by === "you" ? (
                            <span className="muted">
                              Set by you{r.yahoo_name ? ` (Yahoo says ${str(r.yahoo_name)})` : ""}
                            </span>
                          ) : (
                            <span className="muted">Yahoo name</span>
                          )}
                        </td>
                      )}
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </Section>
      ))}
    </>
  );
}
