import { useCallback, useEffect, useState } from "react";
import { fetchHealth, type HealthState } from "./health";
import { AlertsPanel } from "./AlertsPanel";
import { ImportPanel } from "./ImportPanel";

export function App() {
  const [state, setState] = useState<HealthState>({ kind: "loading" });
  const [imported, setImported] = useState(0);

  const check = useCallback(async () => {
    setState({ kind: "loading" });
    setState(await fetchHealth());
  }, []);

  useEffect(() => {
    void check();
  }, [check]);

  return (
    <main>
      <h1>VIZHI</h1>
      <p className="note">
        Health report, plain CSV import and the alerts the three rules raise. Functional only.
      </p>
      <section aria-live="polite" data-testid="status" data-state={state.kind}>
        {state.kind === "loading" && <p>Checking the server…</p>}
        {state.kind === "ok" && (
          <>
            <p className="good">Server healthy</p>
            <dl>
              <dt>Version</dt>
              <dd data-testid="version">{state.health.version}</dd>
              <dt>Schema version</dt>
              <dd data-testid="schema-version">{state.health.schema_version}</dd>
              <dt>Database</dt>
              <dd data-testid="database">{state.health.database.status}</dd>
            </dl>
          </>
        )}
        {state.kind === "unhealthy" && (
          <div role="alert">
            <p className="bad">Server reachable, but not healthy</p>
            <p data-testid="detail">{state.health.database.detail ?? "No detail was given."}</p>
            <p>
              Version {state.health.version}, schema version{" "}
              {state.health.schema_version ?? "unknown"}.
            </p>
          </div>
        )}
        {state.kind === "down" && (
          <div role="alert">
            <p className="bad">Cannot reach the VIZHI server</p>
            <p data-testid="detail">{state.message}</p>
            <p>
              Start it with <code>make dev</code>, then check again.
            </p>
          </div>
        )}
      </section>
      <button type="button" onClick={() => void check()} disabled={state.kind === "loading"}>
        Check again
      </button>
      <ImportPanel onStored={() => setImported((n) => n + 1)} />
      <AlertsPanel refresh={imported} />
    </main>
  );
}
