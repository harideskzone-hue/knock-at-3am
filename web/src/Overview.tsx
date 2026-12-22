import { useEffect, useState } from "react";
import { call, type Level, type Overview as OverviewData, type Result } from "./api";
import { LevelTag, Loading, NewMark, Problem, RULE_WORDS } from "./common";
import { DotChart, DotTable } from "./DotChart";
import { noteNewest } from "./live";
import { alertHref } from "./route";

const DAY = 86_400_000;

export function Overview({ refresh }: { refresh: number }) {
  const [end, setEnd] = useState<number | null>(null);
  const [got, setGot] = useState<Result<OverviewData> | null>(null);
  const [tries, setTries] = useState(0);

  useEffect(() => {
    void end;
    void tries;
    setGot(null);
  }, [end, tries]);

  useEffect(() => {
    void refresh;
    void tries;
    const q = end === null ? "" : `?end=${end}`;
    let live = true;
    void call<OverviewData>(`/api/overview${q}`).then((r) => {
      if (!live) return;
      if (r.ok) noteNewest(r.value.newest_id);
      setGot(r);
    });
    return () => {
      live = false;
    };
  }, [refresh, end, tries]);

  if (got === null) return <Loading what="the overview" />;
  if (!got.ok)
    return <Problem message={got.message} busy={got.busy} retry={() => setTries((n) => n + 1)} />;
  const o = got.value;
  const empty = o.records === 0;
  const windowTo = o.dots.window_to;
  const isLatest = end === null || (o.last_ts !== null && windowTo >= o.last_ts);

  return (
    <div className="overview">
      <h1 className="sentence" data-testid="sentence">
        {o.sentence}
      </h1>
      {empty ? (
        <p className="state" data-testid="empty">
          No logins yet. <a href="#/import">Import a file</a> or <a href="#/add">add a login</a>.
        </p>
      ) : null}
      <dl className="facts" data-testid="facts">
        <div>
          <dt>Records read</dt>
          <dd data-testid="records">{o.records.toLocaleString("en-IN")}</dd>
        </div>
        <div>
          <dt>Rejected rows</dt>
          <dd>{o.rejected_rows.toLocaleString("en-IN")}</dd>
        </div>
        <div>
          <dt>Unknown cities</dt>
          <dd>
            {o.distance_not_checked.toLocaleString("en-IN")}{" "}
            <span className="muted">distance not checked</span>
          </dd>
        </div>
        {(["High", "Medium", "Low"] as Level[]).map((lv) => (
          <div key={lv}>
            <dt>
              <LevelTag level={lv} /> alerts
            </dt>
            <dd>
              <a href={`#/alerts?level=${lv}`} data-testid={`count-${lv}`}>
                {o.alerts.by_level[lv] ?? 0}
              </a>
            </dd>
          </div>
        ))}
        {Object.entries(o.alerts.by_rule).map(([rule, n]) => (
          <div key={rule}>
            <dt>{RULE_WORDS[rule]}</dt>
            <dd>
              <a href={`#/alerts?rule=${rule}`}>{n}</a>
            </dd>
          </div>
        ))}
        <div>
          <dt>Dates</dt>
          <dd>
            {o.first_ts !== null && o.last_ts !== null
              ? `${new Date(o.first_ts).toISOString().slice(0, 10)} to ${new Date(o.last_ts).toISOString().slice(0, 10)} (UTC)`
              : "none"}
          </dd>
        </div>
      </dl>
      <p className="note">{o.order_note}</p>
      {!empty && (
        <div className="overview-body">
          <section className="chart-panel" aria-labelledby="chart-heading">
            <h2 id="chart-heading">Every login, latest 30 days of the data shown</h2>
            <div className="controls">
              <button
                type="button"
                onClick={() => setEnd(windowTo - 30 * DAY)}
                disabled={o.dots.earlier_end === null}
              >
                Earlier 30 days
              </button>
              <button type="button" onClick={() => setEnd(windowTo + 30 * DAY)} disabled={isLatest}>
                Later 30 days
              </button>
              <button type="button" onClick={() => setEnd(null)} disabled={end === null}>
                Latest
              </button>
            </div>
            {o.dots.combined && (
              <p className="note" data-testid="combined-note">
                {o.dots.combined_note}
              </p>
            )}
            <DotChart
              dots={o.dots.items}
              from={o.dots.window_from}
              to={o.dots.window_to}
              tz={o.company_time_zone}
              onOpen={(id) => {
                window.location.hash = alertHref(id);
              }}
            />
            <DotTable dots={o.dots.items} tz={o.company_time_zone} />
          </section>
          <aside className="worst" aria-labelledby="worst-heading">
            <h2 id="worst-heading">Read these first</h2>
            {o.worst.length === 0 ? (
              <p>No alerts.</p>
            ) : (
              <ol data-testid="worst">
                {o.worst.map((w) => (
                  <li key={w.id}>
                    <a href={alertHref(w.id)} data-testid="worst-link">
                      <LevelTag level={w.level} /> <strong>{w.user_name}</strong>{" "}
                      <NewMark id={w.id} />
                      <span className="reason">{w.reason}</span>
                      <span className="muted">
                        {RULE_WORDS[w.rule]} · {w.last_local}
                      </span>
                    </a>
                  </li>
                ))}
              </ol>
            )}
            <p>
              <a href="#/alerts">All {o.alerts.total} alerts</a>
            </p>
          </aside>
        </div>
      )}
    </div>
  );
}
