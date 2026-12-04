import { useEffect, useState } from "react";

/** Hash routes: `#/` (overview) and `#/cows/<cow_id>`. No server config needed, works offline. */
export type Route = { name: "overview" } | { name: "cow"; cowId: string };

const COW_ID = /^[A-Za-z0-9_-]{1,32}$/;

export function parseHash(hash: string): Route {
  const match = /^#\/cows\/([^/]+)\/?$/.exec(hash);
  if (match) {
    let cowId: string;
    try {
      cowId = decodeURIComponent(match[1]);
    } catch {
      return { name: "overview" };
    }
    if (COW_ID.test(cowId)) return { name: "cow", cowId };
  }
  return { name: "overview" };
}

export const overviewHref = "#/";
export const cowHref = (cowId: string) => `#/cows/${encodeURIComponent(cowId)}`;

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseHash(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}
