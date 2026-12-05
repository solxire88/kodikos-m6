import { useEffect, useRef, useState } from "react";

/** Honour "reduce motion": charts then show their final state at once. */
function reducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches
  );
}

/** A number that counts up from 0 when it first appears. */
export function CountUp({ value, ms = 900 }: { value: number; ms?: number }) {
  const [shown, setShown] = useState(reducedMotion() ? value : 0);
  const from = useRef(0);
  useEffect(() => {
    if (reducedMotion()) {
      setShown(value);
      return;
    }
    const start = performance.now();
    const origin = from.current;
    let raf = 0;
    const tick = (now: number) => {
      const p = Math.min(1, (now - start) / ms);
      const eased = 1 - Math.pow(1 - p, 3);
      setShown(Math.round(origin + (value - origin) * eased));
      if (p < 1) raf = requestAnimationFrame(tick);
      else from.current = value;
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, ms]);
  return <span dir="ltr">{shown}</span>;
}

type Pt = { x: number; y: number };

function linePath(pts: Pt[]): string {
  return pts.map((p, i) => `${i ? "L" : "M"}${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");
}

/** Tiny trend line for a stat card. */
export function Sparkline({ values, label }: { values: number[]; label: string }) {
  if (values.length < 2) return null;
  const w = 96;
  const h = 28;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const pts = values.map((v, i) => ({
    x: (i / (values.length - 1)) * w,
    y: h - 3 - ((v - min) / span) * (h - 6),
  }));
  return (
    <svg className="spark" viewBox={`0 0 ${w} ${h}`} role="img" aria-label={label}>
      <path className="spark-line draw" d={linePath(pts)} pathLength={1} />
    </svg>
  );
}

export type Slice = { key: string; label: string; value: number; className: string };

/** Donut with the total in the middle; slices sweep in. */
export function Donut({
  slices,
  centre,
  caption,
}: {
  slices: Slice[];
  centre: React.ReactNode;
  caption: string;
}) {
  const total = slices.reduce((n, s) => n + s.value, 0) || 1;
  const r = 52;
  const c = 2 * Math.PI * r;
  let offset = 0;
  return (
    <div className="donut">
      <svg viewBox="0 0 140 140" role="img" aria-label={caption}>
        <circle className="donut-track" cx="70" cy="70" r={r} />
        {slices.map((s, i) => {
          const len = (s.value / total) * c;
          const el = (
            <circle
              key={s.key}
              className={`donut-slice ${s.className}`}
              cx="70"
              cy="70"
              r={r}
              strokeDasharray={`${len} ${c - len}`}
              strokeDashoffset={-offset}
              style={{ animationDelay: `${i * 120}ms` }}
            />
          );
          offset += len;
          return el;
        })}
      </svg>
      <div className="donut-centre">{centre}</div>
    </div>
  );
}

/** Horizontal bars that grow in; `max` defaults to the largest value. */
export function Bars({
  rows,
  max,
}: {
  rows: { key: string; label: string; value: number; className?: string }[];
  max?: number;
}) {
  const top = max ?? Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul className="bars plain">
      {rows.map((r, i) => (
        <li key={r.key}>
          <span className="bar-label">{r.label}</span>
          <span className="bar-track">
            <span
              className={`bar-fill ${r.className ?? ""}`}
              style={{ inlineSize: `${(r.value / top) * 100}%`, animationDelay: `${i * 90}ms` }}
            />
          </span>
          <span className="bar-value" dir="ltr">
            {r.value}
          </span>
        </li>
      ))}
    </ul>
  );
}

export type TrendPoint = {
  label: string;
  value: number;
  low?: number | null;
  high?: number | null;
};

/** Line chart with the normal band behind it; the line draws itself. */
export function TrendChart({
  points,
  caption,
  unit,
}: {
  points: TrendPoint[];
  caption: string;
  unit?: string;
}) {
  if (points.length < 2) return null;
  const w = 560;
  const h = 200;
  const pad = { l: 36, r: 12, t: 12, b: 26 };
  const vals = points.flatMap((p) => [p.value, p.low ?? p.value, p.high ?? p.value]);
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  const margin = (hi - lo || 1) * 0.25; // room above and below the band
  const min = lo - margin;
  const max = hi + margin;
  const span = max - min || 1;
  const x = (i: number) => pad.l + (i / (points.length - 1)) * (w - pad.l - pad.r);
  const y = (v: number) => pad.t + (1 - (v - min) / span) * (h - pad.t - pad.b);
  const line = points.map((p, i) => ({ x: x(i), y: y(p.value) }));
  const band = points.filter((p) => p.low != null && p.high != null);
  const bandPath =
    band.length > 1
      ? `${points
          .map((p, i) =>
            p.high != null ? `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(p.high).toFixed(1)}` : "",
          )
          .join(" ")} ${[...points]
          .map((p, i) => ({ p, i }))
          .reverse()
          .map(({ p, i }) => (p.low != null ? `L${x(i).toFixed(1)} ${y(p.low).toFixed(1)}` : ""))
          .join(" ")} Z`
      : null;
  const ticks = [min, (min + max) / 2, max];
  return (
    <svg className="trend" viewBox={`0 0 ${w} ${h}`} role="img" aria-label={caption}>
      {ticks.map((t) => (
        <g key={t}>
          <line className="grid-line" x1={pad.l} x2={w - pad.r} y1={y(t)} y2={y(t)} />
          <text className="axis" x={pad.l - 6} y={y(t) + 4} textAnchor="end">
            {Math.round(t)}
            {unit ? "" : ""}
          </text>
        </g>
      ))}
      {bandPath && <path className="trend-band fade-in" d={bandPath} />}
      <path className="trend-line draw" d={linePath(line)} pathLength={1} />
      {line.map((p, i) => (
        <circle
          key={i}
          className="trend-dot fade-in"
          cx={p.x}
          cy={p.y}
          r="3.5"
          style={{ animationDelay: `${400 + i * 80}ms` }}
        />
      ))}
      {points.map((p, i) => (
        <text key={p.label} className="axis" x={x(i)} y={h - 8} textAnchor="middle">
          {p.label}
        </text>
      ))}
    </svg>
  );
}
