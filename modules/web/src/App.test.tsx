import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { Schemas } from "@barn/contracts";
import attentionItem from "../fixtures/attention-item.json";
import { setToken } from "./api";
import { App } from "./App";
import { messages } from "./i18n";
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
    const link = await screen.findByRole("link", { name: /عرج محتمل/ });
    expect(link).toHaveAttribute("href", "#/cows/4127");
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

describe("parseHash", () => {
  it.each([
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
