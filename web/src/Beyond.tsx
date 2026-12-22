import { useEffect, useState } from "react";
import { type Beyond, call, type NoticeOut } from "./api";
import { alertHref } from "./route";
import { num } from "./time";

/* new-country-1: a fixed rule beyond the three required ones. Its notices are never alerts and
   never counted with them. */

export function BeyondLine({ b }: { b: Beyond }) {
  if (b.line === "") return null;
  return (
    <p className="beyond-line" data-testid="beyond-line">
      <button
        type="button"
        className="as-link"
        onClick={() => {
          const panel = document.getElementById("beyond-panel");
          panel?.scrollIntoView({ block: "start" });
          panel?.focus({ preventScroll: true });
        }}
      >
        {b.line}
      </button>
    </p>
  );
}

function Notice({ n }: { n: NoticeOut }) {
  return (
    <li data-testid="notice" data-caught={n.caught ? "yes" : "no"}>
      <p className="notice-text">{n.text}</p>
      <p className="muted">
        {n.local} company time · fixed rule {n.rule}
        {n.caught && n.alert_id !== null && (
          <>
            {" · "}
            <a href={alertHref(n.alert_id)}>also in a required alert</a>
          </>
        )}
      </p>
      <p className="original">
        <span className="muted">Original line: </span>
        <code>{n.record.raw_text}</code>{" "}
        <span className="muted">
          {n.record.file_name}, line {n.record.line_no}
        </span>
      </p>
    </li>
  );
}

export function BeyondPanel({ b }: { b: Beyond }) {
  const [more, setMore] = useState<NoticeOut[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    void b;
    setMore([]);
  }, [b]);
  const all = [...b.items, ...more];
  const uncaught = all.filter((n) => !n.caught);
  const caught = all.filter((n) => n.caught);
  async function showMore() {
    const r = await call<Beyond>(`/api/notices?offset=${all.length}&limit=50`);
    if (r.ok) setMore((m) => [...m, ...r.value.items]);
    else setProblem(r.message);
  }
  return (
    <section
      className="beyond-panel"
      id="beyond-panel"
      tabIndex={-1}
      aria-labelledby="beyond-heading"
      data-testid="beyond-panel"
    >
      <h2 id="beyond-heading">Beyond the three rules: logins from a new country</h2>
      <p className="muted">
        A fixed, visible rule (new-country-1): a successful login from a country this person has
        never logged in from, after at least 10 earlier successful logins on at least 5 days. These
        are notices, not required alerts, and are not counted in the alert totals.
      </p>
      {b.items.length === 0 ? (
        <p>No login from a new country.</p>
      ) : (
        <>
          {uncaught.length > 0 && (
            <>
              <h3>No required rule caught these</h3>
              <ul className="notices" data-testid="notices-uncaught">
                {uncaught.map((n) => (
                  <Notice key={n.event_id} n={n} />
                ))}
              </ul>
            </>
          )}
          {caught.length > 0 && (
            <>
              <h3>Also in a required alert</h3>
              <ul className="notices" data-testid="notices-caught">
                {caught.map((n) => (
                  <Notice key={n.event_id} n={n} />
                ))}
              </ul>
            </>
          )}
          <p className="muted" data-testid="beyond-shown">
            Showing {num(all.length)} of {num(b.total)}.
          </p>
          {all.length < b.total && (
            <button type="button" onClick={() => void showMore()}>
              Show more
            </button>
          )}
          {problem && <p className="bad">{problem}</p>}
        </>
      )}
    </section>
  );
}
