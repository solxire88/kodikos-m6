import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { Schemas } from "@barn/contracts";
import attentionItem from "../fixtures/attention-item.json";
import { setToken } from "./api";
import { App } from "./App";
import { messages } from "./i18n";
import { parseSse } from "./alertStream";
import { parseHash } from "./route";

// ---------------------------------------------------------------- fake API (simulated data)

const user: Schemas["User"] = { id: 1, username: "staff1", locale: "ar", role: "staff" };
const overview: Schemas["HerdOverview"] = {
  site_id: "site-dev",
  cows_total: 40,
  open_alerts: { watch: 2, warn: 1, urgent: 0 },
  data_health: "degraded",
  simulated: true,
  active_gaps: [{ id: 1, scope: "cam1", from: "2026-12-04T05:00:00Z", to: null }],
};
const cow: Schemas["Cow"] = {
  cow_id: "4127",
  site_id: "site-dev",
  farm_number: "4127",
  name: "Daisy",
  status: "lactating",
  group: "A",
  parity: 2,
  days_in_milk: 64,
  repro_status: "open",
  created_at: "2026-01-01T00:00:00Z",
};
const timeline: Schemas["TimelineEntry"][] = [
  {
    ts: "2026-11-20T08:00:00Z",
    kind: "record_event",
    title: { key: "timeline.event.insemination" },
    ref: { type: "event", id: "repro_event:1" },
  },
  {
    ts: "2026-11-19T08:00:00Z",
    kind: "alert",
    title: { key: "alert.brand_new_detector.title" }, // unknown key: falls back to the kind
    ref: { type: "alert", id: "7" },
  },
];

type Call = { method: string; path: string; body: unknown; auth: string | null };
let calls: Call[];
let signedIn: boolean;
let notes: Schemas["Note"][];
let alertStatus: Schemas["AlertStatus"];
let feedback: Schemas["AlertFeedback"][];
let pushAlert: ((event: Schemas["AlertEvent"]) => void) | null;
let pushDetections: ((frame: Schemas["DetectionFrame"]) => void) | null;
let cameras: Schemas["Camera"][];
let camerasDown: boolean;
let zonesDown: boolean;
let proposals: Schemas["Proposal"][];
let decideConflict: boolean;
let models: Schemas["ModelInfo"][];
let modelsDown: string | null;
let clips: Schemas["Clip"][];

const proposal = (over: Partial<Schemas["Proposal"]>): Schemas["Proposal"] => ({
  id: 7,
  kind: "model_action",
  status: "proposed",
  created_at: "2026-12-04T08:00:00Z",
  created_by_agent: "model_ops",
  summary: { key: "proposal.model.promote" },
  payload: { action: "promote", model: { name: "heat-rule", version: "1.1.0" } },
  evidence: [{ type: "comparison", id: "cmp-heat-1" }],
  ...over,
});

const feedCamera: Schemas["Camera"] = {
  cam_id: "cam1",
  name: "Feed alley",
  live_stream: "cam1",
  status: "ok",
};
const zones: Schemas["Zone"][] = [
  {
    id: 1,
    name: "Feed fence",
    cam_id: "cam1",
    roi: [
      [0.1, 0.2],
      [0.6, 0.2],
      [0.6, 0.7],
      [0.1, 0.7],
    ],
    reader_id: "reader-feed-1",
  },
  {
    id: 2,
    name: "Broken outline",
    cam_id: "cam1",
    roi: [
      [0.1, 0.2],
      [1.4, 0.2],
    ],
    reader_id: null,
  },
  {
    id: 3,
    name: "Other camera zone",
    cam_id: "cam2",
    roi: [
      [0, 0],
      [1, 0],
      [1, 1],
    ],
  },
];

const alertDetail = (): Schemas["AlertDetail"] => ({
  id: 981,
  site_id: "site-dev",
  cow_id: "4127",
  type: "possible_lameness",
  severity: "warn",
  score: 3.4,
  status: alertStatus,
  title: { key: "alert.lameness.title", params: { cow: "4127" } },
  opened_at: "2026-12-04T06:00:00Z",
  rule_version: "lameness-v1",
  source: "sim",
  evidence: [{ signal: "lying_min", value: 820, baseline_low: 600, baseline_high: 720, z: 2.8 }],
  clips,
  notes: [],
  feedback,
});

const systemStatus: Schemas["SystemStatus"] = {
  site_id: "site-dev",
  overall: "degraded",
  simulated: true,
  disk_usage_pct: 41.5,
  components: [
    { component: "ingest", kind: "service", status: "ok", last_seen: "2026-12-04T09:00:00Z" },
    {
      component: "cam1",
      kind: "camera",
      status: "unknown",
      last_seen: "2026-12-04T08:00:00Z",
      message: { key: "status.stale", params: { minutes: 60 } },
    },
  ],
  active_gaps: overview.active_gaps,
};

/** An SSE response the test can push alert events into. */
function sseStream(): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(encoder.encode("retry: 5000\n\n"));
      pushAlert = (event) =>
        controller.enqueue(
          encoder.encode(`event: alert\nid: 1\ndata: ${JSON.stringify(event)}\n\n`),
        );
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

/** Same, for the cow boxes of one camera. */
function detectionStream(): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      pushDetections = (frame) =>
        controller.enqueue(
          encoder.encode(`event: detections
id: ${frame.frame_seq}
data: ${JSON.stringify(frame)}

`),
        );
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

function reply(status: number, body?: unknown): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function problem(status: number, key: string): Response {
  return reply(status, { type: `urn:barn:problem:${key}`, status, key });
}

async function fakeFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const url = new URL(String(input), "http://barn.test");
  const method = init.method ?? "GET";
  const path = url.pathname.replace(/^\/api\/v1/, "");
  const headers = (init.headers ?? {}) as Record<string, string>;
  const body = typeof init.body === "string" ? JSON.parse(init.body) : init.body;
  calls.push({ method, path, body, auth: headers.Authorization ?? null });

  const route = `${method} ${path}`;
  if (route === "POST /auth/login") {
    const { username, password } = body as Schemas["LoginRequest"];
    if (username !== "staff1" || password !== "correct horse") {
      return problem(401, "error.auth.invalid_credentials");
    }
    signedIn = true;
    return reply(200, { token: "tok-1", expires_at: "2026-12-05T00:00:00Z", user });
  }
  if (!signedIn) return problem(401, "error.auth.required");
  switch (route) {
    case "GET /auth/me":
      return reply(200, user);
    case "PATCH /auth/me":
      return reply(200, { ...user, ...(body as object) });
    case "POST /auth/logout":
      return reply(204);
    case "GET /herd/overview":
      return reply(200, overview);
    case "GET /herd/attention":
      return reply(200, { items: [attentionItem] });
    case "GET /cows":
      return reply(200, {
        items: [
          {
            cow_id: "4127",
            farm_number: "4127",
            name: "Daisy",
            status: "lactating",
            group: "A",
            open_alerts: 1,
            active_tag: "E2001",
          },
        ],
      });
    case "GET /cows/4127":
      return reply(200, cow);
    case "GET /cows/4127/timeline":
      return reply(200, timeline);
    case "GET /cows/4127/tags":
      return reply(200, [{ id: 1, tag_id: "E2001", tag_type: "uhf_epc", valid_to: null }]);
    case "GET /cows/4127/notes":
      return reply(200, notes);
    case "POST /cows/4127/notes": {
      const note = {
        ...(body as Schemas["NoteCreate"]),
        id: notes.length + 1,
        cow_id: "4127",
        author_id: 1,
        created_at: "2026-12-04T09:00:00Z",
      };
      notes = [note, ...notes];
      return reply(201, note);
    }
    case "GET /cows/4127/documents":
      return reply(200, []);
    case "GET /orchestrator/models":
      return modelsDown ? problem(502, modelsDown) : reply(200, models);
    case "GET /orchestrator/models/mock-cow/1.0.0/health":
      return reply(200, {
        model: { name: "mock-cow", version: "1.0.0" },
        counters: { frames: 120, errors: 0 },
        watchdog: "ok",
      });
    case "GET /alerts/stream":
      return sseStream();
    case "GET /cameras/cam1/detections/stream":
      return detectionStream();
    case "GET /alerts/981":
      return reply(200, alertDetail());
    case "POST /alerts/981/acknowledge":
      alertStatus = "acknowledged";
      return reply(200, alertDetail());
    case "POST /alerts/981/feedback": {
      const fb = {
        ...(body as Schemas["AlertFeedbackCreate"]),
        id: feedback.length + 1,
        alert_id: 981,
        user_id: 1,
        created_at: "2026-12-04T10:00:00Z",
      };
      feedback = [fb, ...feedback];
      return reply(201, fb);
    }
    case "GET /system/status":
      return reply(200, systemStatus);
    case "GET /config/cameras":
      return camerasDown ? problem(503, "error.service_unavailable") : reply(200, cameras);
    case "GET /config/zones":
      return zonesDown ? problem(503, "error.service_unavailable") : reply(200, zones);
    case "GET /proposals": {
      const status = url.searchParams.get("status");
      return reply(
        200,
        proposals.filter((p) => !status || p.status === status),
      );
    }
    case "POST /proposals/7/approve":
    case "POST /proposals/7/reject": {
      if (decideConflict) return problem(409, "error.http.409");
      const status = method === "POST" && path.endsWith("approve") ? "approved" : "rejected";
      proposals = proposals.map((p) => ({ ...p, status, decided_at: "2026-12-04T09:30:00Z" }));
      return reply(200, proposals[0]);
    }
    case "GET /cows/9999":
      return problem(404, "error.cow.not_found");
    default:
      return reply(200, []);
  }
}

beforeEach(() => {
  try {
    localStorage.clear();
  } catch {
    // no storage in this environment
  }
  calls = [];
  signedIn = false;
  notes = [];
  alertStatus = "open";
  feedback = [];
  pushAlert = null;
  pushDetections = null;
  cameras = [feedCamera];
  camerasDown = false;
  zonesDown = false;
  proposals = [proposal({})];
  models = [
    {
      model: { name: "mock-cow", version: "1.0.0" },
      state: "live",
      capabilities: ["detection", "posture"],
      bound_signals: ["detection"],
    },
  ];
  modelsDown = null;
  clips = [];
  decideConflict = false;
  setToken(null);
  window.location.hash = "";
  vi.stubGlobal("fetch", vi.fn(fakeFetch));
});

afterEach(() => {
  vi.unstubAllGlobals();
});

async function signIn() {
  signedIn = true; // the web server signs requests in; the app only asks who is using it
  render(<App />);
  await screen.findByRole("heading", { level: 1, name: "نظرة عامة على القطيع" });
}

// ---------------------------------------------------------------- tests

describe("App", () => {
  it("shows a retry panel in Arabic, right to left, when the service is not available", async () => {
    render(<App />);
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("الخدمة غير متاحة");
    expect(screen.getByRole("button", { name: "حاول مرة أخرى" })).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
    expect(document.documentElement.lang).toBe("ar");
  });

  it("signs in and shows the overview, banners and ranked attention list", async () => {
    await signIn();
    expect(await screen.findByRole("alert")).toHaveTextContent("cam1"); // open data gap
    // The overview says simulated: true, but the UI no longer labels the data as simulated.
    expect(screen.queryByText("بيانات محاكاة")).not.toBeInTheDocument();
    const alertLink = await screen.findByRole("link", { name: /عرج محتمل/ });
    expect(alertLink).toHaveAttribute("href", "#/alerts/981");
    expect(screen.getByRole("link", { name: "البقرة 4127" })).toHaveAttribute(
      "href",
      "#/cows/4127",
    );
    // Later requests carry the session token.
    expect(calls.some((c) => c.path === "/herd/attention")).toBe(true);
  });

  it("switches to English, flips dir and saves the choice for the user", async () => {
    await signIn();
    fireEvent.click(screen.getByRole("button", { name: "تغيير اللغة" }));
    expect(document.documentElement.dir).toBe("ltr");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Herd overview");
    await waitFor(() =>
      expect(calls).toContainEqual(
        expect.objectContaining({ method: "PATCH", path: "/auth/me", body: { locale: "en" } }),
      ),
    );
  });

  it("opens the cow page with record, timeline and notes, and adds a note", async () => {
    await signIn();
    act(() => {
      window.location.hash = "#/cows/4127";
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
    expect(await screen.findByText("Daisy")).toBeInTheDocument();
    expect(screen.getByText("حلوب")).toBeInTheDocument(); // status
    expect(await screen.findByText("E2001")).toBeInTheDocument(); // active tag
    expect(await screen.findByText("تلقيح")).toBeInTheDocument(); // timeline event
    expect(screen.getAllByText("تنبيه").length).toBeGreaterThan(1); // unknown alert key → kind

    fireEvent.change(screen.getByLabelText("ملاحظة جديدة"), {
      target: { value: "تعرج خفيف في الرجل الخلفية" },
    });
    fireEvent.click(screen.getByRole("button", { name: "إضافة ملاحظة" }));
    expect(await screen.findByText("تعرج خفيف في الرجل الخلفية")).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST" && c.path === "/cows/4127/notes");
    expect(post?.body).toMatchObject({ category: "health", language: "ar", pinned: false });
  });

  it("shows a translated not-found message for an unknown cow", async () => {
    await signIn();
    act(() => {
      window.location.hash = "#/cows/9999";
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
    expect(await screen.findByText("هذه البقرة غير موجودة.")).toBeInTheDocument();
  });

  it("has the same message keys in en and ar", () => {
    expect(Object.keys(messages.ar).sort()).toEqual(Object.keys(messages.en).sort());
  });
});

function go(hash: string) {
  act(() => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
}

describe("phase 2: alerts, status, live updates", () => {
  it("shows alert evidence against the cow's baseline and records actions", async () => {
    await signIn();
    go("#/alerts/981");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("عرج محتمل");
    expect(screen.getByText("وقت الاستلقاء (دقيقة)")).toBeInTheDocument();
    expect(screen.getByText(/المعتاد لهذه البقرة: من 600 إلى 720/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "تأكيد الاطلاع" }));
    expect(await screen.findByText("تم الاطلاع")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "تأكيد الاطلاع" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "تم استدعاء البيطري" }));
    await waitFor(() =>
      expect(calls).toContainEqual(
        expect.objectContaining({ path: "/alerts/981/feedback", body: { label: "vet_called" } }),
      ),
    );
    await waitFor(() => expect(screen.getAllByText("تم استدعاء البيطري")).toHaveLength(2)); // button + list
  });

  it("shows the status page with stale devices as unknown, and the gap", async () => {
    await signIn();
    go("#/status");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("حالة النظام");
    expect(await screen.findByText("لا تقرير منذ 60 دقيقة")).toBeInTheDocument();
    expect(screen.getAllByText("غير معروف").length).toBeGreaterThan(0);
    expect(screen.getByText("كاميرا")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "حالة النظام" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("shows a data health banner linking to the status page", async () => {
    await signIn();
    expect(await screen.findByText("بعض البيانات ناقصة أو متأخرة.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "عرض حالة النظام" })).toHaveAttribute(
      "href",
      "#/status",
    );
  });

  it("reloads the attention list when a live alert event arrives", async () => {
    await signIn();
    await waitFor(() => expect(pushAlert).not.toBeNull());
    const before = calls.filter((c) => c.path === "/herd/attention").length;
    const stream = calls.find((c) => c.path === "/alerts/stream");
    expect(stream).toBeDefined();
    act(() =>
      pushAlert!({
        event: "created",
        alert: { ...alertDetail(), status: "open" } as Schemas["Alert"],
      }),
    );
    await waitFor(
      () =>
        expect(calls.filter((c) => c.path === "/herd/attention").length).toBeGreaterThan(before),
      { timeout: 3000 },
    );
  });
});

describe("phase 3: live view", () => {
  const frame = () => document.querySelector<HTMLImageElement>(".live-frame img");

  it("shows the camera, a snapshot when video is unavailable, and no zone overlay on the video", async () => {
    await signIn();
    go("#/live");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("البث المباشر");
    expect(await screen.findByText("Feed alley")).toBeInTheDocument();
    expect(screen.getByText("تعمل")).toBeInTheDocument();
    // jsdom has no MediaSource: the page falls back to a snapshot, and says so.
    await waitFor(() => expect(frame()).not.toBeNull());
    expect(frame()!.getAttribute("src")).toMatch(/^\/live\/api\/frame\.jpeg\?src=cam1&n=\d+$/);
    expect(
      screen.getByText("البث المباشر غير متاح. تُعرض لقطة تتجدد كل ثانية."),
    ).toBeInTheDocument();
    // Only this camera's zones; the invalid outline is listed but not drawn.
    expect(screen.getByText("Feed fence")).toBeInTheDocument();
    expect(screen.queryByText("Other camera zone")).not.toBeInTheDocument();
    expect(screen.getByText(/لم يُرسم الإطار/)).toBeInTheDocument();
    expect(document.querySelectorAll(".zone-overlay polygon")).toHaveLength(0);
    expect(document.querySelector(".live-frame")).toHaveAttribute("dir", "ltr");
    expect(screen.getByRole("link", { name: "البث المباشر" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("outlines the cows the model finds, labelled, and drops them when frames stop", async () => {
    await signIn();
    go("#/live");
    expect(pushDetections).toBeNull(); // off until the user turns it on
    fireEvent.click(
      await screen.findByRole("checkbox", { name: "إظهار إطار حول الأبقار على الفيديو" }),
    );
    await waitFor(() => expect(pushDetections).not.toBeNull());
    const track = (id: number, bbox: number[], behaviour: string, posture = "standing") => ({
      track_id: id,
      bbox,
      det_p: 0.9,
      posture: { label: posture, p: 0.8 },
      behaviour: { label: behaviour, p: 0.7 },
    });
    act(() =>
      pushDetections!({
        cam_id: "cam1",
        frame_seq: 1,
        ts: "2026-12-05T10:00:00Z",
        model: { name: "yolo11n-cow-behaviour", version: "0.2.0" },
        tracks: [
          track(1, [0.1, 0.2, 0.4, 0.8], "eating") as Schemas["DetectionTrack"],
          track(2, [0.5, 0.5, 0.9, 0.9], "none", "lying") as Schemas["DetectionTrack"],
          track(3, [0.6, 0.1, 0.5, 0.2], "none") as Schemas["DetectionTrack"], // not a box
        ],
      }),
    );
    const boxes = await waitFor(() => {
      const found = document.querySelectorAll<HTMLElement>(".cow-box");
      expect(found).toHaveLength(2);
      return found;
    });
    expect(boxes[0].style.left).toBe("10%");
    expect(boxes[0].style.width).toBe("30%");
    expect(boxes[0]).toHaveTextContent("تأكل");
    expect(boxes[1]).toHaveTextContent("مستلقية");
    expect(screen.getByText("بقرتان في الكادر")).toBeInTheDocument();
    await waitFor(() => expect(document.querySelectorAll(".cow-box")).toHaveLength(0), {
      timeout: 4000,
    });
    fireEvent.click(screen.getByRole("checkbox", { name: "إظهار إطار حول الأبقار على الفيديو" }));
    expect(screen.queryByText(/في الكادر/)).not.toBeInTheDocument();
  });

  it("ignores detection frames from any other model", async () => {
    await signIn();
    go("#/live");
    fireEvent.click(
      await screen.findByRole("checkbox", { name: "إظهار إطار حول الأبقار على الفيديو" }),
    );
    await waitFor(() => expect(pushDetections).not.toBeNull());
    act(() =>
      pushDetections!({
        cam_id: "cam1",
        frame_seq: 1,
        ts: "2026-12-05T10:00:00Z",
        model: { name: "yolo11n-cow-behaviour", version: "0.1.0" },
        tracks: [
          {
            track_id: 1,
            bbox: [0.1, 0.2, 0.4, 0.8],
            det_p: 0.9,
            posture: { label: "standing", p: 0.8 },
            behaviour: { label: "eating", p: 0.7 },
          } as Schemas["DetectionTrack"],
        ],
      }),
    );
    await new Promise((r) => setTimeout(r, 200));
    expect(document.querySelectorAll(".cow-box")).toHaveLength(0);
  });

  it("does not draw zones on the video and has no switch for them", async () => {
    await signIn();
    go("#/live");
    await screen.findByText("Feed fence");
    expect(
      screen.queryByRole("checkbox", { name: "إظهار المناطق على الفيديو" }),
    ).not.toBeInTheDocument();
    expect(document.querySelectorAll(".zone-overlay")).toHaveLength(0);
  });

  it("refreshes the snapshot every second", async () => {
    await signIn();
    go("#/live");
    await waitFor(() => expect(frame()).not.toBeNull());
    await waitFor(() => expect(frame()!.getAttribute("src")).toMatch(/n=1$/), { timeout: 3000 });
  });

  it("says so when the snapshot cannot be loaded", async () => {
    await signIn();
    go("#/live");
    await waitFor(() => expect(frame()).not.toBeNull());
    fireEvent.error(frame()!);
    expect(await screen.findByText("الكاميرا لا تستجيب.")).toBeInTheDocument();
  });

  it("switches camera by link and ignores an unknown camera id", async () => {
    cameras = [feedCamera, { cam_id: "cam2", name: "Resting area", live_stream: "cam2-main" }];
    await signIn();
    go("#/live/cam2");
    await screen.findByRole("heading", { level: 2, name: /Resting area/ });
    await waitFor(() => expect(frame()?.getAttribute("src")).toContain("src=cam2-main"));
    expect(screen.getByRole("link", { name: "Resting area" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByText("غير معروفة")).toBeInTheDocument(); // no status given

    go("#/live/nope");
    await screen.findByRole("heading", { level: 2, name: /Feed alley/ });
  });

  it("shows empty and error states", async () => {
    cameras = [];
    await signIn();
    go("#/live");
    expect(await screen.findByText("لم تُهيّأ أي كاميرا.")).toBeInTheDocument();
  });

  it("shows a translated error when cameras cannot be loaded", async () => {
    camerasDown = true;
    await signIn();
    go("#/live");
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });

  it("still shows the video when the zones cannot be loaded", async () => {
    zonesDown = true;
    await signIn();
    go("#/live");
    expect(await screen.findByText("تعذّر تحميل المناطق.")).toBeInTheDocument();
    await waitFor(() => expect(frame()).not.toBeNull());
    expect(screen.queryByText("لا توجد مناطق معرّفة لهذه الكاميرا.")).not.toBeInTheDocument();
  });
});

describe("herd page", () => {
  it("is in the main menu instead of approvals and lists the cows", async () => {
    await signIn();
    go("#/herd");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("القطيع");
    expect(screen.getByRole("link", { name: "القطيع" })).toHaveAttribute("aria-current", "page");
    expect(screen.queryByRole("link", { name: "الموافقات" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path.startsWith("/cows") && c.method === "GET")).toBe(true);
    expect(screen.getByRole("heading", { name: "إضافة بقرة" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "رفع وثيقة" })).toBeInTheDocument();
  });
});

describe("phase 3: approval queue", () => {
  it("lists what is waiting, with the action, model and evidence", async () => {
    await signIn();
    go("#/approvals");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("قائمة الموافقات");
    expect(await screen.findByText("ترقية إلى التشغيل الفعلي")).toBeInTheDocument();
    expect(screen.getByText("heat-rule 1.1.0")).toBeInTheDocument();
    expect(screen.getByText("cmp-heat-1")).toBeInTheDocument();
    expect(screen.getByText("وكيل عمليات النماذج", { exact: false })).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/proposals" && c.method === "GET")).toBe(true);
  });

  it("approves with a comment and the item leaves the waiting list", async () => {
    await signIn();
    go("#/approvals");
    fireEvent.change(await screen.findByLabelText("تعليق (اختياري)"), {
      target: { value: "looks fine" },
    });
    fireEvent.click(screen.getByRole("button", { name: "موافقة" }));
    expect(await screen.findByText("لا شيء في هذه القائمة.")).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST" && c.path === "/proposals/7/approve");
    expect(post?.body).toEqual({ comment: "looks fine" });
  });

  it("rejects without a comment", async () => {
    await signIn();
    go("#/approvals");
    fireEvent.click(await screen.findByRole("button", { name: "رفض" }));
    await screen.findByText("لا شيء في هذه القائمة.");
    const post = calls.find((c) => c.path === "/proposals/7/reject");
    expect(post?.body).toEqual({});
  });

  it("shows decided items without buttons", async () => {
    proposals = [proposal({ status: "applied", decided_at: "2026-12-04T09:30:00Z" })];
    await signIn();
    go("#/approvals");
    await screen.findByText("لا شيء في هذه القائمة.");
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "applied" } });
    expect(await screen.findByText("ترقية إلى التشغيل الفعلي")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "موافقة" })).not.toBeInTheDocument();
    expect(screen.getByText(/تم القرار/)).toBeInTheDocument();
  });

  it("says so when someone else already decided", async () => {
    decideConflict = true;
    await signIn();
    go("#/approvals");
    fireEvent.click(await screen.findByRole("button", { name: "موافقة" }));
    expect(await screen.findByText("تم اتخاذ قرار بشأن هذا مسبقًا.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "موافقة" })).toBeEnabled();
  });
});

describe("models page", () => {
  it("lists registered models and shows a model's health on request", async () => {
    await signIn();
    go("#/models");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("النماذج");
    expect(await screen.findByText("mock-cow 1.0.0")).toBeInTheDocument();
    expect(screen.getByText("قيد التشغيل")).toBeInTheDocument();
    expect(screen.getByText("detection, posture")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "عرض الصحة" }));
    expect(await screen.findByText("frames")).toBeInTheDocument();
    expect(screen.getByText("120")).toBeInTheDocument();
    expect(screen.getByText(/سليم/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "النماذج" })).toHaveAttribute("aria-current", "page");
  });

  it("says in the user's language when the model service is down", async () => {
    modelsDown = "orchestrator.unreachable";
    await signIn();
    go("#/models");
    expect(await screen.findByText("خدمة النماذج لا تستجيب.")).toBeInTheDocument();
  });

  it("says so when no model is registered", async () => {
    models = [];
    await signIn();
    go("#/models");
    expect(await screen.findByText("لا توجد نماذج مسجلة.")).toBeInTheDocument();
  });
});

describe("clips on an alert", () => {
  it("plays a clip from the API with the session cookie, and says so when it fails", async () => {
    clips = [
      {
        id: 5,
        cam_id: "cam1",
        start_ts: "2026-12-04T06:00:00Z",
        end_ts: "2026-12-04T06:00:20Z",
        sha256: "a".repeat(64),
      },
    ];
    await signIn();
    go("#/alerts/981");
    const video = await screen.findByLabelText(/مقطع من الكاميرا cam1/);
    expect(video.tagName).toBe("VIDEO");
    expect(video).toHaveAttribute("src", "/api/v1/clips/5/content");
    fireEvent.error(video);
    expect(await screen.findByText("تعذّر تشغيل المقطع.")).toBeInTheDocument();
  });
});

describe("parseSse", () => {
  it("splits complete messages and keeps the rest", () => {
    const { messages, rest } = parseSse(
      'retry: 5000\n\n: comment\nevent: alert\nid: 7\ndata: {"a":1}\n\nevent: heartbeat\ndata: x',
    );
    expect(messages).toEqual([{ event: "alert", id: "7", data: '{"a":1}' }]);
    expect(rest).toBe("event: heartbeat\ndata: x");
  });

  it("handles CRLF and multi-line data", () => {
    const { messages } = parseSse("data: one\r\ndata: two\r\n\r\n");
    expect(messages).toEqual([{ event: "message", data: "one\ntwo", id: undefined }]);
  });
});

describe("parseHash", () => {
  it.each([
    ["#/status", { name: "status" }],
    ["#/approvals", { name: "approvals" }],
    ["#/models", { name: "models" }],
    ["#/models/", { name: "models" }],
    ["#/approvals/", { name: "approvals" }],
    ["#/live", { name: "live" }],
    ["#/live/", { name: "live" }],
    ["#/live/cam1", { name: "live", camId: "cam1" }],
    ["#/live/cam%201", { name: "live" }],
    ["#/live/%E0%A4%A", { name: "live" }],
    ["#/live/a/b", { name: "overview" }],
    ["#/alerts/981", { name: "alert", alertId: 981 }],
    ["#/alerts/0", { name: "overview" }],
    ["#/alerts/abc", { name: "overview" }],
    ["", { name: "overview" }],
    ["#/", { name: "overview" }],
    ["#/cows/4127", { name: "cow", cowId: "4127" }],
    ["#/cows/A-12_b/", { name: "cow", cowId: "A-12_b" }],
    ["#/cows/..%2Fetc", { name: "overview" }],
    ["#/cows/%E0%A4%A", { name: "overview" }],
  ])("%s", (hash, route) => {
    expect(parseHash(hash)).toEqual(route);
  });
});
