import type { components } from "./api/schema";

// The shape comes from the server's schema (generated), never handwritten.
export type Health = components["schemas"]["HealthResponse"];

export type HealthState =
  | { kind: "loading" }
  | { kind: "ok"; health: Health }
  | { kind: "unhealthy"; health: Health }
  | { kind: "down"; message: string };

function isHealth(value: unknown): value is Health {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  const db = v.database as Record<string, unknown> | null | undefined;
  return (
    typeof v.version === "string" &&
    (typeof v.schema_version === "number" || v.schema_version === null) &&
    typeof db === "object" &&
    db !== null &&
    (db.status === "ok" || db.status === "error")
  );
}

/** Ask the real server. No fallback values: a failure is shown as a failure. */
export async function fetchHealth(): Promise<HealthState> {
  let res: Response;
  try {
    res = await fetch("/api/health", { cache: "no-store" });
  } catch {
    return { kind: "down", message: "The browser could not reach the VIZHI server." };
  }
  let body: unknown;
  try {
    body = await res.json();
  } catch {
    return {
      kind: "down",
      message: `The server answered with status ${res.status} and no readable body.`,
    };
  }
  if (!isHealth(body)) {
    return {
      kind: "down",
      message: `The server answered with status ${res.status} in an unexpected format.`,
    };
  }
  return res.ok && body.database.status === "ok"
    ? { kind: "ok", health: body }
    : { kind: "unhealthy", health: body };
}
