import { FormattedMessage } from "react-intl";

/** Placeholder home screen. The real attention list comes from GET /herd/attention. */
export function Overview() {
  return (
    <main className="page">
      <h1>
        <FormattedMessage id="overview.title" />
      </h1>
      <section aria-labelledby="attention-title" className="card">
        <h2 id="attention-title">
          <FormattedMessage id="overview.attention.title" />
        </h2>
        <p>
          <FormattedMessage id="overview.attention.count" values={{ count: 0 }} />
        </p>
        <p className="muted">
          {/* Cow numbers stay LTR inside RTL text (bidi isolation). */}
          <FormattedMessage
            id="overview.cow_label"
            values={{
              number: (
                <bdi key="cow-number" dir="ltr">
                  4127
                </bdi>
              ),
            }}
          />
        </p>
      </section>
    </main>
  );
}
