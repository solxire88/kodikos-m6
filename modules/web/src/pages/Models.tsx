import { useState } from "react";
import { FormattedMessage } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { api } from "../api";
import { useT } from "../i18n";
import { useLoad } from "../useLoad";

type Model = Schemas["ModelInfo"];

/** Placeholder models are not shown: only the real detector and classifier. */
const HIDDEN_MODELS = new Set(["cow-behav", "mock-cow-behaviour"]);

/** The model registry, read only. Changing a model is a proposal that a person approves. */
export function ModelsPage() {
  const t = useT();
  const [list] = useLoad(() => api.models(), "models");

  return (
    <main className="page">
      <h1>
        <FormattedMessage id="models.title" />
      </h1>
      <p className="muted">
        <FormattedMessage id="models.intro" />
      </p>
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
      {list.state === "ready" && list.data.filter(visible).length === 0 && (
        <p className="muted">
          <FormattedMessage id="models.empty" />
        </p>
      )}
      {list.state === "ready" &&
        list.data
          .filter(visible)
          .map((m) => <ModelCard key={`${m.model.name}@${m.model.version}`} model={m} />)}
    </main>
  );
}

const visible = (m: Model) => !HIDDEN_MODELS.has(m.model.name);

function ModelCard({ model: m }: { model: Model }) {
  const t = useT();
  const [shown, setShown] = useState(false);
  return (
    <section className="card" aria-label={`${m.model.name} ${m.model.version}`}>
      <h2>
        <bdi dir="ltr">
          {m.model.name} {m.model.version}
        </bdi>{" "}
        <span className="muted">{t(`models.state.${m.state}`)}</span>
      </h2>
      <dl>
        <dt>
          <FormattedMessage id="models.capabilities" />
        </dt>
        <dd>
          <bdi dir="ltr">{m.capabilities.join(", ") || "-"}</bdi>
        </dd>
        <dt>
          <FormattedMessage id="models.signals" />
        </dt>
        <dd>
          <bdi dir="ltr">{(m.bound_signals ?? []).join(", ") || "-"}</bdi>
        </dd>
      </dl>
      <button type="button" className="ghost" onClick={() => setShown((v) => !v)}>
        <FormattedMessage id={shown ? "models.health.hide" : "models.health.show"} />
      </button>
      {shown && <Health model={m} />}
    </section>
  );
}

function Health({ model: m }: { model: Model }) {
  const t = useT();
  const [health] = useLoad(
    () => api.modelHealth(m.model.name, m.model.version),
    `${m.model.name}@${m.model.version}`,
  );
  if (health.state === "loading")
    return (
      <p className="muted">
        <FormattedMessage id="common.loading" />
      </p>
    );
  if (health.state === "error")
    return (
      <p role="alert" className="error">
        {t(health.error.key, health.error.params, "error.generic")}
      </p>
    );
  const counters = Object.entries(health.data.counters);
  return (
    <div>
      {health.data.watchdog && (
        <p>
          <FormattedMessage id="models.health.watchdog" />:{" "}
          {t(`models.watchdog.${health.data.watchdog}`)}
        </p>
      )}
      {counters.length === 0 ? (
        <p className="muted">
          <FormattedMessage id="models.health.none" />
        </p>
      ) : (
        <dl>
          {counters.map(([name, value]) => (
            <div key={name}>
              <dt>
                <bdi dir="ltr">{name}</bdi>
              </dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}
