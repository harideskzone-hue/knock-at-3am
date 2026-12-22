import { useCallback, useEffect, useState } from "react";
import {
  type EventPage,
  type ImportList,
  type ImportResult,
  loadEvents,
  loadImports,
  loadRejected,
  type Overlap,
  type OverlapChoice,
  type RejectedPage,
  sendImport,
} from "./imports";

type Shown = {
  result: ImportResult;
  rejected: RejectedPage | null;
  events: EventPage | null;
};

// Everything that came from a file is rendered as a React text node, never as HTML.
export function ImportPanel({ onStored }: { onStored?: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [keepAll, setKeepAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [choice, setChoice] = useState<OverlapChoice | null>(null);
  const [shown, setShown] = useState<Shown | null>(null);
  const [past, setPast] = useState<ImportList | null>(null);

  const refreshPast = useCallback(async () => {
    const r = await loadImports();
    setPast(r.ok ? r.value : null);
  }, []);

  useEffect(() => {
    void refreshPast();
  }, [refreshPast]);

  async function run(preview: boolean, chosen?: Overlap) {
    if (!file) return;
    setBusy(true);
    setError(null);
    setChoice(null);
    setShown(null);
    const overlap: Overlap = chosen ?? (keepAll ? "keep_all" : "ask");
    const out = await sendImport(file, { overlap, preview });
    if (!out.ok) {
      if (out.choice) setChoice(out.choice);
      else setError(out.message);
      setBusy(false);
      return;
    }
    const result = out.value;
    let rejected: RejectedPage | null = null;
    let events: EventPage | null = null;
    if (result.id !== null) {
      const [rj, ev] = await Promise.all([loadRejected(result.id), loadEvents(result.id)]);
      rejected = rj.ok ? rj.value : null;
      events = ev.ok ? ev.value : null;
    }
    setShown({ result, rejected, events });
    setBusy(false);
    if (!preview) {
      void refreshPast();
      onStored?.();
    }
  }

  return (
    <section data-testid="import" aria-labelledby="import-heading">
      <p className="note">
        Choose a CSV file with user, time, city and success columns. Nothing is stored until you
        press Import.
      </p>
      <p>
        <input
          type="file"
          accept=".csv,.txt,text/csv"
          data-testid="file"
          aria-label="CSV file"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />
      </p>
      <p>
        <label>
          <input
            type="checkbox"
            checked={keepAll}
            data-testid="keep-all"
            onChange={(e) => setKeepAll(e.target.checked)}
          />{" "}
          Keep every row, even ones that look identical to records already stored
        </label>
      </p>
      <p>
        <button type="button" disabled={!file || busy} onClick={() => void run(true)}>
          Preview
        </button>{" "}
        <button type="button" disabled={!file || busy} onClick={() => void run(false)}>
          Import
        </button>
      </p>
      {busy && <p>Working…</p>}
      {choice && (
        <div role="alert" data-testid="overlap-choice">
          <p className="bad">Nothing was stored yet: you need to decide</p>
          <p>
            <span data-testid="choice-skipped">{choice.rows_skipped}</span>{" "}
            {choice.rows_skipped === 1 ? "row in this file looks" : "rows in this file look"}{" "}
            exactly like records already stored, and{" "}
            <span data-testid="choice-failed">{choice.rows_skipped_failed}</span> of them are failed
            logins. If this file overlaps an earlier export, they are copies and should be skipped.
            If they are separate events (for example, several failed logins in the same minute),
            keep them all, or an alert could be missed.
          </p>
          <p>
            <button type="button" disabled={busy} onClick={() => void run(false, "skip")}>
              Skip the copies
            </button>{" "}
            <button type="button" disabled={busy} onClick={() => void run(false, "keep_all")}>
              Keep them all
            </button>
          </p>
        </div>
      )}
      {error && (
        <div role="alert" data-testid="import-error">
          <p className="bad">Not imported</p>
          <p data-testid="import-error-text">{error}</p>
        </div>
      )}
      {shown && <Results shown={shown} />}
      <h2>Earlier imports</h2>
      {past === null && <p>No import list available.</p>}
      {past?.total === 0 && <p data-testid="no-imports">No file has been imported yet.</p>}
      {past && past.total > 0 && (
        <>
          <ul data-testid="past-imports">
            {past.items.map((p) => (
              <li key={p.id}>
                #{p.id} <span>{p.file_name}</span>: {p.rows_ok} accepted, {p.rows_bad} rejected,{" "}
                {p.rows_skipped} skipped, {p.unknown_city} with an unknown city
              </li>
            ))}
          </ul>
          {past.total > past.items.length && (
            <p className="muted">
              The newest {past.items.length} of {past.total} files.
            </p>
          )}
        </>
      )}
      {past && past.live.requests > 0 && (
        <p data-testid="live-line">
          Live logins: {past.live.records === 1 ? "1 record" : `${past.live.records} records`} sent
          in {past.live.requests === 1 ? "1 request" : `${past.live.requests} requests`} (not files,
          so not listed above).
        </p>
      )}
    </section>
  );
}

function Results({ shown }: { shown: Shown }) {
  const { result, rejected, events } = shown;
  return (
    <div data-testid="import-result" data-preview={result.dry_run}>
      <p className="good">{result.dry_run ? "Preview only: nothing was stored" : "Imported"}</p>
      <dl>
        <dt>Records in the file</dt>
        <dd data-testid="count-records">{result.records}</dd>
        <dt>Accepted</dt>
        <dd data-testid="count-accepted">{result.rows_ok}</dd>
        <dt>Rejected</dt>
        <dd data-testid="count-rejected">{result.rows_bad}</dd>
        <dt>Skipped (already imported)</dt>
        <dd data-testid="count-skipped">{result.rows_skipped}</dd>
        <dt>Unknown city</dt>
        <dd data-testid="count-unknown">{result.unknown_city}</dd>
        <dt>Time-zone repeats (first used)</dt>
        <dd data-testid="count-ambiguous">{result.ambiguous_times}</dd>
        <dt>Times in the future (clock problem)</dt>
        <dd data-testid="count-clock">{result.clock_problems}</dd>
      </dl>
      <p data-testid="summary">{result.summary}</p>
      {result.warnings.map((w) => (
        <p role="note" className="bad" data-testid="import-warning" key={w}>
          {w}
        </p>
      ))}
      {result.rows_skipped > 0 && (
        <p role="note" className="bad" data-testid="skipped-warning">
          {result.rows_skipped === 1
            ? "1 row was skipped because it looks"
            : `${result.rows_skipped} rows were skipped because they look`}{" "}
          identical to records already stored. If they are separate events (for example, failed
          logins in the same minute), run the import again with the keep-all box ticked.
        </p>
      )}
      {rejected && rejected.items.length > 0 && (
        <>
          <h3>Rejected and skipped rows</h3>
          <table data-testid="rejected">
            <thead>
              <tr>
                <th>Line</th>
                <th>Kind</th>
                <th>Reason</th>
                <th>Original text</th>
              </tr>
            </thead>
            <tbody>
              {rejected.items.map((r) => (
                <tr key={r.id}>
                  <td>{r.line_no}</td>
                  <td>{r.kind}</td>
                  <td>{r.reason}</td>
                  <td>
                    <code>{r.raw_text}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {rejected.total > rejected.items.length && (
            <p>
              Showing the first {rejected.items.length} of {rejected.total}.
            </p>
          )}
        </>
      )}
      {events && events.items.length > 0 && (
        <>
          <h3>First accepted records</h3>
          <table data-testid="accepted">
            <thead>
              <tr>
                <th>Line</th>
                <th>User</th>
                <th>City as written</th>
                <th>Place</th>
                <th>Success</th>
              </tr>
            </thead>
            <tbody>
              {events.items.map((e) => (
                <tr key={e.id}>
                  <td>{e.line_no}</td>
                  <td data-testid="accepted-user">{e.user_name}</td>
                  <td>{e.city_raw}</td>
                  <td>{e.city ?? "unknown"}</td>
                  <td>{e.success ? "yes" : "no"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  );
}
