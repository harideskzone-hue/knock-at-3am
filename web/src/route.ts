import { useEffect, useState } from "react";

export type Route =
  | { name: "overview" }
  | { name: "alerts"; params: URLSearchParams }
  | { name: "alert"; id: number }
  | { name: "import" }
  | { name: "add" };

export function parseRoute(hash: string): Route {
  const [path, query = ""] = hash.replace(/^#/, "").split("?");
  const parts = (path || "/").split("/").filter(Boolean);
  if (parts[0] === "alerts" && parts[1] && /^\d+$/.test(parts[1])) {
    return { name: "alert", id: Number(parts[1]) };
  }
  if (parts[0] === "alerts") return { name: "alerts", params: new URLSearchParams(query) };
  if (parts[0] === "import") return { name: "import" };
  if (parts[0] === "add") return { name: "add" };
  return { name: "overview" };
}

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash));
  useEffect(() => {
    const on = () => setRoute(parseRoute(window.location.hash));
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

export const alertHref = (id: number) => `#/alerts/${id}`;
