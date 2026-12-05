/**
 * Server-Sent Events from the API: live alerts (`GET /alerts/stream`) and the cow boxes of a
 * camera (`GET /cameras/{id}/detections/stream`, see detectionStream.ts).
 *
 * Read with fetch instead of EventSource so the session header goes along (EventSource
 * cannot send headers). Reconnects with backoff and resumes with Last-Event-ID.
 */
import type { Schemas } from "@barn/contracts";
import { ApiError, send } from "./api";

export type SseMessage = { event: string; data: string; id?: string };

const RETRY_MIN_MS = 2_000;
const RETRY_MAX_MS = 60_000;

/** Split complete SSE messages off the front of `buffer`; return them and the remainder. */
export function parseSse(buffer: string): { messages: SseMessage[]; rest: string } {
  const normalized = buffer.replace(/\r\n?/g, "\n");
  const blocks = normalized.split("\n\n");
  const rest = blocks.pop() ?? "";
  const messages: SseMessage[] = [];
  for (const block of blocks) {
    let event = "message";
    let id: string | undefined;
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith(":")) continue; // comment
      const colon = line.indexOf(":");
      const field = colon === -1 ? line : line.slice(0, colon);
      const value = colon === -1 ? "" : line.slice(colon + 1).replace(/^ /, "");
      if (field === "event") event = value;
      else if (field === "data") data.push(value);
      else if (field === "id") id = value;
    }
    if (data.length > 0) messages.push({ event, data: data.join("\n"), id });
  }
  return { messages, rest };
}

const sleep = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => {
      clearTimeout(timer);
      resolve();
    });
  });

/**
 * Call `onEvent` with the JSON of every `event` message on `path` until the returned function is
 * called. A dropped stream is reopened with backoff, resuming from the last event id.
 */
export function subscribeSse<T>(
  path: string,
  event: string,
  onEvent: (data: T) => void,
): () => void {
  const abort = new AbortController();
  const { signal } = abort;
  let lastEventId: string | undefined;

  async function run() {
    let delay = RETRY_MIN_MS;
    while (!signal.aborted) {
      try {
        const res = await send(path, {
          accept: "text/event-stream",
          headers: lastEventId ? { "Last-Event-ID": lastEventId } : {},
          signal,
        });
        const reader = res.body?.getReader();
        if (!reader) throw new ApiError(0, "error.network");
        const decoder = new TextDecoder();
        let buffer = "";
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const { messages, rest } = parseSse(buffer);
          buffer = rest;
          for (const m of messages) {
            if (m.id) lastEventId = m.id;
            if (m.event !== event) continue;
            delay = RETRY_MIN_MS; // the stream works: reset backoff
            try {
              onEvent(JSON.parse(m.data) as T);
            } catch {
              // malformed event: skip it, keep the stream
            }
          }
        }
      } catch (err) {
        if (signal.aborted) return;
        if (err instanceof ApiError && err.status === 401) return; // signed out
      }
      await sleep(delay, signal);
      delay = Math.min(delay * 2, RETRY_MAX_MS);
    }
  }

  void run();
  return () => abort.abort();
}

/** Call `onEvent` for every alert change until the returned function is called. */
export const subscribeAlerts = (onEvent: (event: Schemas["AlertEvent"]) => void) =>
  subscribeSse("/alerts/stream", "alert", onEvent);
