import { useEffect, useState } from "react";
import { call, type Result, type S } from "./api";
import { LevelTag, Loading, Problem, RULE_WORDS } from "./common";
import { alertHref, caseHref, personHref } from "./route";
import { plural } from "./time";

type CaseList = S["CaseList"];
type CaseItem = S["CaseItem"];
type CaseDetailOut = S["CaseDetail"];
type LinkOut = S["LinkOut"];
type ReviewOut = S["ReviewOut"];
type Decision = S["ReviewIn"]["decision"];

const DECISIONS: [Decision, string][] = [
  ["it_was_them", "It was them"],
  ["not_them", "Not them"],
  ["not_sure", "Not sure"],
];

function post<T>(url: string, body: unknown): Promise<Result<T>> {
  return call<T>(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-VIZHI-Request": "1" },
    body: JSON.stringify(body),
  });
}

/* Review: it was them / not them / not sure, with undo. Every action goes to the audit log.
   A review never removes or lowers an alert; "It was them" lets a new country teach this
   person (only this person) in the learned order. */
function ReviewPanel({
  caseId,
  decision,
  reviews,
  done,
}: {
  caseId: number;
  decision: string | null | undefined;
  reviews: ReviewOut[];
  done: () => void;
}) {
  const [reviewer, setReviewer] = useState("");
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const send = async (d: Decision) => {
    setBusy(true);
    const r = await post<ReviewOut>(`/api/cases/${caseId}/review`, { decision: d, reviewer, note });
    setBusy(false);
    setMsg(r.ok ? `Saved: ${r.value.words}, by ${r.value.reviewer}.` : r.message);
    if (r.ok) done();
  };
  const undo = async (id: number) => {
    setBusy(true);
    const r = await post<ReviewOut>(`/api/reviews/${id}/undo`, { reviewer });
    setBusy(false);
    setMsg(r.ok ? `Undone: review #${id}.` : r.message);
    if (r.ok) done();
  };
  const ready = reviewer.trim().length > 0 && !busy;
  return (
    <section aria-labelledby="review-heading" data-testid="review">
      <h2 id="review-heading">Review</h2>
      <p data-testid="review-state">
        {decision
          ? `Current review: ${DECISIONS.find(([k]) => k === decision)?.[1]}.`
          : "Not reviewed yet."}{" "}
        A review never removes or lowers an alert.
      </p>
      <label>
        Your name
        <input value={reviewer} onChange={(e) => setReviewer(e.target.value)} maxLength={80} />
      </label>{" "}
      <label>
        Note (optional)
        <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} />
      </label>
      <p>
        {DECISIONS.map(([k, w]) => (
          <button key={k} type="button" disabled={!ready} onClick={() => void send(k)}>
            {w}
          </button>
        ))}
        {!reviewer.trim() && <span className="muted"> Type your name to review.</span>}
      </p>
      {msg && (
        <p role="status" data-testid="review-msg">
          {msg}
        </p>
      )}
      {reviews.length > 0 && (
        <ul data-testid="review-history">
          {reviews.map((r) => (
            <li key={r.id} data-testid="review-row">
              #{r.id} {r.words} by {r.reviewer}, {r.local}
              {r.note && ` ("${r.note}")`}
              {r.undone_by ? (
                <span className="muted">
                  {" "}
                  · undone by {r.undone_by}, {r.undone_local}
                </span>
              ) : (
                <>
                  {" "}
                  <button type="button" disabled={!ready} onClick={() => void undo(r.id)}>
                    Undo #{r.id}
                  </button>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function useFetch<T>(url: string, refresh: number): [Result<T> | null, () => void] {
  const [got, setGot] = useState<Result<T> | null>(null);
  const [tries, setTries] = useState(0);
  useEffect(() => {
    void refresh;
    void tries;
    let live = true;
    void call<T>(url).then((r) => {
      if (live) setGot(r);
    });
    return () => {
      live = false;
    };
  }, [url, refresh, tries]);
  return [got, () => setTries((n) => n + 1)];
}

function Links({ links }: { links: LinkOut[] }) {
  if (links.length === 0) return null;
  return (
    <section aria-labelledby="links-heading" data-testid="links">
      <h2 id="links-heading">Suspected shared sources</h2>
      <ul className="links">
        {links.map((k) => (
          <li key={k.id} data-testid="link">
            <strong>Suspected</strong> · {k.city} · {plural(k.users.length, "account")}
            <p>{k.reason}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}

/* Cases: one person's related alerts grouped, worst first (by the best order-1 place among
   them). Every required alert is in exactly one case and stays in the Alert centre. */
export function Cases({ refresh }: { refresh: number }) {
  const [got, retry] = useFetch<CaseList>("/api/cases?limit=500", refresh);
  return (
    <div className="cases">
      <h1>Cases</h1>
      <p className="muted">
        A case groups one person's alerts that are within 6 hours of each other. Every alert is in
        exactly one case and is still in the Alert centre, with the same level.
      </p>
      {got === null && <Loading what="cases" />}
      {got && !got.ok && <Problem message={got.message} busy={got.busy} retry={retry} />}
      {got?.ok && (
        <>
          <p data-testid="cases-count">
            {plural(got.value.total, "case")} holding {plural(got.value.alerts_total, "alert")}.
          </p>
          <Links links={got.value.links} />
          {got.value.total === 0 ? (
            <p className="state">No cases yet.</p>
          ) : (
            <table className="alerts" data-testid="case-table">
              <thead>
                <tr>
                  <th scope="col">Worst level</th>
                  <th scope="col">Person</th>
                  <th scope="col" className="nowrap">
                    Alerts
                  </th>
                  <th scope="col">From - to</th>
                  <th scope="col">Worst alert</th>
                </tr>
              </thead>
              <tbody>
                {got.value.items.map((c: CaseItem) => (
                  <tr key={c.id} data-testid="case-row" data-id={c.id}>
                    <td data-label="Worst level">
                      <LevelTag level={c.worst_level as "High" | "Medium" | "Low"} />{" "}
                      <span className="muted">#{c.worst_position}</span>
                    </td>
                    <td data-label="Person">
                      <a href={caseHref(c.id)} data-testid="case-user">
                        {c.user_name}
                      </a>
                      {c.link_ids.length > 0 && <span className="tag"> suspected link</span>}
                    </td>
                    <td data-label="Alerts">{c.alert_count}</td>
                    <td data-label="From - to" className="nowrap">
                      {c.first_local}
                      <br />
                      to {c.last_local}
                    </td>
                    <td data-label="Worst alert">{c.headline}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </div>
  );
}

export function CaseDetail({ id, refresh }: { id: number; refresh: number }) {
  const [got, retry] = useFetch<CaseDetailOut>(`/api/cases/${id}`, refresh);
  return (
    <div className="case">
      <p>
        <a href="#/cases">Back to cases</a>
      </p>
      {got === null && <Loading what="the case" />}
      {got && !got.ok && <Problem message={got.message} busy={got.busy} retry={retry} />}
      {got?.ok && (
        <>
          <h1>
            Case: {got.value.user_name} · {plural(got.value.alert_count, "alert")}
          </h1>
          <p>
            {got.value.first_local} - {got.value.last_local} company time (
            {got.value.company_time_zone}).{" "}
            <a href={personHref(got.value.user_key)} data-testid="person-link">
              Blind-spot map for {got.value.user_name}
            </a>
          </p>
          <ReviewPanel
            caseId={got.value.id}
            decision={got.value.decision}
            reviews={got.value.reviews}
            done={retry}
          />
          <section aria-labelledby="case-alerts-heading">
            <h2 id="case-alerts-heading">Alerts in this case</h2>
            <ul data-testid="case-alerts">
              {got.value.alerts.map((a) => (
                <li key={a.id} data-testid="case-alert">
                  <LevelTag level={a.level as "High" | "Medium" | "Low"} />{" "}
                  <span className="muted">#{a.position}</span>{" "}
                  <a href={alertHref(a.id)}>{RULE_WORDS[a.rule]}</a>: {a.fact}
                </li>
              ))}
            </ul>
          </section>
          <Links links={got.value.links} />
          <section aria-labelledby="timeline-heading">
            <h2 id="timeline-heading">Timeline</h2>
            <table className="records" data-testid="timeline">
              <thead>
                <tr>
                  <th scope="col">Time ({got.value.company_time_zone})</th>
                  <th scope="col">City</th>
                  <th scope="col">Result</th>
                  <th scope="col" className="nowrap">
                    Alerts
                  </th>
                  <th scope="col">Original line, exactly as received</th>
                </tr>
              </thead>
              <tbody>
                {got.value.timeline.map((r) => (
                  <tr key={r.id} data-testid="timeline-row">
                    <td data-label="Time">{r.local}</td>
                    <td data-label="City">{r.city ?? r.city_raw}</td>
                    <td data-label="Result">{r.success ? "Succeeded" : "Failed"}</td>
                    <td data-label="Alerts">{r.alert_ids.map((i) => `#${i}`).join(" ")}</td>
                    <td data-label="Original line">
                      <code className="raw">{r.raw_text}</code>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </>
      )}
    </div>
  );
}
