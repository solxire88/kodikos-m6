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
  clips: [],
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
    case "GET /alerts/stream":
      return sseStream();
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
    case "GET /cows/9999":
      return problem(404, "error.cow.not_found");
    default:
      return reply(200, []);
  }
}

beforeEach(() => {
  calls = [];
  signedIn = false;
  notes = [];
  alertStatus = "open";
  feedback = [];
  pushAlert = null;
  setToken(null);
  window.location.hash = "";
  vi.stubGlobal("fetch", vi.fn(fakeFetch));
});

afterEach(() => {
  vi.unstubAllGlobals();
});

async function signIn() {
  render(<App />);
  fireEvent.change(await screen.findByLabelText("اسم المستخدم"), {
    target: { value: "staff1" },
  });
  fireEvent.change(screen.getByLabelText("كلمة المرور"), { target: { value: "correct horse" } });
  fireEvent.click(screen.getByRole("button", { name: "دخول" }));
  await screen.findByRole("heading", { level: 1, name: "نظرة عامة على القطيع" });
}

// ---------------------------------------------------------------- tests

describe("App", () => {
  it("shows the login page in Arabic, right to left, when signed out", async () => {
    render(<App />);
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("تسجيل الدخول");
    expect(document.documentElement.dir).toBe("rtl");
    expect(document.documentElement.lang).toBe("ar");
  });

  it("translates a wrong password error key", async () => {
    render(<App />);
    fireEvent.change(await screen.findByLabelText("اسم المستخدم"), {
      target: { value: "staff1" },
    });
    fireEvent.change(screen.getByLabelText("كلمة المرور"), { target: { value: "nope" } });
    fireEvent.click(screen.getByRole("button", { name: "دخول" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "اسم المستخدم أو كلمة المرور غير صحيحة.",
    );
  });

  it("signs in and shows the overview, banners and ranked attention list", async () => {
    await signIn();
    expect(await screen.findByText("بيانات محاكاة")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("cam1"); // open data gap
    const alertLink = await screen.findByRole("link", { name: /عرج محتمل/ });
    expect(alertLink).toHaveAttribute("href", "#/alerts/981");
    expect(screen.getByRole("link", { name: "البقرة 4127" })).toHaveAttribute(
      "href",
      "#/cows/4127",
    );
    // Later requests carry the session token.
    expect(calls.find((c) => c.path === "/herd/attention")?.auth).toBe("Bearer tok-1");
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
    expect(stream?.auth).toBe("Bearer tok-1");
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
