/**
 * Live video from go2rtc, through the reverse proxy at `/live` (Caddy strips the prefix).
 *
 * MSE over a WebSocket: it needs only the HTTP port the proxy already exposes. WebRTC would
 * also need UDP 8555 published and ICE candidates configured (infra). When MSE is missing
 * (some phones) or fails, the page shows a JPEG snapshot that refreshes every second.
 *
 * Protocol (go2rtc `/api/ws`): the client sends {type:"mse", value:<codecs it can play>}, the
 * server answers {type:"mse", value:<mime type>} and then streams fMP4 segments as binary.
 */

export type LiveState = "connecting" | "live" | "snapshot";

export const LIVE_BASE = "/live";
const CODECS = [
  "avc1.640029",
  "avc1.64002A",
  "avc1.640033",
  "hvc1.1.6.L153.B0",
  "mp4a.40.2",
  "mp4a.40.5",
  "flac",
  "opus",
];
const RETRY_MIN_MS = 2_000;
const RETRY_MAX_MS = 30_000;
const KEEP_SECONDS = 10; // buffer kept behind the live edge
const MAX_BUFFER_SECONDS = 20;
const MAX_LAG_SECONDS = 4; // further behind than this and we jump to the live edge

export const wsUrl = (stream: string, loc: Location = window.location): string =>
  `${loc.protocol === "https:" ? "wss:" : "ws:"}//${loc.host}${LIVE_BASE}/api/ws?src=${encodeURIComponent(stream)}`;

export const snapshotUrl = (stream: string, n: number): string =>
  `${LIVE_BASE}/api/frame.jpeg?src=${encodeURIComponent(stream)}&n=${n}`;

type MediaSourceCtor = {
  new (): MediaSource;
  isTypeSupported(type: string): boolean;
};

/** `ManagedMediaSource` is what iPhones offer instead of `MediaSource`. */
export function mediaSourceCtor(): MediaSourceCtor | undefined {
  const g = globalThis as unknown as Record<string, MediaSourceCtor | undefined>;
  return g.MediaSource ?? g.ManagedMediaSource;
}

export function supportedCodecs(ctor: MediaSourceCtor): string {
  return CODECS.filter((c) => ctor.isTypeSupported(`video/mp4; codecs="${c}"`)).join();
}

/** Play `stream` in `video`. Reports its state; returns a function that stops everything. */
export function connectLive(
  video: HTMLVideoElement,
  stream: string,
  onState: (state: LiveState) => void,
): () => void {
  const ctor = mediaSourceCtor();
  if (!ctor || typeof WebSocket === "undefined") {
    onState("snapshot");
    return () => undefined;
  }

  const Source: MediaSourceCtor = ctor; // narrowed for the closures below
  let stopped = false;
  let retryMs = RETRY_MIN_MS;
  let retryTimer: ReturnType<typeof setTimeout> | undefined;
  let closeCurrent: (() => void) | undefined;

  function open(): void {
    onState("connecting");
    const socket = new WebSocket(wsUrl(stream));
    socket.binaryType = "arraybuffer";
    const queue: ArrayBuffer[] = [];
    let source: MediaSource | undefined;
    let buffer: SourceBuffer | undefined;
    let played = false;
    let finished = false;

    const pump = () => {
      if (!buffer || buffer.updating || queue.length === 0) return;
      try {
        buffer.appendBuffer(queue.shift() as ArrayBuffer);
      } catch {
        socket.close(); // quota or decode error: start over
      }
    };

    const trim = () => {
      if (!buffer || buffer.updating || buffer.buffered.length === 0) return;
      const start = buffer.buffered.start(0);
      const end = buffer.buffered.end(buffer.buffered.length - 1);
      if (end - video.currentTime > MAX_LAG_SECONDS) video.currentTime = end - 1;
      if (end - start > MAX_BUFFER_SECONDS) {
        try {
          buffer.remove(start, end - KEEP_SECONDS);
        } catch {
          // the next update retries
        }
      }
    };

    const begin = (mime: string) => {
      const ms = new Source();
      source = ms;
      const url = URL.createObjectURL(ms as unknown as Blob);
      video.src = url;
      ms.addEventListener(
        "sourceopen",
        () => {
          URL.revokeObjectURL(url);
          try {
            buffer = ms.addSourceBuffer(mime);
          } catch {
            socket.close(); // codec we cannot play
            return;
          }
          buffer.mode = "segments";
          buffer.addEventListener("updateend", () => {
            if (!played) {
              played = true;
              retryMs = RETRY_MIN_MS;
              onState("live");
              video.play().catch(() => undefined); // muted, so autoplay is allowed
            }
            trim();
            pump();
          });
          pump();
        },
        { once: true },
      );
    };

    const cleanup = () => {
      if (finished) return;
      finished = true;
      queue.length = 0;
      try {
        if (source && source.readyState === "open") source.endOfStream();
      } catch {
        // already closed
      }
      video.removeAttribute("src");
      video.load();
    };

    socket.onopen = () =>
      socket.send(JSON.stringify({ type: "mse", value: supportedCodecs(Source) }));
    socket.onmessage = (event: MessageEvent) => {
      if (typeof event.data === "string") {
        try {
          const msg = JSON.parse(event.data) as { type?: string; value?: string };
          if (msg.type === "mse" && typeof msg.value === "string") begin(msg.value);
          else if (msg.type === "error") socket.close();
        } catch {
          socket.close();
        }
        return;
      }
      queue.push(event.data as ArrayBuffer);
      pump();
    };
    socket.onclose = () => {
      cleanup();
      closeCurrent = undefined;
      if (stopped) return;
      onState("snapshot"); // keep showing something while we retry
      retryTimer = setTimeout(open, retryMs);
      retryMs = Math.min(retryMs * 2, RETRY_MAX_MS);
    };
    socket.onerror = () => socket.close();
    closeCurrent = () => socket.close();
  }

  open();
  return () => {
    stopped = true;
    clearTimeout(retryTimer);
    closeCurrent?.();
  };
}
