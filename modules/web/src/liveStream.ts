/**
 * Live video from go2rtc, through the reverse proxy at `/live` (Caddy strips the prefix).
 *
 * WebRTC first (lowest delay): signalling goes over the same `/live` WebSocket, the media over
 * go2rtc's port 8555 (published, with `webrtc.candidates` set, in infra). If WebRTC cannot
 * connect or drops, MSE over the WebSocket is used, which needs only the HTTP port the proxy
 * already exposes. When MSE is missing (some phones) or fails, the page shows a JPEG snapshot
 * that refreshes every second.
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

/** MSE over a WebSocket, retrying with backoff, showing snapshots in between. */
function connectMse(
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

const WEBRTC_TIMEOUT_MS = 8_000;

/**
 * WebRTC through go2rtc's WebSocket signalling: the browser sends an offer, go2rtc answers, and
 * ICE candidates go both ways. No STUN server: the barn works offline, so only the candidates
 * go2rtc advertises (`webrtc.candidates`, UDP/TCP 8555) are used. Calls `onFail` once if the
 * connection cannot be made or drops, so the caller can fall back to MSE.
 */
function connectWebRtc(
  video: HTMLVideoElement,
  stream: string,
  onState: (state: LiveState) => void,
  onFail: () => void,
): () => void {
  onState("connecting");
  const pc = new RTCPeerConnection({ iceServers: [] });
  const ws = new WebSocket(wsUrl(stream));
  let live = false;
  let done = false;

  const teardown = () => {
    clearTimeout(timer);
    ws.onopen = ws.onmessage = ws.onerror = ws.onclose = null;
    pc.onconnectionstatechange = pc.ontrack = pc.onicecandidate = null;
    ws.close();
    pc.close();
    video.srcObject = null;
  };
  const fail = () => {
    if (done) return;
    done = true;
    teardown();
    onFail();
  };
  const timer = setTimeout(fail, WEBRTC_TIMEOUT_MS);
  const send = (msg: object) => ws.readyState === WebSocket.OPEN && ws.send(JSON.stringify(msg));

  pc.addTransceiver("video", { direction: "recvonly" });
  pc.ontrack = (event) => {
    video.srcObject = event.streams[0] ?? new MediaStream([event.track]);
  };
  pc.onicecandidate = (event) => {
    if (event.candidate) send({ type: "webrtc/candidate", value: event.candidate.candidate });
  };
  pc.onconnectionstatechange = () => {
    const state = pc.connectionState;
    if (state === "connected") {
      live = true;
      clearTimeout(timer);
      onState("live");
      video.play().catch(() => undefined); // muted, so autoplay is allowed
    } else if (state === "failed" || state === "closed" || (live && state === "disconnected")) {
      fail();
    }
  };

  ws.onopen = async () => {
    try {
      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);
      send({ type: "webrtc/offer", value: offer.sdp });
    } catch {
      fail();
    }
  };
  ws.onmessage = async (event: MessageEvent) => {
    if (typeof event.data !== "string") return;
    try {
      const msg = JSON.parse(event.data) as { type?: string; value?: string };
      if (msg.type === "webrtc/answer" && msg.value) {
        await pc.setRemoteDescription({ type: "answer", sdp: msg.value });
      } else if (msg.type === "webrtc/candidate" && msg.value) {
        await pc.addIceCandidate({ candidate: msg.value, sdpMid: "0" });
      } else if (msg.type === "error") {
        fail();
      }
    } catch {
      fail();
    }
  };
  ws.onerror = fail;
  ws.onclose = () => {
    if (!live) fail();
  };

  return () => {
    done = true;
    teardown();
  };
}

/**
 * Play `stream` in `video`: WebRTC when the browser has it, otherwise (or when WebRTC cannot
 * connect or drops) MSE, otherwise snapshots. Reports its state; returns a function that stops
 * everything.
 */
export function connectLive(
  video: HTMLVideoElement,
  stream: string,
  onState: (state: LiveState) => void,
): () => void {
  if (typeof RTCPeerConnection === "undefined" || typeof WebSocket === "undefined") {
    return connectMse(video, stream, onState);
  }
  let stopped = false;
  let stopMse: (() => void) | undefined;
  const fallBack = () => {
    if (!stopped && !stopMse) stopMse = connectMse(video, stream, onState);
  };
  const stopRtc = connectWebRtc(video, stream, onState, fallBack);
  return () => {
    stopped = true;
    stopRtc();
    stopMse?.();
  };
}
