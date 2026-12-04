import { useState } from "react";
import { FormattedMessage, useIntl } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { api, ApiError } from "../api";
import { TIME_ZONE, useLocalized, useT } from "../i18n";
import { useLoad } from "../useLoad";

type Proposal = Schemas["Proposal"];
type Status = Schemas["ProposalStatus"];

const STATUSES: Status[] = ["proposed", "approved", "rejected", "applied", "failed"];

/** Approval queue: what the agents propose. Nothing changes until a person decides here. */
export function ApprovalsPage() {
  const t = useT();
  const [status, setStatus] = useState<Status>("proposed");
  const [list, reload] = useLoad(() => api.proposals(status), status);

  return (
    <main className="page">
      <h1>
        <FormattedMessage id="approvals.title" />
      </h1>
      <p className="muted">
        <FormattedMessage id="approvals.intro" />
      </p>
      <label className="check">
        <FormattedMessage id="approvals.filter" />{" "}
        <select value={status} onChange={(e) => setStatus(e.target.value as Status)}>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {t(`approvals.status.${s}`)}
            </option>
          ))}
        </select>
      </label>
      {list.state === "loading" && (
        <p className="muted">
          <FormattedMessage id="common.loading" />
        </p>
      )}
      {list.state === "error" && (
        <p role="alert" className="error">
          {t(list.error.key, list.error.params, "error.generic")}
        </p>
      )}
      {list.state === "ready" && list.data.length === 0 && (
        <p className="muted">
          <FormattedMessage id="approvals.empty" />
        </p>
      )}
      {list.state === "ready" &&
        list.data.map((p) => <ProposalCard key={p.id} proposal={p} onDecided={reload} />)}
    </main>
  );
}

function ProposalCard({ proposal: p, onDecided }: { proposal: Proposal; onDecided: () => void }) {
  const t = useT();
  const intl = useIntl();
  const localized = useLocalized();
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const when = (iso: string) =>
    intl.formatDate(iso, { dateStyle: "medium", timeStyle: "short", timeZone: TIME_ZONE });
  const titleId = `proposal-${p.id}`;

  async function decide(decision: "approve" | "reject") {
    setBusy(true);
    setError(null);
    try {
      await api.decideProposal(p.id, decision, comment.trim() || undefined);
      onDecided();
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, "error.generic"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card proposal" aria-labelledby={titleId}>
      <h2 id={titleId}>{localized(p.summary, "approvals.summary_unknown")}</h2>
      <p>
        <span className="badge">{t(`approvals.kind.${p.kind}`)}</span>{" "}
        <span className={`badge proposal-${p.status}`}>{t(`approvals.status.${p.status}`)}</span>{" "}
        {p.created_by_agent && (
          <span className="muted">{t(`approvals.agent.${p.created_by_agent}`)} · </span>
        )}
        <time className="muted" dateTime={p.created_at}>
          {when(p.created_at)}
        </time>
      </p>
      <Payload payload={p.payload} />
      <h3>
        <FormattedMessage id="approvals.evidence" />
      </h3>
      {p.evidence.length === 0 ? (
        <p className="muted">
          <FormattedMessage id="approvals.evidence_empty" />
        </p>
      ) : (
        <ul className="plain">
          {p.evidence.map((e, i) => (
            <li key={i}>
              <span className="badge">{t(`approvals.source.${e.type}`)}</span>{" "}
              <bdi dir="ltr">{e.id}</bdi>
            </li>
          ))}
        </ul>
      )}
      {p.status === "proposed" ? (
        <div className="form">
          <label>
            <FormattedMessage id="approvals.comment" />
            <textarea
              dir="auto"
              rows={2}
              maxLength={2000}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
            />
          </label>
          <div className="actions">
            <button
              type="button"
              className="primary"
              disabled={busy}
              onClick={() => decide("approve")}
            >
              <FormattedMessage id="approvals.approve" />
            </button>
            <button
              type="button"
              className="ghost dark"
              disabled={busy}
              onClick={() => decide("reject")}
            >
              <FormattedMessage id="approvals.reject" />
            </button>
          </div>
          {error && (
            <p role="alert" className="error">
              {t(error.key, error.params, "error.generic")}
            </p>
          )}
        </div>
      ) : (
        p.decided_at && (
          <p className="muted">
            <FormattedMessage id="approvals.decided" values={{ when: when(p.decided_at) }} />
          </p>
        )
      )}
    </section>
  );
}

/** Model actions show what would change. Other payloads are shown by the summary and evidence. */
function Payload({ payload }: { payload: Proposal["payload"] }) {
  const t = useT();
  const action = typeof payload?.action === "string" ? payload.action : null;
  const model = payload?.model as Schemas["ModelRef"] | undefined;
  if (!action || !model) return null;
  return (
    <dl className="facts">
      <dt>
        <FormattedMessage id="approvals.action" />
      </dt>
      <dd>{t(`approvals.action.${action}`)}</dd>
      <dt>
        <FormattedMessage id="approvals.model" />
      </dt>
      <dd>
        <bdi dir="ltr">
          {model.name} {model.version}
        </bdi>
      </dd>
    </dl>
  );
}
