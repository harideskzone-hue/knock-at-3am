import type { components } from "./api/schema";

export type AlertList = components["schemas"]["AlertList"];

export type AlertsState =
  { kind: "loading" } | { kind: "ok"; list: AlertList } | { kind: "error"; message: string };

/** The server's current view, newest first. No ranking and no severity: none exists yet. */
export async function fetchAlerts(): Promise<AlertsState> {
  let res: Response;
  try {
    res = await fetch("/api/alerts?limit=200", { cache: "no-store" });
  } catch {
    return { kind: "error", message: "The browser could not reach the VIZHI server." };
  }
  if (!res.ok) return { kind: "error", message: `The server answered with status ${res.status}.` };
  try {
    return { kind: "ok", list: (await res.json()) as AlertList };
  } catch {
    return { kind: "error", message: "The server's answer could not be read." };
  }
}
