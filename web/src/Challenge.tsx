import { useEffect, useRef, useState } from "react";
import { call, type Result, type S } from "./api";
import { LevelTag, Problem, RULE_WORDS } from "./common";
import { Eye, Icon } from "./fx";
import { num, plural } from "./time";

type ScenarioIn = S["ScenarioIn"];
type TemplateOut = S["TemplateOut"];
type ChallengeResult = S["ChallengeResult"];
type Column = S["Column"];

const BLANK: ScenarioIn = {
  person: "judge.one",
  home_city: "Chennai",
  other_city: "Istanbul",
  start: "2026-12-20 10:00",
  gap_minutes: 20,
  failed_tries: 6,
  accounts: 1,
  history_days: 14,
  ends_with_success: true,
};

function runChallenge(s: ScenarioIn): Promise<Result<ChallengeResult>> {
  return call<ChallengeResult>("/api/challenge", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-VIZHI-Request": "1" },
    body: JSON.stringify(s),
  });
}

/* Judge Challenge: build a scenario (or start from a template), say "caught" or "quiet", run it
   through the real import and rules on a temporary copy of the database, and compare. */
export function Challenge() {
  const [templates, setTemplates] = useState<TemplateOut[]>([]);
  const [s, setS] = useState<ScenarioIn>(BLANK);
  const [honest, setHonest] = useState(false);
  const [guess, setGuess] = useState<"caught" | "quiet" | null>(null);
  const own = useRef<HTMLDetailsElement>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [out, setOut] = useState<Result<ChallengeResult> | null>(null);
  const [said, setSaid] = useState<"caught" | "quiet" | null>(null);

  useEffect(() => {
    void call<TemplateOut[]>("/api/challenge/templates").then((r) => {
      if (r.ok) setTemplates(r.value);
    });
  }, []);

  const set = (patch: Partial<ScenarioIn>) => {
    setS((x) => ({ ...x, ...patch }));
    setHonest(false);
    setOut(null);
  };
  const int = (v: string) => (v === "" ? 0 : Math.trunc(Number(v)));

  async function run() {
    if (guess === null) return;
    setBusy(true);
    setOut(null);
    setSaid(guess);
    setOut(await runChallenge(s));
    setBusy(false);
  }

  return (
    <div className="challenge">
      <h1>Judge challenge</h1>
      <p className="note">
        Pick an attack, guess, then run it through the real rules on a temporary copy. Your records
        never change.
      </p>

      <section aria-labelledby="templates-heading">
        <h2 id="templates-heading" className="sr-only">
          Choose an attack
        </h2>
        <ul className="templates" data-testid="templates">
          {templates.map((t) => (
            <li key={t.key} className={picked === t.key ? "picked" : undefined}>
              <Icon name={t.key} />
              <span className="tick" aria-hidden="true" />
              <button
                type="button"
                data-testid={`template-${t.key}`}
                aria-pressed={picked === t.key}
                onClick={() => {
                  setS(t.scenario);
                  setHonest(t.honest);
                  setPicked(t.key);
                  setOut(null);
                }}
              >
                {t.title}
              </button>
              <span className="muted"> {t.about}</span>
            </li>
          ))}
        </ul>
      </section>

      <form
        className="panel challenge-form"
        aria-labelledby="build-heading"
        onInvalidCapture={() => {
          if (own.current) own.current.open = true;
        }}
        onSubmit={(e) => {
          e.preventDefault();
          void run();
        }}
      >
        <fieldset className="guess">
          <legend id="build-heading">Your guess</legend>
          <label className="inline">
            <input
              type="radio"
              name="guess"
              checked={guess === "caught"}
              onChange={() => setGuess("caught")}
            />{" "}
            Caught
          </label>
          <label className="inline">
            <input
              type="radio"
              name="guess"
              checked={guess === "quiet"}
              onChange={() => setGuess("quiet")}
            />{" "}
            Quiet
          </label>
        </fieldset>
        <button type="submit" disabled={busy || guess === null} aria-describedby="run-help">
          Run it <Icon name="go" />
        </button>
        <span className="muted" id="run-help">
          {" "}
          {guess === null ? "Choose Caught or Quiet first." : "Runs in about a second."}
        </span>
        <p className="muted" data-testid="scenario-words">
          Each account: {plural(s.history_days ?? 14, "earlier day")} with a successful{" "}
          {s.home_city} login at 10:00; on the day, a successful {s.home_city} login at{" "}
          {s.start.slice(11) || "?"}; {plural(s.gap_minutes, "minute")} later{" "}
          {s.failed_tries > 0
            ? `${plural(s.failed_tries, "failed login")} from ${s.other_city}, one minute apart`
            : `nothing failed`}
          {(s.ends_with_success ?? true) ? `, then a successful login from ${s.other_city}.` : "."}
        </p>
        <details className="own" ref={own}>
          <summary>Change this attack or build your own</summary>

          <div className="fields">
            <label>
              Person
              <input value={s.person} onChange={(e) => set({ person: e.target.value })} required />
            </label>
            <label>
              Home city
              <input
                value={s.home_city}
                onChange={(e) => set({ home_city: e.target.value })}
                required
              />
            </label>
            <label>
              Other city
              <input
                value={s.other_city}
                onChange={(e) => set({ other_city: e.target.value })}
                required
              />
            </label>
            <label>
              Day and time of the home login (YYYY-MM-DD HH:MM)
              <input
                value={s.start}
                onChange={(e) => set({ start: e.target.value })}
                required
                pattern="\d{4}-\d{2}-\d{2} \d{2}:\d{2}"
              />
            </label>
            <label>
              Gap to the other city (minutes)
              <input
                type="number"
                min={0}
                max={1440}
                value={s.gap_minutes}
                onChange={(e) => set({ gap_minutes: int(e.target.value) })}
              />
            </label>
            <label>
              Failed tries from the other city
              <input
                type="number"
                min={0}
                max={20}
                value={s.failed_tries}
                onChange={(e) => set({ failed_tries: int(e.target.value) })}
              />
            </label>
            <label>
              Accounts
              <input
                type="number"
                min={1}
                max={5}
                value={s.accounts ?? 1}
                onChange={(e) => set({ accounts: int(e.target.value) })}
              />
            </label>
            <label>
              Earlier days of usual logins
              <input
                type="number"
                min={0}
                max={30}
                value={s.history_days ?? 14}
                onChange={(e) => set({ history_days: int(e.target.value) })}
              />
            </label>
            <label className="inline">
              <input
                type="checkbox"
                checked={s.ends_with_success ?? true}
                onChange={(e) => set({ ends_with_success: e.target.checked })}
              />{" "}
              Ends with a successful login from the other city
            </label>
          </div>
        </details>
      </form>

      <div aria-live="polite" data-testid="challenge-result">
        {busy && <p role="status">Running on a temporary copy…</p>}
        {out && !out.ok && <Problem message={out.message} busy={out.busy} />}
        {out?.ok && <Outcome r={out.value} said={said} honest={honest} />}
      </div>
    </div>
  );
}

/** Show the answer without the presenter having to scroll. */
function bringIntoView(el: HTMLElement | null) {
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  el?.scrollIntoView({ block: "start", behavior: calm ? "auto" : "smooth" });
}

function Verdict({ caught }: { caught: boolean }) {
  return (
    <span className={caught ? "verdict caught" : "verdict quiet"} data-testid="verdict">
      {caught ? "Caught" : "Quiet"}
    </span>
  );
}

function ColumnView({ title, c, id }: { title: string; c: Column; id: string }) {
  return (
    <section className="column" aria-labelledby={`${id}-heading`} data-testid={id}>
      <h3 id={`${id}-heading`}>
        <span className="title">
          {id === "col-vizhi" && <Eye />} {title}
        </span>{" "}
        <Verdict caught={c.caught} />
      </h3>
      {c.raised.length === 0 ? (
        <p className="none">Nothing raised.</p>
      ) : (
        <ul>
          {c.raised.map((x) => (
            <li
              key={`${x.kind}-${x.rule}-${x.user_key}-${x.first_ts}-${x.last_ts}`}
              data-testid="raised"
            >
              {x.level ? <LevelTag level={x.level as "High" | "Medium" | "Low"} /> : null}{" "}
              <strong>{x.kind === "link" ? "Suspected" : x.user_name}</strong>{" "}
              <span className="muted">
                {x.kind === "notice"
                  ? "new country (fixed rule new-country-1, a notice)"
                  : x.kind === "link"
                    ? "Suspected shared source (not proof)"
                    : RULE_WORDS[x.rule]}
              </span>
              <span className="reason">{x.text}</span>
              {x.reasons.length > 0 && (
                <span className="muted">Why this level: {x.reasons.join("; ")}</span>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Outcome({
  r,
  said,
  honest,
}: {
  r: ChallengeResult;
  said: "caught" | "quiet" | null;
  honest: boolean;
}) {
  const vizhi = r.vizhi.caught ? "caught" : "quiet";
  return (
    <section className="outcome" aria-labelledby="result-heading" ref={bringIntoView}>
      <h2 id="result-heading" className="sr-only">
        What happened
      </h2>
      <p className="guess-check" data-testid="guess-check">
        You said <strong>{said}</strong>. Vizhi: <strong>{vizhi}</strong>.{" "}
        {said === vizhi ? "Your guess was right." : "Your guess was not right."}
      </p>
      {honest && r.vizhi.caught && (
        <p className="bad" data-testid="honest-note">
          This is an honest business trip, and Vizhi flagged it anyway: a false alarm. Someone would
          ask the person, and the answer closes it.
        </p>
      )}
      <div className="columns">
        <ColumnView title="Three rules alone" c={r.rules} id="col-rules" />
        <ColumnView title="Vizhi" c={r.vizhi} id="col-vizhi" />
      </div>
      <p className="muted" data-testid="vizhi-includes">
        Vizhi is the three required rules, the fixed new-country check and suspected shared sources
        (3 or more accounts with failed logins from one city new to each, within 6 hours; suspected,
        never proof). Ran in {num(Math.round(r.took_ms))} ms on a temporary copy; your records did
        not change.
      </p>
      {r.rejected.length > 0 && (
        <p className="bad" data-testid="rejected">
          {plural(r.rejected.length, "row")} rejected: {r.rejected.join("; ")}
        </p>
      )}
      {!r.vizhi.caught && (
        <div data-testid="changes">
          <h3>The smallest single change that would be caught</h3>
          {r.changes.length === 0 ? (
            <p>
              None was found: {plural(r.change_runs, "run")} of the rules, each with one setting
              changed, stayed quiet.
            </p>
          ) : (
            <>
              <p className="muted">
                Found by running the rules again with one setting changed (
                {plural(r.change_runs, "run")}). One line per setting, smallest change first.
              </p>
              <ul>
                {r.changes.map((c) => (
                  <li key={c.setting} data-testid="change">
                    With {c.words}: caught by {c.caught_by.join(" and ")}.
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
      <details data-testid="lines">
        <summary>Original lines ({num(r.lines.length)})</summary>
        <table>
          <thead>
            <tr>
              <th scope="col">Line</th>
              <th scope="col">Company time</th>
              <th scope="col">Original line, exactly as imported</th>
            </tr>
          </thead>
          <tbody>
            {r.lines.map((l) => (
              <tr key={l.line_no}>
                <td>{l.line_no}</td>
                <td>{l.local}</td>
                <td>
                  <code>{l.raw_text}</code>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </section>
  );
}
