import { useEffect, useState } from "react";
import { call, type Level, type Overview as OverviewData, type Result } from "./api";
import { BeyondLine, BeyondPanel } from "./Beyond";
import { LevelTag, Loading, NewMark, Problem, RULE_WORDS } from "./common";
import { DotChart, DotTable } from "./DotChart";
import { noteNewest } from "./live";
import { alertHref } from "./route";
import { dayRange, num, plural } from "./time";

const RULE_SHORT: Record<string, string> = {
  BURST: "bursts",
  TWO_CITY: "two cities",
  NIGHT: "night",
};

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
  const d = o.dots;
  const shown = d.days.length;
  const outside = [
    d.before > 0 ? plural(d.before, "earlier login") : "",
    d.after > 0 ? plural(d.after, "later login") : "",
  ].filter(Boolean);

  return (
    <div className="overview">
      <div className="headline">
        <h1 className="sentence" data-testid="sentence">
          {o.sentence}
        </h1>
        <BeyondLine b={o.beyond} />
        {empty ? (
          <p className="state" data-testid="empty">
            No logins yet. <a href="#/import">Import a file</a> or <a href="#/add">add a login</a>.
          </p>
        ) : null}
      </div>
      <aside className="worst" aria-labelledby="worst-heading" data-testid="worst">
        <h2 id="worst-heading">Read these first</h2>
        {o.worst.length === 0 ? (
          <p>No alerts.</p>
        ) : (
          <ol>
            {o.worst.map((w) => (
              <li key={w.id}>
                <a href={alertHref(w.id)} data-testid="worst-link">
                  <span className="who">
                    <LevelTag level={w.level} /> <strong>{w.user_name}</strong>{" "}
                    <NewMark id={w.id} />
                  </span>
                  <span className="reason" data-testid="fact">
                    {w.fact}
                  </span>
                  <span className="muted">
                    {RULE_WORDS[w.rule]} · {w.last_local}
                  </span>
                </a>
              </li>
            ))}
          </ol>
        )}
        <p className="worst-foot">
          <a href="#/alerts">All {plural(o.alerts.total, "alert")}</a>
          <span className="muted">{o.order_note}</span>
        </p>
      </aside>
      <section className="numbers" aria-label="Numbers">
        <ul className="level-counts" data-testid="level-counts">
          {(["High", "Medium", "Low"] as Level[]).map((lv) => (
            <li key={lv}>
              <a href={`#/alerts?level=${lv}`} data-testid={`count-${lv}`}>
                <LevelTag level={lv} /> <span className="n">{num(o.alerts.by_level[lv] ?? 0)}</span>
              </a>
            </li>
          ))}
          {Object.entries(o.alerts.by_rule).map(([rule, n]) => (
            <li key={rule} className="rule-count">
              <a href={`#/alerts?rule=${rule}`} title={RULE_WORDS[rule]}>
                {num(n)} {RULE_SHORT[rule] ?? rule}
              </a>
            </li>
          ))}
        </ul>
        <p className="small-facts" data-testid="small-facts">
          <span data-testid="records">{plural(o.records, "record")}</span> ·{" "}
          {plural(o.rejected_rows, "rejected row")} ·{" "}
          {o.distance_not_checked === 1
            ? "1 unknown city"
            : `${num(o.distance_not_checked)} unknown cities`}{" "}
          (distance not checked) ·{" "}
          <span data-testid="dates">
            {o.first_day !== null && o.last_day !== null
              ? dayRange(o.first_day, o.last_day)
              : "no dates"}
          </span>
        </p>
        {o.clock_problems > 0 && (
          <p className="future-dates bad" data-testid="future-dates">
            {o.clock_problems === 1
              ? "1 login has a future date. Check its year."
              : `${num(o.clock_problems)} logins have a future date. Check their years.`}
          </p>
        )}
      </section>
      {!empty && (
        <section className="chart-panel" aria-labelledby="chart-heading">
          <div className="chart-head">
            <h2 id="chart-heading">
              Every login, {dayRange(d.days[0] ?? "", d.days[shown - 1] ?? "")} ({shown} days,
              company time)
            </h2>
            <div className="controls">
              <button
                type="button"
                onClick={() => setEnd(d.earlier_end)}
                disabled={d.earlier_end === null}
              >
                Earlier {shown} days
              </button>
              <button
                type="button"
                onClick={() => setEnd(d.later_end)}
                disabled={d.later_end === null}
              >
                Later {shown} days
              </button>
              <button type="button" onClick={() => setEnd(null)} disabled={end === null}>
                Latest
              </button>
            </div>
          </div>
          {outside.length > 0 && (
            <p className="note" data-testid="outside">
              {outside.join(" and ")} {d.before + d.after === 1 ? "is" : "are"} outside these{" "}
              {shown} days.
            </p>
          )}
          {d.combined && (
            <p className="note" data-testid="combined-note">
              {d.combined_note}
            </p>
          )}
          <DotChart
            dots={d.items}
            days={d.days}
            marks={d.alerts}
            onOpen={(id) => {
              window.location.hash = alertHref(id);
            }}
          />
          <DotTable dots={d.items} tz={o.company_time_zone} />
        </section>
      )}
      {!empty && <BeyondPanel b={o.beyond} />}
    </div>
  );
}
