import { useEffect, useState } from "react";
import { type AlertList, call, type Result } from "./api";
import { LevelTag, Loading, NewMark, Problem, RULE_WORDS } from "./common";
import { noteNewest } from "./live";
import { alertHref } from "./route";
import { localDate, localToUtc } from "./time";

const PER_PAGE = 50;
const FILTERS = ["rule", "level", "user", "from", "to"] as const;

function setHash(params: URLSearchParams) {
  const q = params.toString();
  window.location.hash = q ? `#/alerts?${q}` : "#/alerts";
}

export function AlertCentre({ params, refresh }: { params: URLSearchParams; refresh: number }) {
  const [got, setGot] = useState<Result<AlertList> | null>(null);
  const [tz, setTz] = useState("Asia/Kolkata");
  const [tries, setTries] = useState(0);
  const page = Math.max(1, Number(params.get("page") ?? "1") || 1);
  const key = params.toString();

  // A different question shows "Loading" instead of the last answer; a live refresh does not.
  useEffect(() => {
    void key;
    void page;
    void tries;
    setGot(null);
  }, [key, page, tries]);

  useEffect(() => {
    void refresh;
    void tries;
    const p = new URLSearchParams(key);
    const q = new URLSearchParams({
      limit: String(PER_PAGE),
      offset: String((page - 1) * PER_PAGE),
      sort:
        p.get("order") === "learned" ? "learned" : p.get("sort") === "newest" ? "newest" : "worst",
    });
    for (const k of ["rule", "level", "user"] as const) {
      const v = p.get(k);
      if (v) q.set(k, v);
    }
    const from = p.get("from");
    const to = p.get("to");
    if (from) q.set("since", String(localToUtc(from, tz)));
    if (to) q.set("until", String(localToUtc(to, tz, true)));
    let live = true;
    void call<AlertList>(`/api/alerts?${q}`).then((r) => {
      if (!live) return;
      if (r.ok) {
        noteNewest(r.value.newest_id);
        if (r.value.company_time_zone !== tz) setTz(r.value.company_time_zone);
      }
      setGot(r);
    });
    return () => {
      live = false;
    };
  }, [key, page, refresh, tz, tries]);

  const update = (k: string, v: string) => {
    const p = new URLSearchParams(key);
    if (v) p.set(k, v);
    else p.delete(k);
    p.delete("page");
    setHash(p);
  };
  const goPage = (n: number) => {
    const p = new URLSearchParams(key);
    if (n > 1) p.set("page", String(n));
    else p.delete("page");
    setHash(p);
  };
  const filtering = FILTERS.some((k) => params.get(k));

  return (
    <div className="centre">
      <h1>Alert centre</h1>
      <fieldset className="order-switch" data-testid="order-switch">
        <legend>Order</legend>
        <button
          type="button"
          aria-pressed={params.get("order") !== "learned"}
          onClick={() => update("order", "")}
        >
          Fixed rules
        </button>
        <button
          type="button"
          aria-pressed={params.get("order") === "learned"}
          onClick={() => update("order", "learned")}
        >
          Learned order
        </button>
        <span className="muted" id="order-help">
          {params.get("order") === "learned"
            ? " The same alerts, ranked by points from each person's usual places and hours. Points are a ranking scale, not a chance of an attack."
            : " The default: High, Medium, Low by fixed, visible rules."}
        </span>
      </fieldset>
      <form className="filters" aria-label="Filters" onSubmit={(e) => e.preventDefault()}>
        <label>
          Level
          <select
            value={params.get("level") ?? ""}
            onChange={(e) => update("level", e.target.value)}
          >
            <option value="">All levels</option>
            <option>High</option>
            <option>Medium</option>
            <option>Low</option>
          </select>
        </label>
        <label>
          Rule
          <select value={params.get("rule") ?? ""} onChange={(e) => update("rule", e.target.value)}>
            <option value="">All rules</option>
            {Object.entries(RULE_WORDS).map(([k, w]) => (
              <option key={k} value={k}>
                {w}
              </option>
            ))}
          </select>
        </label>
        <label>
          User
          <input
            type="search"
            defaultValue={params.get("user") ?? ""}
            key={`u-${params.get("user") ?? ""}`}
            onKeyDown={(e) => {
              if (e.key === "Enter") update("user", e.currentTarget.value.trim().toLowerCase());
            }}
            onBlur={(e) => update("user", e.currentTarget.value.trim().toLowerCase())}
            placeholder="exact user name"
          />
        </label>
        <label>
          From
          <input
            type="date"
            value={params.get("from") ?? ""}
            onChange={(e) => update("from", e.target.value)}
          />
        </label>
        <label>
          To
          <input
            type="date"
            value={params.get("to") ?? ""}
            onChange={(e) => update("to", e.target.value)}
          />
        </label>
        <label>
          Sort
          <select
            disabled={params.get("order") === "learned"}
            value={params.get("sort") ?? "worst"}
            onChange={(e) => update("sort", e.target.value === "worst" ? "" : e.target.value)}
          >
            <option value="worst">Worst first</option>
            <option value="newest">Newest first</option>
          </select>
        </label>
      </form>
      {got === null && <Loading what="alerts" />}
      {got && !got.ok && (
        <Problem message={got.message} busy={got.busy} retry={() => setTries((n) => n + 1)} />
      )}
      {got?.ok && (
        <Results list={got.value} page={page} filtering={filtering} goPage={goPage} tz={tz} />
      )}
    </div>
  );
}

function Results({
  list,
  page,
  filtering,
  goPage,
  tz,
}: {
  list: AlertList;
  page: number;
  filtering: boolean;
  goPage: (n: number) => void;
  tz: string;
}) {
  const pages = Math.max(1, Math.ceil(list.total / PER_PAGE));
  const first = list.total === 0 ? 0 : list.offset + 1;
  const last = list.offset + list.items.length;
  const hidden = list.all_total - list.total;
  return (
    <>
      {filtering && (
        <div className="hiding" role="status" data-testid="filters-hiding">
          <p>
            Filters are on:{" "}
            {hidden > 0
              ? `${hidden} of ${list.all_total} alerts are hidden.`
              : "no alert is hidden."}
          </p>
          <button type="button" onClick={() => (window.location.hash = "#/alerts")}>
            Clear filters
          </button>
        </div>
      )}
      <p className="showing" data-testid="showing" aria-live="polite">
        Showing {first}-{last} of {list.total}
        <span className="muted">
          {" "}
          · {list.counts.by_level.High} High, {list.counts.by_level.Medium} Medium,{" "}
          {list.counts.by_level.Low} Low ·{" "}
          {list.sort === "learned"
            ? "learned order (ledger-1), most points first"
            : list.sort === "worst"
              ? "worst first"
              : "newest first"}
          {list.sort !== "learned" && ` · ${list.order_note}`}
        </span>
      </p>
      {list.learning_off && (
        <p className="bad" role="status" data-testid="learning-off">
          {list.learning_off}
        </p>
      )}
      {list.total === 0 ? (
        <p className="state" data-testid="no-alerts">
          {filtering ? "No alert matches these filters." : "No alerts yet."}
        </p>
      ) : (
        <table className="alerts" data-testid="alert-table">
          <thead>
            <tr>
              <th scope="col">Level</th>
              <th scope="col">User</th>
              <th scope="col">Time ({tz})</th>
              <th scope="col">Reason</th>
              <th scope="col">Rule</th>
              {list.sort === "learned" && <th scope="col">Points</th>}
            </tr>
          </thead>
          <tbody>
            {list.items.map((a) => (
              <tr
                key={a.id}
                data-testid="alert-row"
                data-id={a.id}
                data-rule={a.rule}
                data-level={a.level}
              >
                <td data-label="Level">
                  <LevelTag level={a.level} /> <span className="muted">#{a.position}</span>
                </td>
                <td data-label="User">
                  <a href={alertHref(a.id)} data-testid="alert-user">
                    {a.user_name}
                  </a>{" "}
                  <NewMark id={a.id} />
                </td>
                <td data-label="Time">{a.last_local}</td>
                <td data-label="Reason" data-testid="alert-reason">
                  {a.fact}
                </td>
                <td data-label="Rule">{RULE_WORDS[a.rule]}</td>
                {list.sort === "learned" && (
                  <td data-label="Points" data-testid="points">
                    {a.points === null || a.points === undefined ? "" : (a.points / 100).toFixed(2)}
                    {a.still_learning && <span className="tag"> still learning</span>}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <nav className="pager" aria-label="Pages">
        <button type="button" onClick={() => goPage(1)} disabled={page <= 1}>
          First
        </button>
        <button type="button" onClick={() => goPage(page - 1)} disabled={page <= 1}>
          Previous
        </button>
        <span data-testid="page-of">
          Page {Math.min(page, pages)} of {pages}
        </span>
        <button type="button" onClick={() => goPage(page + 1)} disabled={page >= pages}>
          Next
        </button>
        <button type="button" onClick={() => goPage(pages)} disabled={page >= pages}>
          Last
        </button>
      </nav>
      <p className="muted">
        Dates are company dates. Today in company time: {localDate(Date.now(), tz)}.
      </p>
    </>
  );
}
