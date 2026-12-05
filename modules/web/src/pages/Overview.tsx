import { useState } from "react";
import { FormattedMessage, useIntl } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { api } from "../api";
import { Bars, CountUp, Donut, Sparkline, TrendChart } from "../components/charts";
import { DEMO, DEMO_ALERT_TREND } from "../demo";
import { TIME_ZONE, useLocalized, useT } from "../i18n";
import { alertHref, cowHref } from "../route";
import { useLoad } from "../useLoad";

type Props = { overview: Schemas["HerdOverview"] | null; refreshKey?: number };

const SEVERITIES = ["urgent", "warn", "watch"] as const;

/** Home screen: herd counts and the attention list ranked by detection (never by an agent). */
export function Overview({ overview, refreshKey = 0 }: Props) {
  const t = useT();
  const [attention] = useLoad(() => api.attention(20), `attention:${refreshKey}`);

  return (
    <main className="page">
      <h1>
        <FormattedMessage id="overview.title" />
      </h1>

      {overview && (
        <section className="stats" aria-label={t("overview.summary")}>
          <div className="stat">
            <span className="stat-value">
              <CountUp value={overview.cows_total} />
            </span>
            <span className="muted">
              <FormattedMessage id="overview.cows_total" />
            </span>
          </div>
          {SEVERITIES.map((s) => (
            <div key={s} className={`stat sev-${s}`}>
              <span className="stat-value">
                <CountUp value={overview.open_alerts[s] ?? 0} />
              </span>
              <span className="muted">{t(`severity.${s}`)}</span>
            </div>
          ))}
          <div className={`stat health-${overview.data_health}`}>
            <span className="stat-value">{t(`health.${overview.data_health}`)}</span>
            <span className="muted">
              <FormattedMessage id="overview.data_health" />
            </span>
          </div>
        </section>
      )}

      {overview && (
        <Analytics overview={overview} items={attention.state === "ready" ? attention.data : []} />
      )}

      <section aria-labelledby="attention-title" className="card">
        <h2 id="attention-title">
          <FormattedMessage id="overview.attention.title" />
        </h2>
        {attention.state === "loading" && (
          <p className="muted">
            <FormattedMessage id="common.loading" />
          </p>
        )}
        {attention.state === "error" && (
          <p role="alert" className="error">
            {t(attention.error.key, attention.error.params, "error.generic")}
          </p>
        )}
        {attention.state === "ready" && <AttentionList items={attention.data} />}
      </section>
    </main>
  );
}

const TREND_METRICS = ["feeding_min", "lying_min", "activity_index"] as const;
const SEVERITY_CLASS = { urgent: "is-urgent", warn: "is-warn", watch: "is-watch" } as const;

/** Charts for the herd: health mix, alerts by type, herd by status and a 7-day trend. */
function Analytics({
  overview,
  items,
}: {
  overview: Schemas["HerdOverview"];
  items: Schemas["AttentionItem"][];
}) {
  const t = useT();
  const intl = useIntl();
  const [metric, setMetric] = useState<(typeof TREND_METRICS)[number]>("feeding_min");
  const [seriesState] = useLoad(() => api.herdSeries(metric, 7), `series:${metric}`);
  const series =
    seriesState.state === "ready"
      ? { ...seriesState, data: { ...seriesState.data, points: seriesState.data.points ?? [] } }
      : seriesState;
  const [cows] = useLoad(() => api.cows(), "cows:overview");

  const open = overview.open_alerts;
  const flagged = (open.urgent ?? 0) + (open.warn ?? 0) + (open.watch ?? 0);
  const healthy = Math.max(0, overview.cows_total - flagged);
  const pct = overview.cows_total ? Math.round((healthy / overview.cows_total) * 100) : 100;

  const byType = new Map<string, number>();
  for (const it of items) byType.set(it.alert_type, (byType.get(it.alert_type) ?? 0) + 1);
  const typeRows = [...byType.entries()]
    .sort((a, b) => b[1] - a[1])
    .map(([type, value]) => ({
      key: type,
      label: t(`alert.type.${type}`, {}, "alert.type.system"),
      value,
    }));

  const statusCount = new Map<string, number>();
  if (cows.state === "ready")
    for (const c of cows.data) statusCount.set(c.status, (statusCount.get(c.status) ?? 0) + 1);
  const statusRows = [...statusCount.entries()].map(([status, value]) => ({
    key: status,
    label: t(`cow.status.${status}`),
    value,
  }));

  return (
    <div className="analytics" aria-label={t("analytics.title")}>
      <section className="card chart-card rise" style={{ animationDelay: "0ms" }}>
        <h2>
          <FormattedMessage id="analytics.health" />
        </h2>
        <Donut
          caption={t("analytics.health.caption", { pct })}
          slices={[
            { key: "ok", label: t("analytics.healthy"), value: healthy, className: "is-ok" },
            {
              key: "watch",
              label: t("severity.watch"),
              value: open.watch ?? 0,
              className: "is-watch",
            },
            { key: "warn", label: t("severity.warn"), value: open.warn ?? 0, className: "is-warn" },
            {
              key: "urgent",
              label: t("severity.urgent"),
              value: open.urgent ?? 0,
              className: "is-urgent",
            },
          ]}
          centre={
            <>
              <strong className="donut-pct">
                <CountUp value={pct} />%
              </strong>
              <span className="muted">{t("analytics.healthy")}</span>
            </>
          }
        />
        <ul className="legend plain">
          {(["urgent", "warn", "watch"] as const).map((sv) => (
            <li key={sv}>
              <i className={`dot ${SEVERITY_CLASS[sv]}`} aria-hidden="true" />
              {t(`severity.${sv}`)} <bdi dir="ltr">{open[sv] ?? 0}</bdi>
            </li>
          ))}
        </ul>
      </section>

      <section className="card chart-card rise" style={{ animationDelay: "90ms" }}>
        <h2>
          <FormattedMessage id="analytics.types" />
        </h2>
        {typeRows.length === 0 ? (
          <p className="muted">
            <FormattedMessage id="overview.attention.empty" />
          </p>
        ) : (
          <Bars rows={typeRows} />
        )}
        {DEMO && (
          <div className="trend-mini">
            <span className="muted">
              <FormattedMessage id="analytics.week" />
            </span>
            <Sparkline values={DEMO_ALERT_TREND} label={t("analytics.week")} />
          </div>
        )}
      </section>

      <section className="card chart-card rise" style={{ animationDelay: "180ms" }}>
        <h2>
          <FormattedMessage id="analytics.status" />
        </h2>
        {statusRows.length === 0 ? (
          <p className="muted">
            <FormattedMessage id="common.loading" />
          </p>
        ) : (
          <Bars rows={statusRows} max={overview.cows_total || undefined} />
        )}
      </section>

      <section className="card chart-card chart-wide rise" style={{ animationDelay: "270ms" }}>
        <div className="chart-head">
          <h2>
            <FormattedMessage id="analytics.trend" />
          </h2>
          <div className="seg" role="tablist" aria-label={t("analytics.trend")}>
            {TREND_METRICS.map((m) => (
              <button
                key={m}
                type="button"
                role="tab"
                aria-selected={metric === m}
                className={metric === m ? "on" : ""}
                onClick={() => setMetric(m)}
              >
                {t(`analytics.metric.${m}`)}
              </button>
            ))}
          </div>
        </div>
        {series.state === "ready" && series.data.points.length > 1 && (
          <>
            <TrendChart
              key={metric}
              caption={t("analytics.trend.caption", { metric: t(`analytics.metric.${metric}`) })}
              points={series.data.points.map((p) => ({
                label: intl.formatDate(p.ts, { weekday: "short", timeZone: TIME_ZONE }),
                value: p.value,
                low: p.baseline_low,
                high: p.baseline_high,
              }))}
            />
            <p className="muted chart-note">
              <FormattedMessage id="analytics.trend.note" />
            </p>
          </>
        )}
        {series.state === "loading" && (
          <p className="muted">
            <FormattedMessage id="common.loading" />
          </p>
        )}
        {(series.state === "error" ||
          (series.state === "ready" && series.data.points.length < 2)) && (
          <p className="muted">
            <FormattedMessage id="analytics.trend.none" />
          </p>
        )}
      </section>
    </div>
  );
}

const EXPLAINED = new Set([
  "possible_illness",
  "possible_lameness",
  "possible_heat",
  "calving_watch",
]);

/** Plain-words explanation and next steps for an alert. Guidance only: it always points to a vet. */
function AgentNote({ item }: { item: Schemas["AttentionItem"] }) {
  const t = useT();
  if (!EXPLAINED.has(item.alert_type)) return null;
  const base = `agent.advice.${item.alert_type}`;
  return (
    <aside className="agent-note" aria-label={t("agent.title")}>
      <h3>
        <FormattedMessage id="agent.title" />
      </h3>
      <p>
        <FormattedMessage
          id={`agent.explain.${item.alert_type}`}
          values={{
            cow: (
              <bdi key="c" dir="ltr">
                {item.cow_id}
              </bdi>
            ),
          }}
        />
      </p>
      <h4>
        <FormattedMessage id="agent.advice" />
      </h4>
      <ul>
        {[1, 2, 3].map((n) => (
          <li key={n}>{t(`${base}.${n}`)}</li>
        ))}
      </ul>
      <p className="agent-vet">
        <strong>
          <FormattedMessage id={item.severity === "urgent" ? "agent.vet_urgent" : "agent.vet"} />
        </strong>
        {item.severity === "urgent" && (
          <>
            {" "}
            <FormattedMessage id="agent.vet" />
          </>
        )}
      </p>
    </aside>
  );
}

function AttentionList({ items }: { items: Schemas["AttentionItem"][] }) {
  const intl = useIntl();
  const t = useT();
  const localized = useLocalized();

  if (items.length === 0) {
    return (
      <p className="muted">
        <FormattedMessage id="overview.attention.empty" />
      </p>
    );
  }
  const sorted = [...items].sort((a, b) => a.rank - b.rank);
  return (
    <>
      <p>
        <FormattedMessage id="overview.attention.count" values={{ count: items.length }} />
      </p>
      <ol className="attention">
        {sorted.map((item) => (
          <li key={item.alert_id} className={`attention-item sev-${item.severity}`}>
            <div className="attention-row">
              <span className="badge">{t(`severity.${item.severity}`)}</span>
              <a href={cowHref(item.cow_id)} className="cow-link">
                <FormattedMessage
                  id="overview.cow_label"
                  values={{
                    number: (
                      <bdi key="n" dir="ltr">
                        {item.cow_id}
                      </bdi>
                    ),
                  }}
                />
              </a>
              {item.cow_name && <bdi className="muted">{item.cow_name}</bdi>}
              <a href={alertHref(item.alert_id)}>
                {localized(item.title, `alert.type.${item.alert_type}`)}
              </a>
            </div>
            {(item.reasons?.length ?? 0) > 0 && (
              <ul className="reasons">
                {item.reasons!.map((r, i) => (
                  <li key={i}>{localized(r, "alert.reason.other")}</li>
                ))}
              </ul>
            )}
            <AgentNote item={item} />
            {item.opened_at && (
              <time className="muted" dateTime={item.opened_at}>
                {intl.formatDate(item.opened_at, {
                  dateStyle: "medium",
                  timeStyle: "short",
                  timeZone: TIME_ZONE,
                })}
              </time>
            )}
          </li>
        ))}
      </ol>
    </>
  );
}
