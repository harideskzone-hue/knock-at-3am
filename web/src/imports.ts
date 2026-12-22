import type { components } from "./api/schema";

// Shapes come from the server's schema (generated), never handwritten.
type Schemas = components["schemas"];
export type ImportResult = Schemas["ImportResult"];
export type ImportSummary = Schemas["ImportSummary"];
export type RejectedPage = Schemas["RejectedPage"];
export type EventPage = Schemas["EventPage"];

export type Outcome<T> = { ok: true; value: T } | { ok: false; status: number; message: string };

async function readJson(res: Response): Promise<unknown> {
  try {
    return await res.json();
  } catch {
    return null;
  }
}

function failure(status: number, body: unknown): { ok: false; status: number; message: string } {
  const detail = (body as { detail?: unknown } | null)?.detail;
  const message =
    typeof detail === "string" ? detail : `The server refused the request (status ${status}).`;
  return { ok: false, status, message };
}

async function call<T>(url: string, init?: RequestInit): Promise<Outcome<T>> {
  let res: Response;
  try {
    res = await fetch(url, { cache: "no-store", ...init });
  } catch {
    return { ok: false, status: 0, message: "The browser could not reach the VIZHI server." };
  }
  const body = await readJson(res);
  if (!res.ok || body === null) return failure(res.status, body);
  return { ok: true, value: body as T };
}

export function sendImport(
  file: File,
  opts: { keepAll: boolean; preview: boolean },
): Promise<Outcome<ImportResult>> {
  const params = new URLSearchParams({
    file_name: file.name,
    keep_all: String(opts.keepAll),
    dry_run: String(opts.preview),
  });
  // The custom header is what makes a write from another web site impossible.
  return call<ImportResult>(`/api/imports?${params}`, {
    method: "POST",
    headers: { "Content-Type": "text/csv", "X-VIZHI-Request": "1" },
    body: file,
  });
}

export const loadRejected = (id: number) =>
  call<RejectedPage>(`/api/imports/${id}/rejected?limit=200`);
export const loadEvents = (id: number) => call<EventPage>(`/api/imports/${id}/events?limit=20`);
export const loadImports = () => call<Schemas["ImportList"]>("/api/imports?limit=20");
