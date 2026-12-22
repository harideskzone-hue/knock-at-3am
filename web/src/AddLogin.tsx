import { useEffect, useState } from "react";
import { type AlertList, call, type LiveResult, postEvents, type Result } from "./api";
import { LevelTag, NewMark, Problem, RULE_WORDS } from "./common";
import { noteNewest } from "./live";
import { alertHref } from "./route";
import { nowLocal, plural } from "./time";

const TZ = "Asia/Kolkata";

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

  useEffect(() => setTime(nowLocal(TZ)), []);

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
          void send([{ user, city, time, success: ok }]);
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
              onClick={() => void send(failures())}
            >
              Send 5 failed logins
            </button>
            <button
              type="button"
              disabled={busy}
              aria-describedby="burst-help"
              onClick={() =>
                void send([
                  ...failures(),
                  { user, city, time: plusMinutes(time, 5), success: true },
                ])
              }
            >
              Send 5 failed logins, then a success
            </button>
          </div>
        </div>
      </form>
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
