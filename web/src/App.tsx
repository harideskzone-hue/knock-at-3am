import { useEffect } from "react";
import { AddLogin } from "./AddLogin";
import { AlertCentre } from "./AlertCentre";
import { AlertDetail } from "./AlertDetail";
import { type AlertList, call } from "./api";
import { CaseDetail, Cases } from "./Cases";
import { Challenge } from "./Challenge";
import { Eye } from "./fx";
import { HealthStatus } from "./HealthStatus";
import { ImportPanel } from "./ImportPanel";
import { noteNewest, useLive } from "./live";
import { Overview } from "./Overview";
import { Person } from "./Person";
import { useRoute } from "./route";

const NAV = [
  ["overview", "#/", "Overview"],
  ["alerts", "#/alerts", "Alert centre"],
  ["cases", "#/cases", "Cases"],
  ["import", "#/import", "Import"],
  ["add", "#/add", "Add a login"],
  ["challenge", "#/challenge", "Judge challenge"],
] as const;

export function App() {
  const route = useRoute();
  const { refresh, connection } = useLive();
  const current =
    route.name === "alert"
      ? "alerts"
      : route.name === "case" || route.name === "person"
        ? "cases"
        : route.name;
  // What exists when the page opens is not "New"; alerts created after it are.
  useEffect(() => {
    void call<AlertList>("/api/alerts?limit=1").then((r) => {
      if (r.ok) noteNewest(r.value.newest_id);
    });
  }, []);
  return (
    <>
      <a href="#content" className="skip">
        Skip to content
      </a>
      <header className="top">
        <p className="brand">
          <Eye /> <span className="name">Vizhi</span> <span lang="ta">விழி</span>
        </p>
        <nav aria-label="Screens">
          <ul>
            {NAV.map(([name, href, label]) => (
              <li key={name}>
                <a href={href} aria-current={current === name ? "page" : undefined}>
                  {label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <p className="madeup" data-testid="made-up">
          Made-up data
        </p>
        <p
          className={`conn conn-${connection}`}
          data-testid="connection"
          data-state={connection}
          aria-live="polite"
        >
          {connection === "live" && "Live"}
          {connection === "connecting" && "Connecting…"}
          {connection === "lost" && "Connection lost, reconnecting…"}
        </p>
      </header>
      <main id="content" tabIndex={-1}>
        {route.name === "overview" && <Overview refresh={refresh} />}
        {route.name === "alerts" && <AlertCentre params={route.params} refresh={refresh} />}
        {route.name === "alert" && <AlertDetail id={route.id} refresh={refresh} />}
        {route.name === "import" && (
          <div className="import-screen">
            <h1 id="import-heading">Import logins</h1>
            <ImportPanel />
          </div>
        )}
        {route.name === "add" && <AddLogin refresh={refresh} />}
        {route.name === "challenge" && <Challenge />}
        {route.name === "cases" && <Cases refresh={refresh} />}
        {route.name === "case" && <CaseDetail id={route.id} refresh={refresh} />}
        {route.name === "person" && <Person userKey={route.key} />}
      </main>
      <footer>
        <HealthStatus />
        <p className="muted">
          Made-up data. VIZHI runs on this computer only (127.0.0.1); nothing is sent anywhere.
        </p>
      </footer>
    </>
  );
}
