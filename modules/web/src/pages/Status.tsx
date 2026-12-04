import { useEffect } from "react";
import { FormattedMessage, useIntl } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { api } from "../api";
import { TIME_ZONE, useLocalized, useT } from "../i18n";
import { useLoad } from "../useLoad";

type Props = { refreshKey: number };

const REFRESH_MS = 30_000;

/** What is running, what is quiet, and since when. Unknown is shown as unknown, never ok. */
export function StatusPage({ refreshKey }: Props) {
  const t = useT();
  const [status, reload] = useLoad(() => api.systemStatus(), `status:${refreshKey}`);

  useEffect(() => {
    const timer = setInterval(reload, REFRESH_MS);
    return () => clearInterval(timer);
  }, [reload]);

  return (
    <main className="page">
      <h1>
        <FormattedMessage id="status.title" />
      </h1>
      {status.state === "loading" && (
        <p className="muted">
          <FormattedMessage id="common.loading" />
        </p>
      )}
      {status.state === "error" && (
        <p role="alert" className="error">
          {t(status.error.key, status.error.params, "error.generic")}
        </p>
      )}
      {status.state === "ready" && <StatusBody status={status.data} />}
    </main>
  );
}

function StatusBody({ status }: { status: Schemas["SystemStatus"] }) {
  const t = useT();
  const intl = useIntl();
  const localized = useLocalized();
  const when = (iso: string) =>
    intl.formatDate(iso, { dateStyle: "short", timeStyle: "short", timeZone: TIME_ZONE });
  const gaps = status.active_gaps ?? [];

  return (
    <>
      <section className="stats" aria-label={t("status.summary")}>
        <div className={`stat health-${status.overall}`}>
          <span className="stat-value">{t(`health.${status.overall}`)}</span>
          <span className="muted">
            <FormattedMessage id="status.overall" />
          </span>
        </div>
        <div className="stat">
          <span className="stat-value">
            {t(status.simulated ? "status.simulated.yes" : "status.simulated.no")}
          </span>
          <span className="muted">
            <FormattedMessage id="status.simulated" />
          </span>
        </div>
        {status.disk_usage_pct != null && (
          <div className="stat">
            <span className="stat-value">
              {intl.formatNumber(status.disk_usage_pct / 100, { style: "percent" })}
            </span>
            <span className="muted">
              <FormattedMessage id="status.disk" />
            </span>
          </div>
        )}
      </section>

      <section className="card" aria-labelledby="components-title">
        <h2 id="components-title">
          <FormattedMessage id="status.components" />
        </h2>
        {status.components.length === 0 ? (
          <p className="muted">
            <FormattedMessage id="status.components.empty" />
          </p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th scope="col">
                  <FormattedMessage id="status.col.component" />
                </th>
                <th scope="col">
                  <FormattedMessage id="status.col.kind" />
                </th>
                <th scope="col">
                  <FormattedMessage id="status.col.status" />
                </th>
                <th scope="col">
                  <FormattedMessage id="status.col.last_seen" />
                </th>
                <th scope="col">
                  <FormattedMessage id="status.col.details" />
                </th>
              </tr>
            </thead>
            <tbody>
              {status.components.map((c) => (
                <tr key={`${c.kind}:${c.component}`}>
                  <td>
                    <bdi dir="ltr">{c.component}</bdi>
                  </td>
                  <td>{c.kind ? t(`status.kind.${c.kind}`) : "—"}</td>
                  <td>
                    <span className={`pill st-${c.status}`}>{t(`status.state.${c.status}`)}</span>
                  </td>
                  <td>
                    {c.last_seen ? <time dateTime={c.last_seen}>{when(c.last_seen)}</time> : "—"}
                  </td>
                  <td>
                    {c.message ? localized(c.message) : ""}
                    {c.battery_pct != null && (
                      <>
                        {c.message ? " · " : ""}
                        <FormattedMessage
                          id="status.battery"
                          values={{ pct: Math.round(c.battery_pct) }}
                        />
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="card" aria-labelledby="gaps-title">
        <h2 id="gaps-title">
          <FormattedMessage id="status.gaps" />
        </h2>
        {gaps.length === 0 ? (
          <p className="muted">
            <FormattedMessage id="status.gaps.empty" />
          </p>
        ) : (
          <ul className="notes">
            {gaps.map((g) => (
              <li key={g.id}>
                <FormattedMessage
                  id="gap.banner"
                  values={{
                    scope: (
                      <bdi key="s" dir="ltr">
                        {g.scope}
                      </bdi>
                    ),
                  }}
                />{" "}
                <span className="muted">
                  <FormattedMessage id="status.gap.since" />{" "}
                  <time dateTime={g.from}>{when(g.from)}</time>
                  {g.reason ? ` · ${localized(g.reason, "gap.reason.unknown")}` : ""}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
