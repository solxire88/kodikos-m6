import { connectLive, snapshotUrl, wsUrl, type LiveState } from "./liveStream";
import { centroid, polygon } from "./components/LivePlayer";

// ---------------------------------------------------------------- fakes for the browser APIs

class FakeSocket {
  static all: FakeSocket[] = [];
  binaryType = "";
  sent: string[] = [];
  closed = false;
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: unknown }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(public url: string) {
    FakeSocket.all.push(this);
  }
  send(data: string) {
    this.sent.push(data);
  }
  close() {
    if (this.closed) return;
    this.closed = true;
    this.onclose?.();
  }
}

class FakeBuffer {
  updating = false;
  mode = "";
  buffered = { length: 0, start: () => 0, end: () => 0 };
  appended: ArrayBuffer[] = [];
  private handlers: Record<string, () => void> = {};
  addEventListener(type: string, cb: () => void) {
    this.handlers[type] = cb;
  }
  appendBuffer(data: ArrayBuffer) {
    this.appended.push(data);
    this.updating = true;
  }
  remove() {}
  finish() {
    this.updating = false;
    this.handlers.updateend?.();
  }
}

class FakeMediaSource {
  static last: FakeMediaSource;
  static isTypeSupported = (type: string) =>
    type.includes("avc1.640029") || type.includes("mp4a.40.2");
  readyState = "closed";
  mime = "";
  buffer = new FakeBuffer();
  private handlers: Record<string, () => void> = {};
  constructor() {
    FakeMediaSource.last = this;
  }
  addEventListener(type: string, cb: () => void) {
    this.handlers[type] = cb;
  }
  addSourceBuffer(mime: string) {
    this.mime = mime;
    return this.buffer;
  }
  endOfStream() {}
  open() {
    this.readyState = "open";
    this.handlers.sourceopen?.();
  }
}

function fakeVideo() {
  const video = document.createElement("video");
  video.play = vi.fn(() => Promise.resolve());
  video.load = vi.fn();
  return video;
}

let states: LiveState[];
const record = (s: LiveState) => states.push(s);
const latest = () => FakeSocket.all[FakeSocket.all.length - 1];
const mse = (value: string) => JSON.stringify({ type: "mse", value });

beforeEach(() => {
  FakeSocket.all = [];
  states = [];
  vi.useFakeTimers();
  vi.stubGlobal("WebSocket", FakeSocket);
  vi.stubGlobal("MediaSource", FakeMediaSource);
  URL.createObjectURL = vi.fn(() => "blob:fake");
  URL.revokeObjectURL = vi.fn();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("urls", () => {
  it("builds the websocket and snapshot urls behind the /live proxy", () => {
    const loc = { protocol: "https:", host: "barn.local" } as Location;
    expect(wsUrl("cam 1", loc)).toBe("wss://barn.local/live/api/ws?src=cam%201");
    expect(wsUrl("cam1", { protocol: "http:", host: "localhost:5173" } as Location)).toBe(
      "ws://localhost:5173/live/api/ws?src=cam1",
    );
    expect(snapshotUrl("cam1", 3)).toBe("/live/api/frame.jpeg?src=cam1&n=3");
  });
});

describe("connectLive", () => {
  it("offers the codecs this browser can play, then plays what the server picks", () => {
    const video = fakeVideo();
    connectLive(video, "cam1", record);
    const socket = latest();
    expect(socket.url).toMatch(/\/live\/api\/ws\?src=cam1$/);
    expect(states).toEqual(["connecting"]);

    socket.onopen!();
    expect(JSON.parse(socket.sent[0])).toEqual({ type: "mse", value: "avc1.640029,mp4a.40.2" });

    socket.onmessage!({ data: mse('video/mp4; codecs="avc1.640029,mp4a.40.2"') });
    socket.onmessage!({ data: new ArrayBuffer(8) }); // arrives before the source is open
    const source = FakeMediaSource.last;
    source.open();
    expect(source.mime).toBe('video/mp4; codecs="avc1.640029,mp4a.40.2"');
    expect(source.buffer.appended).toHaveLength(1);

    source.buffer.finish();
    expect(states).toEqual(["connecting", "live"]);
    expect(video.play).toHaveBeenCalled();
  });

  it("appends segments one at a time", () => {
    connectLive(fakeVideo(), "cam1", record);
    const socket = latest();
    socket.onmessage!({ data: mse("video/mp4") });
    FakeMediaSource.last.open();
    const buffer = FakeMediaSource.last.buffer;
    socket.onmessage!({ data: new ArrayBuffer(1) });
    socket.onmessage!({ data: new ArrayBuffer(2) });
    expect(buffer.appended).toHaveLength(1);
    buffer.finish();
    expect(buffer.appended).toHaveLength(2);
  });

  it("falls back to snapshots when the connection drops, and retries with backoff", () => {
    connectLive(fakeVideo(), "cam1", record);
    latest().close();
    expect(states).toEqual(["connecting", "snapshot"]);

    vi.advanceTimersByTime(1999);
    expect(FakeSocket.all).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(FakeSocket.all).toHaveLength(2);
    expect(states.at(-1)).toBe("connecting");

    latest().close(); // second failure waits twice as long
    vi.advanceTimersByTime(3999);
    expect(FakeSocket.all).toHaveLength(2);
    vi.advanceTimersByTime(1);
    expect(FakeSocket.all).toHaveLength(3);
  });

  it("starts the backoff over after a successful stream", () => {
    connectLive(fakeVideo(), "cam1", record);
    latest().close();
    vi.advanceTimersByTime(2000);
    const socket = latest();
    socket.onmessage!({ data: mse("video/mp4") });
    FakeMediaSource.last.open();
    FakeMediaSource.last.buffer.finish(); // live again
    socket.close();
    vi.advanceTimersByTime(2000);
    expect(FakeSocket.all).toHaveLength(3);
  });

  it("treats a server error message as a failure", () => {
    connectLive(fakeVideo(), "cam1", record);
    latest().onmessage!({ data: JSON.stringify({ type: "error", value: "no stream" }) });
    expect(latest().closed).toBe(true);
    expect(states.at(-1)).toBe("snapshot");
  });

  it("gives up on a codec the browser cannot play", () => {
    connectLive(fakeVideo(), "cam1", record);
    latest().onmessage!({ data: mse("video/mp4") });
    FakeMediaSource.last.addSourceBuffer = () => {
      throw new Error("unsupported");
    };
    FakeMediaSource.last.open();
    expect(latest().closed).toBe(true);
  });

  it("stops for good when asked", () => {
    const stop = connectLive(fakeVideo(), "cam1", record);
    const socket = latest();
    stop();
    expect(socket.closed).toBe(true);
    vi.advanceTimersByTime(60_000);
    expect(FakeSocket.all).toHaveLength(1);
    expect(states).toEqual(["connecting"]); // no "snapshot" flash after unmount
  });

  it("uses snapshots only when the browser has no MediaSource", () => {
    vi.stubGlobal("MediaSource", undefined);
    const stop = connectLive(fakeVideo(), "cam1", record);
    expect(states).toEqual(["snapshot"]);
    expect(FakeSocket.all).toHaveLength(0);
    stop();
  });
});

describe("zone shapes", () => {
  it("accepts polygons inside the image and rejects the rest", () => {
    expect(
      polygon([
        [0, 0],
        [1, 0],
        [1, 1],
      ]),
    ).toHaveLength(3);
    expect(
      polygon([
        [0, 0],
        [1, 0],
      ]),
    ).toBeNull(); // a line
    expect(
      polygon([
        [0, 0],
        [1, 0],
        [1.2, 1],
      ]),
    ).toBeNull(); // outside the image
    expect(
      polygon([
        [0, 0],
        [1, 0],
        [Number.NaN, 1],
      ]),
    ).toBeNull();
    expect(
      polygon([
        [0, 0],
        [1, 0],
        [1, 1, 1],
      ]),
    ).toBeNull();
  });

  it("puts the badge in the middle of the shape", () => {
    expect(
      centroid([
        [0, 0],
        [1, 0],
        [1, 1],
        [0, 1],
      ]),
    ).toEqual([0.5, 0.5]);
  });
});
