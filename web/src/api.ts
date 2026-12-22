import type { components } from "./api/schema";

// Shapes come from the server's schema (generated), never handwritten.
export type S = components["schemas"];
export type AlertList = S["AlertList"];
export type AlertItem = S["AlertItem"];
export type AlertDetail = S["AlertDetail"];
export type Overview = S["Overview"];
export type Dot = S["Dot"];
export type AlertMark = S["AlertMark"];
export type LiveResult = S["LiveResult"];
export type Level = AlertItem["level"];
export type RuleName = AlertItem["rule"];

export type Result<T> =
  { ok: true; value: T } | { ok: false; status: number; busy: boolean; message: string };

/** One fetch. Never throws: every failure becomes plain text for the page. */
export async function call<T>(url: string, init?: RequestInit): Promise<Result<T>> {
  let res: Response;
  try {
    res = await fetch(url, { cache: "no-store", ...init });
  } catch {
    return {
      ok: false,
      status: 0,
      busy: false,
      message: "The browser could not reach the VIZHI server.",
    };
  }
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  if (res.ok && body !== null) return { ok: true, value: body as T };
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (res.status === 503) {
    return {
      ok: false,
      status: 503,
      busy: true,
      message: "The database is busy. Nothing was stored: send again in a moment.",
    };
  }
  // FastAPI's field errors are a list: say which setting and why, in its own words
  const fields = Array.isArray(detail)
    ? (detail as { loc?: unknown[]; msg?: unknown }[])
        .map((d) => `${String(d.loc?.[d.loc.length - 1] ?? "value")}: ${String(d.msg ?? "")}`)
        .join("; ")
    : "";
  const message =
    typeof detail === "string"
      ? detail
      : fields !== ""
        ? `The server refused the request: ${fields}.`
        : `The server refused the request (status ${res.status}).`;
  return { ok: false, status: res.status, busy: false, message };
}

export function postEvents(items: unknown[]): Promise<Result<LiveResult>> {
  // The custom header is what makes a write from another web site impossible.
  return call<LiveResult>("/api/events", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-VIZHI-Request": "1" },
    body: JSON.stringify(items),
  });
}
export type Beyond = S["Beyond"];
export type NoticeOut = S["NoticeOut"];
