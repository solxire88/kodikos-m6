import { act, fireEvent, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createIntl, IntlProvider } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { alarmEnabled, playAlarm, shouldSound, useAlarmPreference } from "./alarm";
import { api, ApiError, send, setToken, setUnauthorizedHandler } from "./api";
import { App } from "./App";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { messages } from "./i18n";
import { useOnline } from "./pwa";

// ---------------------------------------------------------------- translation review

const en = messages.en;
const ar = messages.ar;

/** Names a message asks for: format it with none, and add each value the formatter reports missing. */
function placeholders(locale: "en" | "ar", id: string): { names: string[]; errors: unknown[] } {
  const names = new Set<string>();
  const errors: unknown[] = [];
  // Plural branches differ per language, so try several counts: all must be valid.
  for (const n of [0, 1, 2, 3, 11, 100]) {
    const values: Record<string, number> = {};
    for (;;) {
      const missing: string[] = [];
      const intl = createIntl({
        locale,
        messages: messages[locale],
        onError: (e) => {
          const name = /variable "([^"]+)" was not provided/.exec(String(e.message))?.[1];
          if (name) missing.push(name);
          else errors.push(e);
        },
      });
      intl.formatMessage({ id }, values);
      if (missing.length === 0) break;
      for (const name of missing) {
        values[name] = n;
        names.add(name);
      }
    }
  }
  return { names: [...names].sort(), errors };
}

describe("translations", () => {
  it("English and Arabic have exactly the same keys", () => {
    expect(Object.keys(ar).sort()).toEqual(Object.keys(en).sort());
  });

  it("every message is valid ICU in both languages and asks for the same values", () => {
    for (const id of Object.keys(en)) {
      const e = placeholders("en", id);
      const a = placeholders("ar", id);
      expect(e.errors, `en ${id}`).toEqual([]);
      expect(a.errors, `ar ${id}`).toEqual([]);
      expect(a.names, `placeholders of ${id}`).toEqual(e.names);
    }
  });

  it("Arabic plurals cover the six categories where a count is shown", () => {
    const intl = createIntl({ locale: "ar", messages: ar });
    const say = (count: number) =>
      intl.formatMessage({ id: "overview.attention.count" }, { count });
    expect(say(0)).toBe("لا توجد أبقار تحتاج إلى اهتمام");
    expect(say(1)).toBe("بقرة واحدة تحتاج إلى اهتمام");
    expect(say(2)).toBe("بقرتان تحتاجان إلى اهتمام");
    expect(say(5)).toBe("5 أبقار تحتاج إلى اهتمام");
    expect(say(11)).toBe("11 بقرة تحتاج إلى اهتمام");
  });

  // Words that are the same in both languages on purpose (symbols, codes, the other language's name).
  const SAME = new Set(["alert.evidence.z", "lang.switch", "common.kb"]);

  it("no Arabic message is left in English", () => {
    const letters = /[A-Za-z]{3,}/g;
    // Product and format names that stay Latin inside Arabic text.
    const allowed = new Set(["PDF", "JPEG", "PNG", "WebP", "RFID", "English"]);
    for (const [id, text] of Object.entries(ar)) {
      if (SAME.has(id)) continue;
      expect(text, `ar ${id} equals English`).not.toBe(en[id]);
      // Strip ICU syntax (plural keywords, placeholders) before looking for English words.
      const prose = text
        .replace(/\{[^{}]*,\s*plural,/g, "{")
        .replace(/\{\w+\}/g, "")
        .replace(/\b(zero|one|two|few|many|other)\b/g, "");
      const english = (prose.match(letters) ?? []).filter((w) => !allowed.has(w));
      expect(english, `Latin words in ar ${id}`).toEqual([]);
    }
  });

  it("uses one Arabic word for 'document' and 'shadow mode' everywhere", () => {
    const all = Object.values(ar).join("\n");
    expect(all).not.toContain("مستند");
    expect(ar["approvals.action.enable_shadow"]).toContain("وضع الظل");
  });
});

// ---------------------------------------------------------------- service worker

type Handler = (event: Record<string, unknown>) => void;

function runServiceWorker() {
  const handlers: Record<string, Handler> = {};
  const stores = new Map<string, Map<string, unknown>>();
  const calls = { fetched: [] as string[], skipWaiting: 0, claimed: 0 };
  const key = (r: unknown) => (typeof r === "string" ? r : (r as { url: string }).url);
  const cacheFor = (name: string) => {
    if (!stores.has(name)) stores.set(name, new Map());
    const store = stores.get(name)!;
    return {
      addAll: async (urls: string[]) => urls.forEach((u) => store.set(u, response())),
      put: async (r: unknown, res: unknown) => void store.set(key(r), res),
    };
  };
  const caches = {
    open: async (name: string) => cacheFor(name),
    keys: async () => [...stores.keys()],
    delete: async (name: string) => stores.delete(name),
    match: async (r: unknown) => {
      for (const store of stores.values()) if (store.has(key(r))) return store.get(key(r));
      return undefined;
    },
  };
  const state = { online: true };
  const fetchFn = async (r: unknown) => {
    calls.fetched.push(key(r));
    if (!state.online) throw new TypeError("offline");
    return response(key(r));
  };
  const self = {
    location: { origin: "http://localhost" },
    addEventListener: (type: string, fn: Handler) => void (handlers[type] = fn),
    skipWaiting: () => void calls.skipWaiting++,
    clients: { claim: async () => void calls.claimed++ },
  };
  const source = readFileSync(join(import.meta.dirname, "../public/sw.js"), "utf8");
  new Function("self", "caches", "fetch", source)(self, caches, fetchFn);

  async function dispatch(type: string, extra: Record<string, unknown> = {}) {
    let answer: Promise<unknown> | undefined;
    const waits: Promise<unknown>[] = [];
    handlers[type]({
      ...extra,
      respondWith: (p: Promise<unknown>) => void (answer = p),
      waitUntil: (p: Promise<unknown>) => void waits.push(p),
    });
    await Promise.all(waits);
    return answer ? await answer : undefined;
  }
  const request = (path: string, init: Record<string, unknown> = {}) => ({
    url: `http://localhost${path}`,
    method: "GET",
    mode: "cors",
    ...init,
  });
  return { dispatch, request, stores, calls, state };
}

function response(body = "") {
  return {
    ok: true,
    body,
    clone() {
      return this;
    },
  };
}

describe("service worker", () => {
  it("precaches the shell on install and takes over", async () => {
    const sw = runServiceWorker();
    await sw.dispatch("install");
    expect([...sw.stores.get("barn-shell-v1")!.keys()]).toEqual([
      "/",
      "/manifest.webmanifest",
      "/icons/icon.svg",
    ]);
    expect(sw.calls.skipWaiting).toBe(1);
  });

  it("drops caches of older versions on activate", async () => {
    const sw = runServiceWorker();
    sw.stores.set("barn-shell-v0", new Map());
    await sw.dispatch("install");
    await sw.dispatch("activate");
    expect([...sw.stores.keys()]).toEqual(["barn-shell-v1"]);
    expect(sw.calls.claimed).toBe(1);
  });

  it("never touches the API, live video, writes or other sites", async () => {
    const sw = runServiceWorker();
    for (const req of [
      sw.request("/api/v1/alerts/stream"),
      sw.request("/api/v1/herd/overview"),
      sw.request("/live/api/ws"),
      sw.request("/anything", { method: "POST" }),
      { url: "http://other.example/app.js", method: "GET", mode: "cors" },
    ]) {
      expect(await sw.dispatch("fetch", { request: req })).toBeUndefined();
    }
    expect(sw.calls.fetched).toEqual([]);
  });

  it("serves hashed assets from the cache after the first load", async () => {
    const sw = runServiceWorker();
    const req = sw.request("/assets/index-abc123.js");
    await sw.dispatch("fetch", { request: req });
    await sw.dispatch("fetch", { request: req });
    expect(sw.calls.fetched).toEqual([req.url]); // second time: no network
  });

  it("opens the app shell when offline, after one online visit", async () => {
    const sw = runServiceWorker();
    const nav = sw.request("/", { mode: "navigate" });
    await sw.dispatch("install");
    await sw.dispatch("fetch", { request: nav });
    sw.state.online = false;
    const offline = (await sw.dispatch("fetch", {
      request: sw.request("/", { mode: "navigate" }),
    })) as { ok: boolean };
    expect(offline.ok).toBe(true);
  });
});

// ---------------------------------------------------------------- offline banner and hook

function wrap(children: React.ReactNode, locale: "en" | "ar" = "en") {
  return (
    <IntlProvider locale={locale} messages={messages[locale]}>
      {children}
    </IntlProvider>
  );
}

describe("offline", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("useOnline follows the browser's online and offline events", () => {
    function Probe() {
      return <p>{useOnline() ? "online" : "offline"}</p>;
    }
    render(<Probe />);
    expect(screen.getByText("online")).toBeInTheDocument();
    act(() => {
      vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
      window.dispatchEvent(new Event("offline"));
    });
    expect(screen.getByText("offline")).toBeInTheDocument();
  });

  it("the app shows the offline banner in the user's language", async () => {
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () => new Response(JSON.stringify({ key: "error.auth.required" }), { status: 401 }),
      ),
    );
    render(<App />);
    expect(await screen.findByRole("status")).toHaveTextContent("أنت غير متصل بالإنترنت");
  });
});

// ---------------------------------------------------------------- audible alarm

function alertEvent(
  event: Schemas["AlertEvent"]["event"],
  severity: Schemas["Severity"],
): Schemas["AlertEvent"] {
  return {
    event,
    alert: {
      id: 1,
      site_id: "site-dev",
      type: "possible_lameness",
      severity,
      score: 0.9,
      status: "open",
      title: { key: "alert.lameness.title" },
      opened_at: "2026-12-04T10:00:00Z",
      rule_version: "r1",
      source: "sim",
    },
  };
}

describe("alarm", () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => vi.unstubAllGlobals());

  it("sounds only for a new urgent alert", () => {
    expect(shouldSound(alertEvent("created", "urgent"))).toBe(true);
    expect(shouldSound(alertEvent("updated", "urgent"))).toBe(false);
    expect(shouldSound(alertEvent("closed", "urgent"))).toBe(false);
    expect(shouldSound(alertEvent("created", "warn"))).toBe(false);
    expect(shouldSound(alertEvent("created", "watch"))).toBe(false);
  });

  it("plays three two-tone beeps with Web Audio, and says so when there is none", () => {
    const oscillators: { start: ReturnType<typeof vi.fn> }[] = [];
    class FakeAudio {
      currentTime = 0;
      destination = {};
      resume = vi.fn();
      createGain() {
        const node = { gain: { setValueAtTime: vi.fn() }, connect: (n: unknown) => n };
        return node;
      }
      createOscillator() {
        const osc = {
          frequency: { value: 0 },
          start: vi.fn(),
          stop: vi.fn(),
          connect: (n: unknown) => n,
        };
        oscillators.push(osc);
        return osc;
      }
    }
    vi.stubGlobal("AudioContext", FakeAudio);
    expect(playAlarm()).toBe(true);
    expect(oscillators).toHaveLength(6);
    expect(
      oscillators
        .slice(0, 2)
        .map((o) => (o as unknown as { frequency: { value: number } }).frequency.value),
    ).toEqual([880, 660]);
    vi.stubGlobal("AudioContext", undefined);
    vi.stubGlobal("webkitAudioContext", undefined);
    expect(playAlarm()).toBe(false);
  });

  it("the preference is off at first, is kept, and turning it on plays a test sound", () => {
    expect(alarmEnabled()).toBe(false);
    const played = vi.fn();
    class FakeAudio {
      currentTime = 0;
      destination = {};
      resume = vi.fn();
      createGain = () => ({ gain: { setValueAtTime: vi.fn() }, connect: (n: unknown) => n });
      createOscillator = () => (
        played(),
        { frequency: { value: 0 }, start: vi.fn(), stop: vi.fn(), connect: (n: unknown) => n }
      );
    }
    vi.stubGlobal("AudioContext", FakeAudio);
    function Probe() {
      const { on, toggle } = useAlarmPreference();
      return <button onClick={toggle}>{on ? "on" : "off"}</button>;
    }
    render(<Probe />);
    fireEvent.click(screen.getByRole("button", { name: "off" }));
    expect(screen.getByRole("button", { name: "on" })).toBeInTheDocument();
    expect(alarmEnabled()).toBe(true);
    expect(played).toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "on" }));
    expect(alarmEnabled()).toBe(false);
  });
});

// ---------------------------------------------------------------- request hardening

describe("requests", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    setUnauthorizedHandler(null);
    setToken(null);
  });

  it("gives up on a server that does not answer, with a translatable key", async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      "fetch",
      vi.fn(
        (_url: string, init: RequestInit) =>
          new Promise((_resolve, reject) => {
            init.signal?.addEventListener("abort", () =>
              reject(new DOMException("aborted", "AbortError")),
            );
          }),
      ),
    );
    const pending = api.herdOverview().catch((e: unknown) => e);
    await vi.advanceTimersByTimeAsync(20_001);
    const err = await pending;
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).key).toBe("error.timeout");
  });

  it("a request with its own signal (the alert stream) is not cut off by the timeout", async () => {
    vi.useFakeTimers();
    let sawSignal: AbortSignal | undefined;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, init: RequestInit) => {
        sawSignal = init.signal ?? undefined;
        return new Response("ok");
      }),
    );
    const own = new AbortController();
    await send("/alerts/stream", { signal: own.signal });
    expect(sawSignal).toBe(own.signal);
  });

  it("calls the unauthorized handler on 401 for signed-in requests, not for the login itself", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(JSON.stringify({ key: "error.auth.invalid_session" }), { status: 401 }),
      ),
    );
    await expect(api.herdOverview()).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledTimes(1);
    await expect(api.login({ username: "a", password: "b" })).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledTimes(1);
  });
});

// ---------------------------------------------------------------- error boundary

describe("ErrorBoundary", () => {
  it("shows a translated message and a reload button instead of a blank page", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    function Broken(): never {
      throw new Error("boom");
    }
    render(
      wrap(
        <ErrorBoundary>
          <Broken />
        </ErrorBoundary>,
        "ar",
      ),
    );
    expect(screen.getByRole("alert")).toHaveTextContent("تعطّلت هذه الصفحة");
    expect(screen.getByRole("button", { name: "إعادة التحميل" })).toBeInTheDocument();
  });

  it("renders its children when nothing fails", () => {
    render(
      wrap(
        <ErrorBoundary>
          <p>fine</p>
        </ErrorBoundary>,
      ),
    );
    expect(screen.getByText("fine")).toBeInTheDocument();
  });
});
