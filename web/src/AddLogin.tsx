import { useEffect, useState } from "react";
import { type AlertList, type Beyond, call, type LiveResult, postEvents, type Result } from "./api";
import { LevelTag, NewMark, Problem, RULE_WORDS } from "./common";
import { noteNewest } from "./live";
import { alertHref } from "./route";
import { localTimeToUtc, nowLocal, plural } from "./time";

const TZ = "Asia/Kolkata";
const DAY = 86_400_000;

function plusMinutes(local: string, n: number): string {
  const [d = "", t = ""] = local.split(" ");
  const [y = 1970, m = 1, day = 1] = d.split("-").map(Number);
  const [h = 0, mi = 0] = t.split(":").map(Number);
  const x = new Date(Date.UTC(y, m - 1, day, h, mi + n));
  return x.toISOString().slice(0, 16).replace("T", " ");
}

export function AddLogin({ refresh }: { refresh: number }) {
  const [user, setUser] = useState("demo.user");
  const [city, setCity] = useState("Chennai");
  const [time, setTime] = useState(() => nowLocal(TZ));
  const [ok, setOk] = useState(true);
  const [busy, setBusy] = useState(false);
  const [out, setOut] = useState<Result<LiveResult> | null>(null);
  const [first, setFirst] = useState<number | null>(null); // the first stored login (UTC ms)
  const [ask, setAsk] = useState<unknown[] | null>(null); // waiting for "Send anyway"

  useEffect(() => setTime(nowLocal(TZ)), []);
  useEffect(() => {
    void refresh;
    void call<{ items: { ts_utc: number }[] }>("/api/records?limit=1").then((r) => {
      if (r.ok) setFirst(r.value.items[0]?.ts_utc ?? null);
    });
  }, [refresh]);

  /* A time more than a day ahead, or before the first stored login, is asked about first. */
  function trySend(items: unknown[]) {
    const t = localTimeToUtc(time, TZ);
    const outside = t > Date.now() + DAY || (first !== null && t < first);
    if (outside) {
      setOut(null);
      setAsk(items);
    } else void send(items);
  }

  const failures = () =>
    [0, 1, 2, 3, 4].map((i) => ({ user, city, time: plusMinutes(time, i), success: false }));

  async function send(items: unknown[]) {
    setBusy(true);
    setOut(null);
    setOut(await postEvents(items));
    setBusy(false);
  }

  return (
    <div className="add">
      <h1>Add a login</h1>
      <p className="note">
        Sends one made-up login through the real <code>POST /api/events</code>, exactly as a live
        source would. Time is company time ({TZ}).
      </p>
      <form
        className="add-form"
        onSubmit={(e) => {
          e.preventDefault();
          trySend([{ user, city, time, success: ok }]);
        }}
      >
        <label>
          User
          <input
            value={user}
            onChange={(e) => setUser(e.target.value)}
            required
            autoComplete="off"
          />
        </label>
        <label>
          City
          <input
            value={city}
            onChange={(e) => setCity(e.target.value)}
            required
            list="cities"
            autoComplete="off"
          />
          <datalist id="cities">
            {[
              "Chennai",
              "Bengaluru",
              "Mumbai",
              "New Delhi",
              "Madurai",
              "Amsterdam",
              "Bucharest",
              "Hanoi",
            ].map((c) => (
              <option key={c} value={c} />
            ))}
          </datalist>
        </label>
        <label>
          Time (YYYY-MM-DD HH:MM)
          <input
            value={time}
            onChange={(e) => setTime(e.target.value)}
            required
            pattern="\d{4}-\d{2}-\d{2} \d{2}:\d{2}"
          />
        </label>
        <div className="send-one">
          <fieldset>
            <legend>Result, for “Send login” only</legend>
            <label className="inline">
              <input type="radio" name="ok" checked={ok} onChange={() => setOk(true)} /> Succeeded
            </label>
            <label className="inline">
              <input type="radio" name="ok" checked={!ok} onChange={() => setOk(false)} /> Failed
            </label>
          </fieldset>
          <button type="submit" disabled={busy}>
            Send login
          </button>
        </div>
        <div className="send-many">
          <p className="note" id="burst-help" data-testid="burst-help">
            “Send 5 failed logins” sends five failed logins, one minute apart, starting at the time
            above. “Send 5 failed logins, then a success” also sends a successful login one minute
            after the fifth failure.
          </p>
          <div className="buttons">
            <button
              type="button"
              disabled={busy}
              aria-describedby="burst-help"
              onClick={() => trySend(failures())}
            >
              Send 5 failed logins
            </button>
            <button
              type="button"
              disabled={busy}
              aria-describedby="burst-help"
              onClick={() =>
                trySend([...failures(), { user, city, time: plusMinutes(time, 5), success: true }])
              }
            >
              Send 5 failed logins, then a success
            </button>
          </div>
        </div>
      </form>
      {ask && (
        <div className="problem" role="alert" data-testid="outside-question">
          <p>This date is outside your data. Send anyway?</p>
          <button
            type="button"
            onClick={() => {
              const items = ask;
              setAsk(null);
              void send(items);
            }}
          >
            Send anyway
          </button>{" "}
          <button type="button" onClick={() => setAsk(null)}>
            Cancel
          </button>
        </div>
      )}
      <Story />
      <div aria-live="polite" data-testid="add-result">
        {busy && <p role="status">Sending…</p>}
        {out && !out.ok && <Problem message={out.message} busy={out.busy} />}
        {out?.ok && (
          <div className="sent">
            <p className="good">
              Stored {plural(out.value.events.filter((e) => !e.duplicate).length, "record")}
              {out.value.events.some((e) => e.duplicate)
                ? `, ${out.value.events.filter((e) => e.duplicate).length} already stored`
                : ""}
              .
            </p>
            {out.value.alerts.length === 0 ? (
              <p>No alert was raised or extended.</p>
            ) : (
              <p>
                Alerts raised or extended:{" "}
                {[...new Set(out.value.alerts)].map((id) => (
                  <a key={id} href={alertHref(id)} className="chip" data-testid="added-alert">
                    #{id}
                  </a>
                ))}
              </p>
            )}
          </div>
        )}
      </div>
      <Newest refresh={refresh} user={user.trim().toLowerCase()} />
    </div>
  );
}

const STORY_DAYS = Array.from(
  { length: 15 },
  (_, i) => `2026-12-${String(7 + i).padStart(2, "0")}`,
);

type StoryDone = { user: string; stored: number; alerts: number; beyond: Beyond };

/* "Play the story": the brief's story, an account used from another country by someone who
   trips none of the three rules. Sent through the real POST /api/events for a new made-up user
   each time; the result is read back from the API, never assumed. */
function Story() {
  const [step, setStep] = useState<string | null>(null);
  const [done, setDone] = useState<StoryDone | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  async function freeUser(): Promise<string | null> {
    for (let n = 1; n < 1000; n++) {
      const r = await call<{ total: number }>(`/api/records?limit=1&user=story-${n}`);
      if (!r.ok) {
        setProblem(r.message);
        return null;
      }
      if (r.value.total === 0) return `story-${n}`;
    }
    setProblem("No free story user name (story-1 to story-999 are used).");
    return null;
  }

  async function play() {
    setDone(null);
    setProblem(null);
    setStep("Finding a new user name…");
    const user = await freeUser();
    if (user === null) return setStep(null);
    const home = [
      ...STORY_DAYS.map((d) => ({ user, city: "Chennai", time: `${d} 10:00`, success: true })),
      { user, city: "Chennai", time: "2026-12-22 15:00", success: true },
    ];
    setStep(`Sending ${home.length} Chennai logins for ${user}…`);
    const a = await postEvents(home);
    if (!a.ok) {
      setStep(null);
      return setProblem(a.message);
    }
    setStep("Waiting 2 seconds…");
    await new Promise((r) => setTimeout(r, 2000));
    setStep(`Sending the Bucharest login for ${user}…`);
    const b = await postEvents([
      { user, city: "Bucharest", time: "2026-12-22 18:00", success: true },
    ]);
    if (!b.ok) {
      setStep(null);
      return setProblem(b.message);
    }
    const [al, no] = await Promise.all([
      call<AlertList>(`/api/alerts?limit=1&user=${encodeURIComponent(user)}`),
      call<Beyond>(`/api/notices?user=${encodeURIComponent(user)}`),
    ]);
    setStep(null);
    if (!al.ok) return setProblem(al.message);
    if (!no.ok) return setProblem(no.message);
    const stored = [...a.value.events, ...b.value.events].filter((e) => !e.duplicate).length;
    setDone({ user, stored, alerts: al.value.total, beyond: no.value });
  }

  const quiet = done !== null && done.alerts === 0;
  const noticed = done?.beyond.items.length ?? 0;
  return (
    <section className="story" aria-labelledby="story-heading" data-testid="story">
      <h2 id="story-heading">The story: an account used from another country</h2>
      <p className="note" id="story-help" data-testid="story-help">
        “Play the story” sends, for a new made-up user (story-1, story-2, …), one successful Chennai
        login at 10:00 each day from 7 to 21 Dec 2026 and one on 22 Dec at 15:00; after 2 seconds, a
        successful login from Bucharest on 22 Dec at 18:00. Three hours later and in daytime: none
        of the three required rules applies. Everything goes through the real{" "}
        <code>POST /api/events</code>.
      </p>
      <button
        type="button"
        aria-describedby="story-help"
        disabled={step !== null}
        onClick={() => void play()}
      >
        Play the story
      </button>
      <div aria-live="polite" data-testid="story-result">
        {step && <p role="status">{step}</p>}
        {problem && <Problem message={problem} />}
        {done && (
          <div className="sent">
            <p>
              {done.user}: stored {plural(done.stored, "record")}.{" "}
              {quiet && noticed > 0 ? (
                <strong data-testid="story-verdict">
                  The three required rules raised nothing. The extra check noticed a new country.
                </strong>
              ) : (
                <strong data-testid="story-verdict">
                  The three required rules raised {plural(done.alerts, "alert")}. The extra check
                  noticed {plural(noticed, "new country", "new countries")}.
                </strong>
              )}
            </p>
            <ul className="notices">
              {done.beyond.items.map((n) => (
                <li key={n.event_id} data-testid="story-notice">
                  <p className="notice-text">{n.text}</p>
                  <p className="muted">
                    {n.local} company time · <code>{n.record.raw_text}</code>
                  </p>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}

/* The newest alerts for the user in the form, refetched when the server says something was stored: a new alert appears
   here without a reload, marked "New" for a short while. */
function Newest({ refresh, user }: { refresh: number; user: string }) {
  const [got, setGot] = useState<Result<AlertList> | null>(null);
  useEffect(() => {
    void refresh;
    if (!user) return;
    let live = true;
    const q = new URLSearchParams({ user, sort: "newest", limit: "8" });
    void call<AlertList>(`/api/alerts?${q}`).then((r) => {
      if (!live) return;
      if (r.ok) noteNewest(r.value.newest_id);
      setGot(r);
    });
    return () => {
      live = false;
    };
  }, [refresh, user]);
  return (
    <section className="newest" aria-labelledby="newest-heading" data-testid="newest-panel">
      <h2 id="newest-heading">
        Alerts for {user || "this user"}, newest first (updates by itself)
      </h2>
      {got === null && <p role="status">Loading…</p>}
      {got && !got.ok && <Problem message={got.message} busy={got.busy} />}
      {got?.ok && got.value.items.length === 0 && <p>No alerts for this user yet.</p>}
      {got?.ok && got.value.items.length > 0 && (
        <ul data-testid="newest">
          {got.value.items.map((a) => (
            <li key={a.id} data-testid="newest-row" data-id={a.id}>
              <LevelTag level={a.level} /> <a href={alertHref(a.id)}>{a.user_name}</a>{" "}
              <NewMark id={a.id} />{" "}
              <span className="muted">
                {RULE_WORDS[a.rule]} · {a.last_local}
              </span>
              <span className="reason">{a.fact}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
