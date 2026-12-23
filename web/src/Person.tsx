import { useEffect, useState } from "react";
import { call, type Result, type S } from "./api";
import { Loading, Problem } from "./common";

type PersonOut = S["PersonOut"];
type MapCell = S["MapCell"];

const MARK: Record<MapCell["state"], string> = { caught: "C", noticed: "N", quiet: "·" };
const SITUATION_WORDS = {
  none: "No other login near it",
  recent: "A login from their usual city 30 minutes before",
} as const;

/* Person page: the blind-spot map. Each cell is a hypothetical successful login run through the
   real engine: C caught by a required rule, N seen only by the new-country notice, · quiet. */
export function Person({ userKey }: { userKey: string }) {
  const [got, setGot] = useState<Result<PersonOut> | null>(null);
  const [tries, setTries] = useState(0);
  useEffect(() => {
    void tries;
    let live = true;
    void call<PersonOut>(`/api/people/${encodeURIComponent(userKey)}`).then((r) => {
      if (live) setGot(r);
    });
    return () => {
      live = false;
    };
  }, [userKey, tries]);
  return (
    <div className="person">
      <p>
        <a href="#/cases">Back to cases</a>
      </p>
      {got === null && <Loading what="the blind-spot map" />}
      {got && !got.ok && (
        <Problem message={got.message} busy={got.busy} retry={() => setTries((n) => n + 1)} />
      )}
      {got?.ok && <MapView p={got.value} />}
    </div>
  );
}

function MapView({ p }: { p: PersonOut }) {
  const at = new Map(p.cells.map((c) => [`${c.place_id}:${c.hour}:${c.situation}`, c]));
  const hours = Array.from({ length: 24 }, (_, h) => h);
  return (
    <>
      <h1>Blind-spot map: {p.user_name}</h1>
      <p className="hiding">
        Made-up data only. This map would also help an attacker, so a real company would show it to
        its security reviewer only.
      </p>
      <p>
        If someone had {p.user_name}'s password and logged in successfully on {p.day_local} at the
        hour shown (:30, company time), from the place shown: <strong>C</strong> a required rule
        catches it, <strong>N</strong> only the new-country notice sees it, <strong>·</strong>{" "}
        quiet. Made by running the real rules on {p.records} records ({p.took_ms} ms).
      </p>
      <p data-testid="quiet-count">
        Quiet cells: {p.quiet.none} with no other login near it; {p.quiet.recent} after a login from
        their usual city.
      </p>
      <p className="muted">{p.advice}</p>
      {(["none", "recent"] as const).map((sit) => (
        <section key={sit} aria-labelledby={`map-${sit}`}>
          <h2 id={`map-${sit}`}>{SITUATION_WORDS[sit]}</h2>
          <section
            className="map-scroll"
            // biome-ignore lint/a11y/noNoninteractiveTabindex: keyboard users can scroll the wide map
            tabIndex={0}
            aria-label={`Map: ${SITUATION_WORDS[sit]}`}
          >
            <table className="bmap" data-testid={`map-${sit}`}>
              <thead>
                <tr>
                  <th scope="col">Place</th>
                  {hours.map((h) => (
                    <th scope="col" key={h}>
                      {String(h).padStart(2, "0")}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {p.rows.map((r) => (
                  <tr key={r.place_id}>
                    <th scope="row">
                      {r.city} <span className="muted">({r.kind})</span>
                    </th>
                    {hours.map((h) => {
                      const c = at.get(`${r.place_id}:${h}:${sit}`);
                      if (!c) return <td key={h} />;
                      const words = `${r.city} ${String(h).padStart(2, "0")}:30: ${c.state}${
                        c.rules.length ? ` (${c.rules.join(", ")})` : ""
                      }`;
                      return (
                        <td
                          key={h}
                          className={`cell-${c.state}`}
                          data-testid="map-cell"
                          data-state={c.state}
                          data-place={r.place_id}
                          data-hour={h}
                          title={words}
                        >
                          <span aria-hidden="true">{MARK[c.state]}</span>
                          <span className="sr-only">{words}</span>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </section>
      ))}
    </>
  );
}
