import { type FormEvent, useState } from "react";
import { FormattedMessage, useIntl } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { API_BASE, api, ApiError } from "../api";
import { TIME_ZONE, useLocalized, useT } from "../i18n";
import { cowHref, overviewHref } from "../route";
import { useLoad } from "../useLoad";

type Props = { alertId: number; refreshKey: number };

const FEEDBACK: Schemas["AlertFeedbackCreate"]["label"][] = [
  "confirmed",
  "false_alarm",
  "vet_called",
];

function useDateTime() {
  const intl = useIntl();
  return (iso: string) =>
    intl.formatDate(iso, { dateStyle: "medium", timeStyle: "short", timeZone: TIME_ZONE });
}

function ErrorText({ error }: { error: ApiError }) {
  const t = useT();
  return (
    <p role="alert" className="error">
      {t(error.key, error.params, "error.generic")}
    </p>
  );
}

const asApiError = (err: unknown) =>
  err instanceof ApiError ? err : new ApiError(0, "error.generic");

/** Alert evidence: what the rule saw, against this cow's own baseline. */
export function AlertPage({ alertId, refreshKey }: Props) {
  const t = useT();
  const localized = useLocalized();
  const dateTime = useDateTime();
  const [detail, reload] = useLoad(() => api.alert(alertId), `${alertId}:${refreshKey}`);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function act(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      reload();
    } catch (err) {
      setError(asApiError(err));
    } finally {
      setBusy(false);
    }
  }

  if (detail.state === "loading") {
    return (
      <main className="page">
        <p className="muted">
          <FormattedMessage id="common.loading" />
        </p>
      </main>
    );
  }
  if (detail.state === "error") {
    return (
      <main className="page">
        <a href={overviewHref} className="back">
          <FormattedMessage id="cow.back" />
        </a>
        <ErrorText error={detail.error} />
      </main>
    );
  }

  const a = detail.data;
  const closed = a.status === "resolved" || a.status === "false_alarm";
  return (
    <main className="page">
      <a href={a.cow_id ? cowHref(a.cow_id) : overviewHref} className="back">
        <FormattedMessage id={a.cow_id ? "alert.back_to_cow" : "cow.back"} />
      </a>
      <h1>{localized(a.title, `alert.type.${a.type}`)}</h1>

      <section className={`card alert-head sev-${a.severity}`} aria-label={t("alert.summary")}>
        <span className="badge">{t(`severity.${a.severity}`)}</span>
        <span className="badge">{t(`alert.status.${a.status}`)}</span>
        {a.cow_id && (
          <a href={cowHref(a.cow_id)}>
            <FormattedMessage
              id="overview.cow_label"
              values={{
                number: (
                  <bdi key="n" dir="ltr">
                    {a.cow_id}
                  </bdi>
                ),
              }}
            />
          </a>
        )}
        <span className="muted">
          <FormattedMessage id="alert.opened" />{" "}
          <time dateTime={a.opened_at}>{dateTime(a.opened_at)}</time>
        </span>
        <span className="muted">
          <FormattedMessage id="alert.rule" />{" "}
          <bdi dir="ltr">
            {a.rule_version}
            {a.model ? ` · ${a.model.name} ${a.model.version}` : ""}
          </bdi>
        </span>
        {a.source === "sim" && (
          <span className="badge sim">
            <FormattedMessage id="alert.source.sim" />
          </span>
        )}
      </section>

      {!closed && (
        <section className="card actions" aria-label={t("alert.actions")}>
          {a.status === "open" && (
            <button
              type="button"
              className="primary"
              disabled={busy}
              onClick={() => act(() => api.acknowledgeAlert(alertId))}
            >
              <FormattedMessage id="alert.acknowledge" />
            </button>
          )}
          {FEEDBACK.map((label) => (
            <button
              key={label}
              type="button"
              className="ghost dark"
              disabled={busy}
              onClick={() => act(() => api.alertFeedback(alertId, { label }))}
            >
              {t(`alert.feedback.${label}`)}
            </button>
          ))}
          {error && <ErrorText error={error} />}
        </section>
      )}

      <div className="columns">
        <Evidence detail={a} />
        <div>
          <Feedback items={a.feedback ?? []} />
          <AlertNotes detail={a} onAdded={reload} />
          <Clips clips={a.clips ?? []} />
        </div>
      </div>
    </main>
  );
}

function Evidence({ detail }: { detail: Schemas["AlertDetail"] }) {
  const t = useT();
  const intl = useIntl();
  const localized = useLocalized();
  const num = (v: number) => intl.formatNumber(v, { maximumFractionDigits: 1 });
  return (
    <section className="card" aria-labelledby="evidence-title">
      <h2 id="evidence-title">
        <FormattedMessage id="alert.evidence.title" />
      </h2>
      {detail.evidence.length === 0 ? (
        <p className="muted">
          <FormattedMessage id="alert.evidence.empty" />
        </p>
      ) : (
        <ul className="evidence">
          {detail.evidence.map((e, i) => (
            <li key={i}>
              <div className="evidence-head">
                <strong>{e.label ? localized(e.label) : t(`metric.${e.signal}`)}</strong>
                <span>
                  <FormattedMessage
                    id="alert.evidence.value"
                    values={{
                      value: num(e.value),
                      low: num(e.baseline_low),
                      high: num(e.baseline_high),
                    }}
                  />
                </span>
              </div>
              <BandBar value={e.value} low={e.baseline_low} high={e.baseline_high} />
              <span className="muted">
                {e.z !== undefined && (
                  <FormattedMessage id="alert.evidence.z" values={{ z: num(e.z) }} />
                )}
                {e.coverage !== undefined && (
                  <>
                    {" · "}
                    <FormattedMessage
                      id="alert.evidence.coverage"
                      values={{ pct: Math.round(e.coverage * 100) }}
                    />
                  </>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
      {(detail.record_context?.length ?? 0) > 0 && (
        <>
          <h3>
            <FormattedMessage id="alert.context.title" />
          </h3>
          <ul>
            {detail.record_context!.map((c, i) => (
              <li key={i}>{localized(c.label, "alert.context.item")}</li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

/** The cow's normal band (shaded) and today's value (marker). Logical insets, so RTL flips it. */
export function BandBar({ value, low, high }: { value: number; low: number; high: number }) {
  const min = Math.min(low, value);
  const max = Math.max(high, value);
  const pad = (max - min) * 0.15 || 1;
  const lo = min - pad;
  const span = max + pad - lo;
  const pct = (v: number) => `${(((v - lo) / span) * 100).toFixed(1)}%`;
  const outside = value < low || value > high;
  return (
    <div className="band" aria-hidden="true">
      <span
        className="band-range"
        style={{ insetInlineStart: pct(low), inlineSize: `calc(${pct(high)} - ${pct(low)})` }}
      />
      <span
        className={outside ? "band-value outside" : "band-value"}
        style={{ insetInlineStart: pct(value) }}
      />
    </div>
  );
}

function Feedback({ items }: { items: Schemas["AlertFeedback"][] }) {
  const t = useT();
  const dateTime = useDateTime();
  return (
    <section className="card" aria-labelledby="feedback-title">
      <h2 id="feedback-title">
        <FormattedMessage id="alert.feedback.title" />
      </h2>
      {items.length === 0 ? (
        <p className="muted">
          <FormattedMessage id="alert.feedback.empty" />
        </p>
      ) : (
        <ul className="notes">
          {items.map((f) => (
            <li key={f.id}>
              <strong>{t(`alert.feedback.${f.label}`)}</strong>{" "}
              <time className="muted" dateTime={f.created_at}>
                {dateTime(f.created_at)}
              </time>
              {f.comment && (
                <p dir="auto" className="note-body">
                  {f.comment}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function AlertNotes({ detail, onAdded }: { detail: Schemas["AlertDetail"]; onAdded: () => void }) {
  const intl = useIntl();
  const dateTime = useDateTime();
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const notes = detail.notes ?? [];

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!detail.cow_id || !body.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await api.createNote(detail.cow_id, {
        body: body.trim(),
        category: detail.type === "possible_heat" ? "reproduction" : "health",
        pinned: false,
        agent_visible: true,
        alert_id: detail.id,
        language: intl.locale.startsWith("ar") ? "ar" : "en",
      });
      setBody("");
      onAdded();
    } catch (err) {
      setError(asApiError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="alert-notes-title">
      <h2 id="alert-notes-title">
        <FormattedMessage id="cow.notes.title" />
      </h2>
      {detail.cow_id && (
        <form className="form" onSubmit={submit}>
          <label>
            <FormattedMessage id="alert.notes.add_label" />
            <textarea
              dir="auto"
              rows={2}
              required
              value={body}
              onChange={(e) => setBody(e.target.value)}
            />
          </label>
          <button type="submit" className="primary" disabled={busy}>
            <FormattedMessage id="cow.notes.add" />
          </button>
          {error && <ErrorText error={error} />}
        </form>
      )}
      {notes.length === 0 ? (
        <p className="muted">
          <FormattedMessage id="cow.notes.empty" />
        </p>
      ) : (
        <ul className="notes">
          {notes.map((n) => (
            <li key={n.id}>
              <p dir="auto" className="note-body">
                {n.body}
              </p>
              <time className="muted" dateTime={n.created_at}>
                {dateTime(n.created_at)}
              </time>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** The browser sends the session cookie with the request, so a plain video element works. */
function ClipPlayer({ clip, label }: { clip: Schemas["Clip"]; label: string }) {
  const t = useT();
  const [failed, setFailed] = useState(false);
  if (failed)
    return (
      <p role="alert" className="error">
        {t("alert.clips.failed")}
      </p>
    );
  return (
    <video
      controls
      preload="none"
      aria-label={label}
      src={`${API_BASE}/clips/${clip.id}/content`}
      onError={() => setFailed(true)}
      style={{ display: "block", width: "100%", maxWidth: "32rem" }}
    />
  );
}

function Clips({ clips }: { clips: Schemas["Clip"][] }) {
  const t = useT();
  const dateTime = useDateTime();
  return (
    <section className="card" aria-labelledby="clips-title">
      <h2 id="clips-title">
        <FormattedMessage id="alert.clips.title" />
      </h2>
      {clips.length === 0 ? (
        <p className="muted">
          <FormattedMessage id="alert.clips.empty" />
        </p>
      ) : (
        <ul className="notes">
          {clips.map((c) => (
            <li key={c.id}>
              <bdi dir="ltr">{c.cam_id}</bdi> ·{" "}
              <time dateTime={c.start_ts}>{dateTime(c.start_ts)}</time>
              <ClipPlayer
                clip={c}
                label={t("alert.clips.video", { cam: c.cam_id, time: dateTime(c.start_ts) })}
              />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
