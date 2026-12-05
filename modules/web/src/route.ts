import { useEffect, useState } from "react";

/** Hash routes: no server config needed, works offline. */
export type Route =
  | { name: "overview" }
  | { name: "cow"; cowId: string }
  | { name: "alert"; alertId: number }
  | { name: "status" }
  | { name: "live"; camId?: string }
  | { name: "herd" }
  | { name: "approvals" }
  | { name: "models" };

const COW_ID = /^[A-Za-z0-9_-]{1,32}$/;
const CAM_ID = /^[A-Za-z0-9_-]{1,64}$/;

export function parseHash(hash: string): Route {
  if (/^#\/status\/?$/.test(hash)) return { name: "status" };
  if (/^#\/herd\/?$/.test(hash)) return { name: "herd" };
  if (/^#\/approvals\/?$/.test(hash)) return { name: "approvals" };
  if (/^#\/models\/?$/.test(hash)) return { name: "models" };

  const live = /^#\/live(?:\/([^/]+))?\/?$/.exec(hash);
  if (live) {
    const camId = live[1] === undefined ? undefined : safeDecode(live[1]);
    return camId !== undefined && CAM_ID.test(camId) ? { name: "live", camId } : { name: "live" };
  }

  const alert = /^#\/alerts\/([1-9][0-9]{0,15})\/?$/.exec(hash);
  if (alert) return { name: "alert", alertId: Number(alert[1]) };

  const cow = /^#\/cows\/([^/]+)\/?$/.exec(hash);
  if (cow) {
    let cowId: string;
    try {
      cowId = decodeURIComponent(cow[1]);
    } catch {
      return { name: "overview" };
    }
    if (COW_ID.test(cowId)) return { name: "cow", cowId };
  }
  return { name: "overview" };
}

function safeDecode(part: string): string | undefined {
  try {
    return decodeURIComponent(part);
  } catch {
    return undefined;
  }
}

export const overviewHref = "#/";
export const statusHref = "#/status";
export const herdHref = "#/herd";
export const approvalsHref = "#/approvals";
export const modelsHref = "#/models";
export const liveHref = (camId?: string) =>
  camId ? `#/live/${encodeURIComponent(camId)}` : "#/live";
export const cowHref = (cowId: string) => `#/cows/${encodeURIComponent(cowId)}`;
export const alertHref = (alertId: number) => `#/alerts/${alertId}`;

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseHash(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}
