import { useEffect, useRef, useState } from "react";
import { FormattedMessage } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { connectLive, type LiveState, snapshotUrl } from "../liveStream";
import { useT } from "../i18n";

type Zone = Schemas["Zone"];
type Point = [number, number];

const SNAPSHOT_EVERY_MS = 1_000;
const ZONE_COLOURS = ["#1f78b4", "#e6850e", "#8e44ad", "#c0392b", "#16a085", "#7f8c8d"];

/** A usable polygon: at least three points, every coordinate inside the image (0 to 1). */
export function polygon(roi: number[][]): Point[] | null {
  const points = roi.filter(
    (p): p is Point => p.length === 2 && p.every((v) => Number.isFinite(v) && v >= 0 && v <= 1),
  );
  return points.length >= 3 && points.length === roi.length ? points : null;
}

export function centroid(points: Point[]): Point {
  const n = points.length;
  return [points.reduce((s, p) => s + p[0], 0) / n, points.reduce((s, p) => s + p[1], 0) / n];
}

type Props = { stream: string; label: string; zones: Zone[]; showZones: boolean };

/**
 * One camera: live video when the browser can play it, otherwise a snapshot that refreshes
 * every second. The frame is forced left to right: zone polygons are image coordinates, so
 * they must not mirror when the page is right to left.
 */
export function LivePlayer({ stream, label, zones, showZones }: Props) {
  const t = useT();
  const video = useRef<HTMLVideoElement>(null);
  const [state, setState] = useState<LiveState>("connecting");
  const [tick, setTick] = useState(0);
  const [imageFailed, setImageFailed] = useState(false);

  useEffect(() => {
    setState("connecting");
    setImageFailed(false);
    if (!video.current) return;
    return connectLive(video.current, stream, setState);
  }, [stream]);

  useEffect(() => {
    if (state !== "snapshot") return;
    const timer = setInterval(() => setTick((n) => n + 1), SNAPSHOT_EVERY_MS);
    return () => clearInterval(timer);
  }, [state]);

  const shapes = zones.flatMap((zone, i) => {
    const points = polygon(zone.roi);
    return points
      ? [{ zone, points, n: i + 1, colour: ZONE_COLOURS[i % ZONE_COLOURS.length] }]
      : [];
  });

  return (
    <div>
      <div className="live-frame" dir="ltr" data-state={state}>
        <video
          ref={video}
          muted
          playsInline
          autoPlay
          aria-label={t("live.video_label", { camera: label })}
          hidden={state === "snapshot"}
        />
        {state === "snapshot" && !imageFailed && (
          <img
            src={snapshotUrl(stream, tick)}
            alt={t("live.video_label", { camera: label })}
            onError={() => setImageFailed(true)}
            onLoad={() => setImageFailed(false)}
          />
        )}
        {state === "snapshot" && imageFailed && (
          <p className="live-offline" role="status">
            <FormattedMessage id="live.offline" />
          </p>
        )}
        {showZones && shapes.length > 0 && (
          <>
            <svg
              className="zone-overlay"
              viewBox="0 0 1 1"
              preserveAspectRatio="none"
              aria-hidden="true"
            >
              {shapes.map(({ zone, points, colour }) => (
                <polygon
                  key={zone.id}
                  points={points.map((p) => p.join(",")).join(" ")}
                  fill={colour}
                  fillOpacity="0.18"
                  stroke={colour}
                  strokeWidth="2"
                  vectorEffect="non-scaling-stroke"
                />
              ))}
            </svg>
            {shapes.map(({ zone, points, n, colour }) => {
              const [x, y] = centroid(points);
              return (
                <span
                  key={zone.id}
                  className="zone-badge"
                  style={{ left: `${x * 100}%`, top: `${y * 100}%`, background: colour }}
                  aria-hidden="true"
                >
                  {n}
                </span>
              );
            })}
          </>
        )}
      </div>
      <p className={`live-state live-state-${state}`} role="status">
        <FormattedMessage id={`live.state.${state}`} />
      </p>
    </div>
  );
}

export { ZONE_COLOURS };
