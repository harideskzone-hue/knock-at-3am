import { useEffect, useRef, useState } from "react";

export type Connection = "connecting" | "live" | "lost";
const MIN_GAP_MS = 250; // refetch at most 4 times a second

/**
 * The stream is only a hint; the database is the truth. Every `hello` (first connect and every
 * reconnect) and every `changed` bumps `refresh`, and pages refetch when it changes.
 */
export function useLive(): { refresh: number; connection: Connection } {
  const [refresh, setRefresh] = useState(0);
  const [connection, setConnection] = useState<Connection>("connecting");
  const last = useRef(0);
  const timer = useRef<number | null>(null);

  useEffect(() => {
    const bump = () => {
      const wait = last.current + MIN_GAP_MS - Date.now();
      if (timer.current !== null) return; // one refetch is already waiting
      const fire = () => {
        timer.current = null;
        last.current = Date.now();
        setRefresh((v) => v + 1);
      };
      if (wait <= 0) fire();
      else timer.current = window.setTimeout(fire, wait);
    };
    const source = new EventSource("/api/stream");
    source.addEventListener("hello", () => {
      setConnection("live");
      bump();
    });
    source.addEventListener("changed", bump);
    source.onerror = () => setConnection("lost"); // the browser reconnects by itself
    return () => {
      source.close();
      if (timer.current !== null) window.clearTimeout(timer.current);
    };
  }, []);
  return { refresh, connection };
}

const seenAt = new Map<number, number>();
let baseline: number | null = null;
const NEW_FOR_MS = 20_000;

/** Alerts created after the page loaded are "New" for 20 seconds. */
export function noteNewest(newestId: number): void {
  if (baseline === null) baseline = newestId;
}
export function isNew(id: number): boolean {
  if (baseline === null || id <= baseline) return false;
  const first = seenAt.get(id) ?? Date.now();
  seenAt.set(id, first);
  return Date.now() - first < NEW_FOR_MS;
}
