import { useEffect, useState } from "react";

export type Route =
  | { name: "overview" }
  | { name: "alerts"; params: URLSearchParams }
  | { name: "alert"; id: number }
  | { name: "import" }
  | { name: "add" }
  | { name: "challenge" }
  | { name: "cases" }
  | { name: "case"; id: number }
  | { name: "person"; key: string };

export function parseRoute(hash: string): Route {
  const [path, query = ""] = hash.replace(/^#/, "").split("?");
  const parts = (path || "/").split("/").filter(Boolean);
  if (parts[0] === "alerts" && parts[1] && /^\d+$/.test(parts[1])) {
    return { name: "alert", id: Number(parts[1]) };
  }
  if (parts[0] === "alerts") return { name: "alerts", params: new URLSearchParams(query) };
  if (parts[0] === "import") return { name: "import" };
  if (parts[0] === "add") return { name: "add" };
  if (parts[0] === "challenge") return { name: "challenge" };
  if (parts[0] === "cases" && parts[1] && /^\d+$/.test(parts[1])) {
    return { name: "case", id: Number(parts[1]) };
  }
  if (parts[0] === "cases") return { name: "cases" };
  if (parts[0] === "people" && parts[1]) {
    return { name: "person", key: decodeURIComponent(parts[1]) };
  }
  return { name: "overview" };
}

let moves = 0; // in-app hash changes since the page loaded

/** True when the browser's Back would return to another screen of this page. */
export const canGoBack = () => moves > 0;

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash));
  useEffect(() => {
    const on = () => {
      moves += 1;
      setRoute(parseRoute(window.location.hash));
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

export const alertHref = (id: number) => `#/alerts/${id}`;
export const caseHref = (id: number) => `#/cases/${id}`;
export const personHref = (key: string) => `#/people/${encodeURIComponent(key)}`;
