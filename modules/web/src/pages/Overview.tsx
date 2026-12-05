import { FormattedMessage, useIntl } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { api } from "../api";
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
            <span className="stat-value">{overview.cows_total}</span>
            <span className="muted">
              <FormattedMessage id="overview.cows_total" />
            </span>
          </div>
          {SEVERITIES.map((s) => (
            <div key={s} className={`stat sev-${s}`}>
              <span className="stat-value">{overview.open_alerts[s] ?? 0}</span>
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
