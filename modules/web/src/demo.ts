/**
 * Demo fill. When `VITE_DEMO_DATA=true`, a screen whose API call returns nothing (or fails) shows
 * this sample herd instead of an empty page, so the product can be shown before the backend holds
 * data. It never replaces real data: `orDemo` in api.ts uses it only for empty or failed reads.
 * Off by default (tests and real deployments see exactly what the API returns).
 */
import type { Schemas } from "@barn/contracts";

export const DEMO = import.meta.env.VITE_DEMO_DATA === "true";

const MIN = 60_000;
const HOUR = 60 * MIN;
const DAY = 24 * HOUR;
const ago = (ms: number) => new Date(Date.now() - ms).toISOString();

const NAMES = [
  "Rosie",
  "Daisy",
  "Luna",
  "Bella",
  "Nora",
  "Hana",
  "Molly",
  "Lola",
  "Stella",
  "Maya",
  "Zaina",
  "Salma",
];

type Watch = {
  cow: string;
  name: string;
  id: number;
  severity: "urgent" | "warn" | "watch";
  type: string;
  title: string;
  reasons: { key: string; params: Record<string, unknown> }[];
  signal: { signal: string; value: number; low: number; high: number; z: number };
  openedAgo: number;
};

const WATCH: Watch[] = [
  {
    cow: "4109",
    name: "Rosie",
    id: 981,
    severity: "urgent",
    type: "possible_illness",
    title: "alert.illness.title",
    reasons: [
      { key: "alert.reason.body_temp_c_up", params: { hours: 12, z: 3.1 } },
      { key: "alert.reason.feeding_min_down", params: { hours: 24, z: -2.6 } },
    ],
    signal: { signal: "body_temp_c", value: 39.8, low: 38.4, high: 39.1, z: 3.1 },
    openedAgo: 70 * MIN,
  },
  {
    cow: "4127",
    name: "Daisy",
    id: 982,
    severity: "warn",
    type: "possible_lameness",
    title: "alert.lameness.title",
    reasons: [
      { key: "alert.reason.lying_min_up", params: { hours: 24, z: 2.8 } },
      { key: "alert.reason.activity_index_down", params: { hours: 24, z: -2.2 } },
    ],
    signal: { signal: "lying_min", value: 820, low: 600, high: 720, z: 2.8 },
    openedAgo: 3 * HOUR,
  },
  {
    cow: "4112",
    name: "Luna",
    id: 983,
    severity: "warn",
    type: "possible_heat",
    title: "alert.heat.title",
    reasons: [
      { key: "alert.reason.mounting_seen", params: { hours: 6 } },
      { key: "alert.reason.activity_index_up", params: { hours: 12, z: 2.9 } },
    ],
    signal: { signal: "activity_index", value: 148, low: 80, high: 118, z: 2.9 },
    openedAgo: 5 * HOUR,
  },
  {
    cow: "4083",
    name: "Bella",
    id: 984,
    severity: "watch",
    type: "calving_watch",
    title: "alert.calving.title",
    reasons: [{ key: "alert.reason.lying_min_up", params: { hours: 12, z: 2.1 } }],
    signal: { signal: "lying_min", value: 410, low: 250, high: 360, z: 2.1 },
    openedAgo: 9 * HOUR,
  },
  {
    cow: "4151",
    name: "Nora",
    id: 985,
    severity: "watch",
    type: "possible_lameness",
    title: "alert.lameness.title",
    reasons: [{ key: "alert.reason.activity_index_down", params: { hours: 24, z: -2.0 } }],
    signal: { signal: "activity_index", value: 61, low: 78, high: 112, z: -2.0 },
    openedAgo: 14 * HOUR,
  },
  {
    cow: "4120",
    name: "Hana",
    id: 986,
    severity: "watch",
    type: "possible_illness",
    title: "alert.illness.title",
    reasons: [{ key: "alert.reason.rumination_min_down", params: { hours: 24, z: -2.3 } }],
    signal: { signal: "rumination_min", value: 355, low: 430, high: 520, z: -2.3 },
    openedAgo: 20 * HOUR,
  },
];

const SITE = "site-dev";

/** Real overview with the sample alert counts filled in when it has no open alert. */
export function withDemoAlerts(real: Schemas["HerdOverview"]): Schemas["HerdOverview"] {
  const none = Object.values(real.open_alerts).every((n) => !n);
  return none ? { ...real, open_alerts: demoOverview().open_alerts } : real;
}

export function demoOverview(): Schemas["HerdOverview"] {
  const open = { urgent: 0, warn: 0, watch: 0 };
  for (const w of WATCH) open[w.severity] += 1;
  return {
    site_id: SITE,
    cows_total: 40,
    open_alerts: open,
    data_health: "ok",
    simulated: false,
    active_gaps: [],
  };
}

export function demoAttention(): Schemas["AttentionItem"][] {
  return WATCH.map((w, i) => ({
    rank: i + 1,
    cow_id: w.cow,
    cow_name: w.name,
    alert_id: w.id,
    alert_type: w.type,
    severity: w.severity,
    score: Math.abs(w.signal.z),
    title: { key: w.title, params: { cow: w.cow } },
    reasons: w.reasons,
    opened_at: ago(w.openedAgo),
    source: "real",
  })) as Schemas["AttentionItem"][];
}

export function demoAlert(alertId: number): Schemas["AlertDetail"] {
  const w = WATCH.find((x) => x.id === alertId) ?? WATCH[1];
  return {
    id: w.id,
    site_id: SITE,
    cow_id: w.cow,
    type: w.type,
    severity: w.severity,
    score: Math.abs(w.signal.z),
    status: "open",
    title: { key: w.title, params: { cow: w.cow } },
    opened_at: ago(w.openedAgo),
    rule_version: `${w.type.replace("possible_", "").replace("_watch", "")}-v1`,
    source: "real",
    evidence: [
      {
        signal: w.signal.signal,
        value: w.signal.value,
        baseline_low: w.signal.low,
        baseline_high: w.signal.high,
        z: w.signal.z,
      },
    ],
    clips: [],
    notes: [],
    feedback: [],
  } as Schemas["AlertDetail"];
}

export function demoCow(cowId: string): Schemas["Cow"] {
  const n = Number.parseInt(cowId, 10) || 4100;
  const watched = WATCH.find((w) => w.cow === cowId);
  return {
    cow_id: cowId,
    site_id: SITE,
    farm_number: cowId,
    name: watched?.name ?? NAMES[n % NAMES.length],
    status: n % 9 === 0 ? "dry" : "lactating",
    group: n % 2 === 0 ? "A" : "B",
    breed: "Holstein",
    birth_date: `${2019 + (n % 4)}-0${1 + (n % 9)}-1${n % 9}`,
    parity: 1 + (n % 4),
    days_in_milk: 40 + ((n * 7) % 210),
    repro_status: n % 3 === 0 ? "pregnant" : n % 3 === 1 ? "inseminated" : "open",
    created_at: "2025-02-01T00:00:00Z",
  } as Schemas["Cow"];
}

export function demoTimeline(cowId: string): Schemas["TimelineEntry"][] {
  const w = WATCH.find((x) => x.cow === cowId);
  const entries: Schemas["TimelineEntry"][] = [
    {
      ts: ago(34 * DAY),
      kind: "record_event",
      title: { key: "timeline.event.vaccination" },
      ref: { type: "event", id: "repro_event:11" },
    },
    {
      ts: ago(62 * DAY),
      kind: "record_event",
      title: { key: "timeline.event.insemination" },
      ref: { type: "event", id: "repro_event:8" },
    },
    {
      ts: ago(118 * DAY),
      kind: "record_event",
      title: { key: "timeline.event.hoof_trim" },
      ref: { type: "event", id: "repro_event:5" },
    },
  ];
  if (w) {
    entries.unshift({
      ts: ago(w.openedAgo),
      kind: "alert",
      title: { key: w.title, params: { cow: w.cow } },
      ref: { type: "alert", id: String(w.id) },
    });
  }
  return entries;
}

export function demoNotes(cowId: string): Schemas["Note"][] {
  return [
    {
      id: Number(cowId) * 10 + 1,
      cow_id: cowId,
      author_id: 1,
      created_at: ago(9 * DAY),
      body: "Hoof trimmed on the left hind. Slight swelling, no heat in the joint.",
      language: "en",
      category: "health",
      pinned: false,
      agent_visible: true,
    },
    {
      id: Number(cowId) * 10 + 2,
      cow_id: cowId,
      author_id: 1,
      created_at: ago(26 * DAY),
      body: "Moved to group A after the dry period. Eating well at the feed fence.",
      language: "en",
      category: "management",
      pinned: true,
      agent_visible: true,
    },
  ] as Schemas["Note"][];
}

export function demoDocuments(cowId: string): Schemas["Document"][] {
  return [
    {
      id: Number(cowId) * 10 + 3,
      cow_id: cowId,
      uploaded_at: ago(40 * DAY),
      filename: "vet-report-2026-10.pdf",
      mime_type: "application/pdf",
      size_bytes: 184_320,
      sha256: "0".repeat(64),
      category: "vet_report",
      agent_visible: true,
      extraction_status: "done",
    },
  ] as Schemas["Document"][];
}

export function demoStatus(): Schemas["SystemStatus"] {
  const seen = (min: number) => ago(min * MIN);
  return {
    site_id: SITE,
    overall: "ok",
    simulated: false,
    disk_usage_pct: 38.4,
    components: [
      { component: "ingest", kind: "service", status: "ok", last_seen: seen(0) },
      { component: "detection", kind: "service", status: "ok", last_seen: seen(0) },
      { component: "orchestrator", kind: "service", status: "ok", last_seen: seen(1) },
      { component: "vision-cam1", kind: "service", status: "ok", last_seen: seen(0) },
      { component: "cam1", kind: "camera", status: "ok", last_seen: seen(0) },
      { component: "reader-feed-1", kind: "reader", status: "ok", last_seen: seen(2) },
      { component: "reader-gate-1", kind: "reader", status: "ok", last_seen: seen(3) },
    ],
    active_gaps: [],
  } as Schemas["SystemStatus"];
}

export function demoModels(): Schemas["ModelInfo"][] {
  return [
    {
      model: { name: "cow-detector-yolo11n", version: "0.1.0" },
      state: "shadow",
      capabilities: ["detection"],
      licence: "AGPL-3.0-only",
    },
    {
      model: { name: "cow-behaviour-yolo11n-cls", version: "0.1.0" },
      state: "shadow",
      capabilities: ["posture", "behaviour.eating", "behaviour.drinking", "behaviour.walking"],
      licence: "AGPL-3.0-only",
    },
  ] as Schemas["ModelInfo"][];
}

export function demoModelHealth(name: string, version: string): Schemas["ModelHealth"] {
  return {
    model: { name, version },
    counters: { frames: 86_412, detections: 241_903, errors: 3, p50_ms: 38, p95_ms: 71 },
    watchdog: "ok",
  } as Schemas["ModelHealth"];
}

export function demoCameras(): Schemas["Camera"][] {
  return [{ cam_id: "cam1", name: "Feed alley", live_stream: "cam1", status: "ok" }];
}

export function demoZones(): Schemas["Zone"][] {
  const box = (x1: number, y1: number, x2: number, y2: number) => [
    [x1, y1],
    [x2, y1],
    [x2, y2],
    [x1, y2],
  ];
  return [
    {
      id: 1,
      name: "Feed fence",
      cam_id: "cam1",
      roi: box(0.04, 0.08, 0.96, 0.34),
      reader_id: "reader-feed-1",
    },
    { id: 2, name: "Lying area", cam_id: "cam1", roi: box(0.04, 0.4, 0.62, 0.96), reader_id: null },
    { id: 3, name: "Water trough", cam_id: "cam1", roi: box(0.7, 0.4, 0.96, 0.7), reader_id: null },
  ] as Schemas["Zone"][];
}

export function demoProposals(): Schemas["Proposal"][] {
  return [
    {
      id: 21,
      kind: "model_action",
      status: "proposed",
      created_at: ago(2 * HOUR),
      created_by_agent: "model_ops",
      summary: { key: "proposal.model.promote" },
      payload: { action: "promote", model: { name: "lightgbm-labels", version: "0.3.0" } },
      evidence: [{ type: "comparison", id: "cmp-labels-14d" }],
    },
  ] as Schemas["Proposal"][];
}

/** Seven daily herd points with the normal band, for the overview trend chart. */
export function demoHerdSeries(metric: string): Schemas["Series"] {
  const base: Record<
    string,
    { v: number; swing: number; low: number; high: number; unit: string }
  > = {
    feeding_min: { v: 292, swing: 14, low: 270, high: 320, unit: "min" },
    lying_min: { v: 705, swing: 22, low: 650, high: 760, unit: "min" },
    activity_index: { v: 97, swing: 8, low: 82, high: 112, unit: "index" },
  };
  const b = base[metric] ?? base.feeding_min;
  const wave = [0.2, -0.6, 0.5, 0.9, -0.3, -0.9, 0.4];
  return {
    metric,
    bucket: "1d",
    unit: b.unit,
    points: wave.map((w, i) => ({
      ts: ago((6 - i) * DAY),
      value: Math.round((b.v + w * b.swing) * 10) / 10,
      baseline_low: b.low,
      baseline_high: b.high,
      coverage: 1,
    })),
    source: "real",
  } as Schemas["Series"];
}

/** Daily open-alert counts for the last seven days (sample). */
export const DEMO_ALERT_TREND = [2, 3, 1, 4, 3, 5, 6];
