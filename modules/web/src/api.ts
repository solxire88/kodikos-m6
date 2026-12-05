/**
 * Typed client for contracts/http/openapi.yaml (types from @barn/contracts).
 *
 * The session token is sent as a Bearer header. The real API also sets an HttpOnly cookie,
 * but the Prism mock only understands the header, and the same code must run against both.
 */
import type { Schemas } from "@barn/contracts";
import {
  DEMO,
  demoAlert,
  demoAttention,
  demoCameras,
  demoCow,
  demoDocuments,
  demoModelHealth,
  demoModels,
  demoNotes,
  demoOverview,
  demoProposals,
  demoStatus,
  demoTimeline,
  demoHerdSeries,
  demoZones,
  withDemoAlerts,
} from "./demo";

export const API_BASE = "/api/v1";
const TOKEN_KEY = "barn.session";
export const MAX_DOCUMENT_BYTES = 25 * 1024 * 1024;
/** Time to first response byte. Uploads get longer; streams (own signal) get none. */
const TIMEOUT_MS = 20_000;
const UPLOAD_TIMEOUT_MS = 120_000;

export type Problem = Schemas["Problem"];

/** A failed request. `key` is an i18n message key, never English text. */
export class ApiError extends Error {
  readonly status: number;
  readonly key: string;
  readonly params: Record<string, unknown>;

  constructor(status: number, key: string, params: Record<string, unknown> = {}) {
    super(key);
    this.status = status;
    this.key = key;
    this.params = params;
  }
}

function readToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

let token: string | null = readToken();

let onUnauthorized: (() => void) | null = null;

/** Called when a signed-in request is answered 401 (session ended), so the UI can sign out. */
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  onUnauthorized = handler;
}

export function setToken(next: string | null): void {
  token = next;
  try {
    if (next) sessionStorage.setItem(TOKEN_KEY, next);
    else sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    // Storage can be disabled; the in-memory token still works for this tab.
  }
}

type RequestOptions = {
  method?: string;
  json?: unknown;
  form?: FormData;
  accept?: string;
  headers?: Record<string, string>;
  signal?: AbortSignal;
};

export async function send(path: string, opts: RequestOptions = {}): Promise<Response> {
  const headers: Record<string, string> = {
    Accept: opts.accept ?? "application/json",
    ...opts.headers,
  };
  if (token) headers.Authorization = `Bearer ${token}`;
  let body: BodyInit | undefined;
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  } else if (opts.form) {
    body = opts.form; // the browser sets the multipart boundary
  }

  // Requests with their own signal (the alert stream) decide for themselves when to stop.
  const timeout = new AbortController();
  const timer = opts.signal
    ? undefined
    : setTimeout(() => timeout.abort(), opts.form ? UPLOAD_TIMEOUT_MS : TIMEOUT_MS);
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method: opts.method ?? "GET",
      headers,
      body,
      credentials: "same-origin",
      signal: opts.signal ?? timeout.signal,
    });
  } catch (err) {
    if (opts.signal?.aborted) throw err;
    throw new ApiError(0, timeout.signal.aborted ? "error.timeout" : "error.network");
  } finally {
    clearTimeout(timer);
  }
  if (!res.ok) {
    if (res.status === 401 && path !== "/auth/login") onUnauthorized?.();
    throw await problemFrom(res);
  }
  return res;
}

async function problemFrom(res: Response): Promise<ApiError> {
  try {
    const p = (await res.json()) as Partial<Problem>;
    if (typeof p.key === "string") return new ApiError(res.status, p.key, p.params ?? {});
  } catch {
    // not a Problem body
  }
  return new ApiError(res.status, `error.http.${res.status}`);
}

async function json<T>(path: string, opts?: RequestOptions): Promise<T> {
  return (await (await send(path, opts)).json()) as T;
}

const cowPath = (cowId: string) => `/cows/${encodeURIComponent(cowId)}`;

/**
 * Reads show the demo fill (demo.ts) when the API has nothing to give or cannot be reached.
 * Only with VITE_DEMO_DATA=true; a 401 always passes through so sign-in still works.
 */
async function orDemo<T>(
  real: () => Promise<T>,
  demo: () => T,
  empty: (value: T) => boolean = (value) => Array.isArray(value) && value.length === 0,
): Promise<T> {
  if (!DEMO) return real();
  try {
    const value = await real();
    return empty(value) ? demo() : value;
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) throw err;
    return demo();
  }
}

export const api = {
  me: () => json<Schemas["User"]>("/auth/me"),
  updateMe: (prefs: Schemas["UserPreferences"]) =>
    json<Schemas["User"]>("/auth/me", { method: "PATCH", json: prefs }),

  herdOverview: async () => {
    const overview = await orDemo(
      () => json<Schemas["HerdOverview"]>("/herd/overview"),
      demoOverview,
      (o) => o.cows_total === 0,
    );
    return DEMO ? withDemoAlerts(overview) : overview;
  },
  attention: async (limit = 20) =>
    orDemo(
      async () =>
        (await json<{ items: Schemas["AttentionItem"][] }>(`/herd/attention?limit=${limit}`)).items,
      () => demoAttention().slice(0, limit),
    ),

  cow: (cowId: string) =>
    orDemo(
      () => json<Schemas["Cow"]>(cowPath(cowId)),
      () => demoCow(cowId),
      () => false,
    ),
  timeline: (cowId: string) =>
    orDemo(
      () => json<Schemas["TimelineEntry"][]>(`${cowPath(cowId)}/timeline`),
      () => demoTimeline(cowId),
    ),
  tags: (cowId: string) => json<Schemas["CowTag"][]>(`${cowPath(cowId)}/tags`),
  notes: (cowId: string) =>
    orDemo(
      () => json<Schemas["Note"][]>(`${cowPath(cowId)}/notes`),
      () => demoNotes(cowId),
    ),
  cows: async (query: { q?: string; status?: string } = {}) => {
    const params = new URLSearchParams({ limit: "200" });
    if (query.q) params.set("q", query.q);
    if (query.status) params.set("status", query.status);
    return (await json<{ items: Schemas["CowListItem"][] }>(`/cows?${params}`)).items;
  },
  createCow: (cow: Schemas["CowCreate"]) =>
    json<Schemas["Cow"]>("/cows", { method: "POST", json: cow }),
  herdSeries: (metric: Schemas["Metric"], days = 7) => {
    const to = new Date();
    const from = new Date(to.getTime() - days * 86_400_000);
    const qs = new URLSearchParams({
      metric,
      from: from.toISOString(),
      to: to.toISOString(),
      bucket: "1d",
    });
    return orDemo(
      () => json<Schemas["Series"]>(`/herd/series?${qs}`),
      () => demoHerdSeries(metric),
      (series) => series.points.length < 2,
    );
  },
  createNote: (cowId: string, note: Schemas["NoteCreate"]) =>
    json<Schemas["Note"]>(`${cowPath(cowId)}/notes`, { method: "POST", json: note }),
  documents: (cowId: string) =>
    orDemo(
      () => json<Schemas["Document"][]>(`${cowPath(cowId)}/documents`),
      () => demoDocuments(cowId),
    ),
  uploadDocument(
    cowId: string,
    file: File,
    category: Schemas["DocumentCategory"],
  ): Promise<Schemas["Document"]> {
    const form = new FormData();
    form.append("file", file);
    form.append("category", category);
    return json<Schemas["Document"]>(`${cowPath(cowId)}/documents`, { method: "POST", form });
  },
  alert: (alertId: number) =>
    orDemo(
      () => json<Schemas["AlertDetail"]>(`/alerts/${alertId}`),
      () => demoAlert(alertId),
      () => false,
    ),
  acknowledgeAlert: (alertId: number) =>
    json<Schemas["Alert"]>(`/alerts/${alertId}/acknowledge`, { method: "POST" }),
  alertFeedback: (alertId: number, body: Schemas["AlertFeedbackCreate"]) =>
    json<Schemas["AlertFeedback"]>(`/alerts/${alertId}/feedback`, { method: "POST", json: body }),
  systemStatus: () =>
    orDemo(
      () => json<Schemas["SystemStatus"]>("/system/status"),
      demoStatus,
      () => false,
    ),
  models: () => orDemo(() => json<Schemas["ModelInfo"][]>("/orchestrator/models"), demoModels),
  modelHealth: (name: string, version: string) =>
    orDemo(
      () =>
        json<Schemas["ModelHealth"]>(
          `/orchestrator/models/${encodeURIComponent(name)}/${encodeURIComponent(version)}/health`,
        ),
      () => demoModelHealth(name, version),
      () => false,
    ),
  cameras: () => orDemo(() => json<Schemas["Camera"][]>("/config/cameras"), demoCameras),
  zones: () => orDemo(() => json<Schemas["Zone"][]>("/config/zones"), demoZones),
  proposals: (status?: Schemas["ProposalStatus"]) =>
    orDemo(
      () => json<Schemas["Proposal"][]>(`/proposals${status ? `?status=${status}` : ""}`),
      () => (status && status !== "proposed" ? [] : demoProposals()),
    ),
  decideProposal: (id: number, decision: "approve" | "reject", comment?: string) =>
    json<Schemas["Proposal"]>(`/proposals/${id}/${decision}`, {
      method: "POST",
      json: comment ? { comment } : {},
    }),

  async downloadDocument(documentId: number): Promise<Blob> {
    const res = await send(`/documents/${documentId}/content`, { accept: "*/*" });
    return res.blob();
  },
};
