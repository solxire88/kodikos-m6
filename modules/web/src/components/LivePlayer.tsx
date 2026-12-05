import { useEffect, useRef, useState } from "react";
import { FormattedMessage } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { type DetectionFrame, subscribeDetections } from "../detectionStream";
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

type Track = DetectionFrame["tracks"][number];

const STALE_AFTER_MS = 2_500;

/** Boxes come only from the cattle-detector pipeline (0.2.0 and newer); frames from any other
 * model, such as the first detector or a placeholder, are ignored. */
const BOX_MODEL = "yolo11n-cow-behaviour";
const BOX_MIN_VERSION = [0, 2, 0];

export function isBoxModel(model: { name: string; version: string } | undefined): boolean {
  if (!model || model.name !== BOX_MODEL) return false;
  const v = model.version.split(".").map((n) => Number.parseInt(n, 10) || 0);
  for (let i = 0; i < 3; i += 1) {
    if ((v[i] ?? 0) !== BOX_MIN_VERSION[i]) return (v[i] ?? 0) > BOX_MIN_VERSION[i];
  }
  return true;
}

/** The cows the model found in the latest frame; empty once frames stop coming. */
export function useDetections(camId: string, enabled: boolean): Track[] {
  const [tracks, setTracks] = useState<Track[]>([]);
  useEffect(() => {
    setTracks([]);
    if (!enabled) return;
    let stale: ReturnType<typeof setTimeout> | undefined;
    const stop = subscribeDetections(camId, (frame) => {
      if (!isBoxModel(frame.model)) return;
      setTracks(frame.tracks);
      clearTimeout(stale);
      stale = setTimeout(() => setTracks([]), STALE_AFTER_MS);
    });
    return () => {
      stop();
      clearTimeout(stale);
    };
  }, [camId, enabled]);
  return tracks;
}

/** What the cow is doing, in words: its behaviour if it has one, else a known posture. */
export function trackLabelKey(track: Track): string | null {
  if (track.behaviour.label !== "none") return `live.detect.behaviour.${track.behaviour.label}`;
  if (track.posture.label !== "unknown") return `live.detect.posture.${track.posture.label}`;
  return null;
}

/** A normalised [x1, y1, x2, y2] box as percentages of the frame, or null if it is not one. */
export function boxStyle(bbox: number[]) {
  if (bbox.length !== 4 || !bbox.every((v) => Number.isFinite(v) && v >= 0 && v <= 1)) return null;
  const [x1, y1, x2, y2] = bbox;
  if (x2 <= x1 || y2 <= y1) return null;
  const pct = (v: number) => `${Number((v * 100).toFixed(3))}%`;
  return { left: pct(x1), top: pct(y1), width: pct(x2 - x1), height: pct(y2 - y1) };
}

type Props = {
  camId: string;
  stream: string;
  label: string;
  zones: Zone[];
  showZones: boolean;
  showCows: boolean;
};

/**
 * One camera: live video when the browser can play it, otherwise a snapshot that refreshes
 * every second. The frame is forced left to right: zone polygons are image coordinates, so
 * they must not mirror when the page is right to left.
 */
export function LivePlayer({ camId, stream, label, zones, showZones, showCows }: Props) {
  const t = useT();
  const cows = useDetections(camId, showCows).flatMap((track) => {
    const style = boxStyle(track.bbox);
    return style ? [{ track, style }] : [];
  });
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
        {cows.map(({ track, style }) => {
          const key = trackLabelKey(track);
          return (
            <div key={track.track_id} className="cow-box" style={style} aria-hidden="true">
              {key && (
                <span className="cow-box-label">
                  <bdi dir="auto">{t(key)}</bdi>
                </span>
              )}
            </div>
          );
        })}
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
      {showCows && (
        <p className="live-count" role="status">
          <FormattedMessage id="live.detect.count" values={{ count: cows.length }} />
        </p>
      )}
    </div>
  );
}

export { ZONE_COLOURS };
