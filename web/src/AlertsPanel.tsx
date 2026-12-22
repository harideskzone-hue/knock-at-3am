import { useEffect, useState } from "react";
import { type AlertsState, fetchAlerts } from "./alerts";

// A plain table. All text from records is rendered as React text, never as HTML.
export function AlertsPanel({ refresh }: { refresh: number }) {
  const [state, setState] = useState<AlertsState>({ kind: "loading" });

  useEffect(() => {
    void refresh;
    void fetchAlerts().then(setState);
  }, [refresh]);

  return (
    <section data-testid="alerts" aria-labelledby="alerts-heading">
      <h2 id="alerts-heading">Alerts</h2>
      {state.kind === "loading" && <p>Loading alerts…</p>}
      {state.kind === "error" && (
        <p role="alert" className="bad">
          {state.message}
        </p>
      )}
      {state.kind === "ok" && (
        <>
          <p data-testid="ranking-note">{state.list.ranking_note}</p>
          <p data-testid="distance-not-checked">
            {state.list.distance_not_checked} record(s) have an unknown city: distance not checked.
          </p>
          <p>
            <span data-testid="alert-total">{state.list.total}</span> alert(s). Times are company
            time ({state.list.company_time_zone}).
          </p>
          {state.list.items.length > 0 && (
            <table data-testid="alert-table">
              <thead>
                <tr>
                  <th>User</th>
                  <th>Time</th>
                  <th>Rule</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {state.list.items.map((a) => (
                  <tr key={a.id} data-testid="alert-row" data-rule={a.rule}>
                    <td data-testid="alert-user">{a.user_name}</td>
                    <td>{a.last_local}</td>
                    <td>{a.rule}</td>
                    <td data-testid="alert-reason">{a.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </section>
  );
}
