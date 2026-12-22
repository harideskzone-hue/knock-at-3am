import { useEffect, useState } from "react";
import { call, type AlertDetail as Detail, type Result } from "./api";
import { LevelTag, Loading, Problem, RULE_WORDS } from "./common";
import { canGoBack } from "./route";

function Kind({ kind }: { kind: "observed" | "calculated" }) {
  return (
    <span className={`kind kind-${kind}`}>{kind === "observed" ? "Observed" : "Calculated"}</span>
  );
}

export function AlertDetail({ id, version }: { id: number; version: number }) {
  const [got, setGot] = useState<Result<Detail> | null>(null);
  const [tries, setTries] = useState(0);
  useEffect(() => {
    void id;
    void tries;
    setGot(null);
  }, [id, tries]);
  useEffect(() => {
    void version;
    void tries;
    let live = true;
    void call<Detail>(`/api/alerts/${id}`).then((r) => {
      if (live) setGot(r);
    });
    return () => {
      live = false;
    };
  }, [id, version, tries]);

  const back = (
    <p>
      {/* biome-ignore lint/a11y/useValidAnchor: a real link to the alert centre; it steps back in the page's history instead when the user came from another screen */}
      <a
        href="#/alerts"
        data-testid="back"
        onClick={(e) => {
          if (canGoBack()) {
            e.preventDefault();
            window.history.back();
          }
        }}
      >
        ← Back
      </a>
    </p>
  );
  if (got === null) return <Loading what={`alert #${id}`} />;
  if (!got.ok)
    return (
      <>
        {back}
        <Problem message={got.message} busy={got.busy} retry={() => setTries((n) => n + 1)} />
      </>
    );
  const a = got.value;
  return (
    <article className="detail" data-testid="detail">
      {back}
      <h1>
        <LevelTag level={a.level} /> {a.user_name}: {RULE_WORDS[a.rule]}
      </h1>
      <p className="lead" data-testid="current-reason">
        <Kind kind="calculated" /> {a.reason}
      </p>
      <section aria-labelledby="why-heading">
        <h2 id="why-heading">Why it is at place {a.position} in the list</h2>
        <ul data-testid="why">
          {a.reasons.map((r) => (
            <li key={r}>
              <Kind kind="calculated" /> {r}
            </li>
          ))}
        </ul>
        <p className="note">
          {a.order_note} Order version {a.order_version}. Level {a.level} is a fixed rule, not a
          score.
        </p>
      </section>
      <section aria-labelledby="facts-heading">
        <h2 id="facts-heading">What was observed and what was calculated</h2>
        <ul className="statements" data-testid="statements">
          {a.statements.map((s) => (
            <li key={s.text}>
              <Kind kind={s.kind} /> {s.text}
            </li>
          ))}
        </ul>
      </section>
      <section aria-labelledby="records-heading">
        <h2 id="records-heading">Every record, in time order</h2>
        <RecordTable records={a.records} tz={a.company_time_zone} testid="records" />
        {a.guessed_by.length > 0 && (
          <>
            <h3>The successful login after the failures</h3>
            <RecordTable records={a.guessed_by} tz={a.company_time_zone} testid="guessed" />
          </>
        )}
      </section>
      <section aria-labelledby="limits-heading">
        <h2 id="limits-heading">Rule limits used</h2>
        {a.alerts.map((s) => (
          <dl key={s.id} className="limits" data-testid="limits">
            {Object.entries(s.params).map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{String(v)}</dd>
              </div>
            ))}
          </dl>
        ))}
      </section>
      <section aria-labelledby="notes-heading">
        <h2 id="notes-heading">Notes and history</h2>
        <h3>Reason stored when the alert was first raised</h3>
        <ul data-testid="original-reasons">
          {a.alerts.map((s) => (
            <li key={s.id}>
              <Kind kind="calculated" /> Alert #{s.id}, raised{" "}
              {new Date(s.created_at).toISOString()}: {s.reason}
            </li>
          ))}
        </ul>
        {a.notes.length === 0 ? (
          <p>No merge or late-record notes.</p>
        ) : (
          <ul data-testid="notes">
            {a.notes.map((n) => {
              let text = n.detail;
              try {
                const d = JSON.parse(n.detail) as {
                  text?: string;
                  alerts?: number[];
                  event_ids?: number[];
                };
                text = `${d.text ?? ""}${d.alerts ? ` (alerts ${d.alerts.join(", ")})` : ""}${d.event_ids ? ` (records ${d.event_ids.join(", ")})` : ""}`;
              } catch {
                /* shown as stored */
              }
              return (
                <li key={n.id}>
                  <strong>{n.kind === "merged_with" ? "Merged" : "Late record"}</strong>: {text}
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </article>
  );
}

function RecordTable({
  records,
  tz,
  testid,
}: {
  records: Detail["records"];
  tz: string;
  testid: string;
}) {
  return (
    <table className="records" data-testid={testid}>
      <thead>
        <tr>
          <th scope="col">Time ({tz})</th>
          <th scope="col">City</th>
          <th scope="col">Result</th>
          <th scope="col">Original line, exactly as received</th>
        </tr>
      </thead>
      <tbody>
        {records.map((r) => (
          <tr key={r.id} data-testid="record-row">
            <td data-label="Time">
              <Kind kind="observed" /> {r.local}
              {r.clock_problem && <span className="bad"> clock problem</span>}
            </td>
            <td data-label="City">
              {r.city ?? r.city_raw}
              {r.city === null && (
                <span className="muted"> (unknown city: distance not checked)</span>
              )}
            </td>
            <td data-label="Result">{r.success ? "Succeeded" : "Failed"}</td>
            <td data-label="Original line">
              <code
                className="raw"
                data-testid="raw-line"
                // biome-ignore lint/a11y/noNoninteractiveTabindex: keyboard users can reach and copy the original line
                tabIndex={0}
              >
                {r.raw_text}
              </code>
              <span className="muted">
                {" "}
                {r.file_name === "live" ? "live record" : r.file_name}, line {r.line_no}
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
