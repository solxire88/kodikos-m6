import { useState } from "react";
import { FormattedMessage } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { api } from "../api";
import { LivePlayer, polygon, ZONE_COLOURS } from "../components/LivePlayer";
import { useT } from "../i18n";
import { liveHref } from "../route";
import { useLoad } from "../useLoad";

type Props = { camId?: string };

const BOXES_KEY = "barn.live.boxes";

/** Cow outlines are off until the user turns them on; the choice is then remembered. */
function readBoxes(): boolean {
  try {
    return localStorage.getItem(BOXES_KEY) === "on";
  } catch {
    return false;
  }
}

function saveBoxes(on: boolean): void {
  try {
    localStorage.setItem(BOXES_KEY, on ? "on" : "off");
  } catch {
    // private mode or no storage: the choice lasts for this visit only
  }
}

/** Live view: pick a camera, watch it, and see the zones the detection rules use. */
export function LivePage({ camId }: Props) {
  const t = useT();
  const [cameras] = useLoad(() => api.cameras(), "cameras");
  const [zones] = useLoad(() => api.zones(), "zones");

  return (
    <main className="page">
      <h1>
        <FormattedMessage id="live.title" />
      </h1>
      {cameras.state === "loading" && (
        <p className="muted">
          <FormattedMessage id="common.loading" />
        </p>
      )}
      {cameras.state === "error" && (
        <p role="alert" className="error">
          {t(cameras.error.key, cameras.error.params, "error.generic")}
        </p>
      )}
      {cameras.state === "ready" && cameras.data.length === 0 && (
        <p className="muted">
          <FormattedMessage id="live.empty" />
        </p>
      )}
      {cameras.state === "ready" && cameras.data.length > 0 && (
        <LiveBody
          cameras={cameras.data}
          camId={camId}
          zones={zones.state === "ready" ? zones.data : []}
          zonesFailed={zones.state === "error"}
        />
      )}
    </main>
  );
}

type BodyProps = {
  cameras: Schemas["Camera"][];
  camId?: string;
  zones: Schemas["Zone"][];
  zonesFailed: boolean;
};

function LiveBody({ cameras, camId, zones, zonesFailed }: BodyProps) {
  const t = useT();
  const [showCows, setShowCows] = useState(readBoxes);
  const camera = cameras.find((c) => c.cam_id === camId) ?? cameras[0];
  const own = zones.filter((z) => z.cam_id === camera.cam_id);

  return (
    <div className="columns live-layout">
      <section className="card" aria-labelledby="live-video-title">
        <h2 id="live-video-title">
          <bdi>{camera.name}</bdi>{" "}
          <span className={`pill st-${camera.status ?? "unknown"}`}>
            {t(`live.status.${camera.status ?? "unknown"}`)}
          </span>
        </h2>
        <LivePlayer
          key={camera.live_stream}
          camId={camera.cam_id}
          stream={camera.live_stream}
          label={camera.name}
          zones={own}
          showZones={false}
          showCows={showCows}
        />
      </section>
      <div>
        {cameras.length > 1 && (
          <nav className="card" aria-label={t("live.cameras")}>
            <h2>
              <FormattedMessage id="live.cameras" />
            </h2>
            <ul className="plain">
              {cameras.map((c) => (
                <li key={c.cam_id}>
                  <a
                    href={liveHref(c.cam_id)}
                    aria-current={c.cam_id === camera.cam_id ? "page" : undefined}
                  >
                    <bdi>{c.name}</bdi>
                  </a>
                </li>
              ))}
            </ul>
          </nav>
        )}
        <section className="card" aria-labelledby="zones-title">
          <h2 id="zones-title">
            <FormattedMessage id="live.zones.title" />
          </h2>
          <label className="check">
            <input
              type="checkbox"
              checked={showCows}
              onChange={(e) => {
                setShowCows(e.target.checked);
                saveBoxes(e.target.checked);
              }}
            />
            <FormattedMessage id="live.detect.show" />
          </label>
          {zonesFailed && (
            <p role="alert" className="error">
              <FormattedMessage id="live.zones.error" />
            </p>
          )}
          {!zonesFailed && own.length === 0 && (
            <p className="muted">
              <FormattedMessage id="live.zones.none" />
            </p>
          )}
          <ul className="plain zone-list">
            {own.map((zone, i) => (
              <li key={zone.id}>
                <span
                  className="zone-badge static"
                  style={{ background: ZONE_COLOURS[i % ZONE_COLOURS.length] }}
                  aria-hidden="true"
                >
                  {i + 1}
                </span>{" "}
                <bdi dir="auto">{zone.name}</bdi>
                {zone.reader_id && (
                  <span className="muted">
                    {" · "}
                    <FormattedMessage
                      id="live.zones.reader"
                      values={{ reader: <bdi key="r">{zone.reader_id}</bdi> }}
                    />
                  </span>
                )}
                {polygon(zone.roi) === null && (
                  <span className="muted">
                    {" · "}
                    <FormattedMessage id="live.zones.invalid" />
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
