import { useCallback, useEffect, useState } from "react";
import { fetchHealth, type HealthState } from "./health";

export function HealthStatus() {
  const [state, setState] = useState<HealthState>({ kind: "loading" });
  const check = useCallback(async () => {
    setState({ kind: "loading" });
    setState(await fetchHealth());
  }, []);
  useEffect(() => {
    void check();
  }, [check]);
  return (
    <section className="health" aria-label="Server status" aria-live="polite">
      <div data-testid="status" data-state={state.kind}>
        {state.kind === "loading" && <p>Checking the server…</p>}
        {state.kind === "ok" && (
          <p>
            <span className="good">Server healthy</span> · version{" "}
            <span data-testid="version">{state.health.version}</span> · schema{" "}
            <span data-testid="schema-version">{state.health.schema_version}</span> · database{" "}
            <span data-testid="database">{state.health.database.status}</span>
          </p>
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
              Start it with <code>make demo</code>, then check again.
            </p>
          </div>
        )}
      </div>
      <button type="button" onClick={() => void check()} disabled={state.kind === "loading"}>
        Check again
      </button>
    </section>
  );
}
