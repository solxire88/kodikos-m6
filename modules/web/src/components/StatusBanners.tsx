import { FormattedMessage } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { useLocalized } from "../i18n";
import { statusHref } from "../route";

type Props = { overview: Schemas["HerdOverview"] | null };

/** SIMULATED banner and open data gaps: staff must know when the data cannot be trusted. */
export function StatusBanners({ overview }: Props) {
  const localized = useLocalized();
  if (!overview) return null;
  const gaps = (overview.active_gaps ?? []).filter((gap) => !gap.to);
  return (
    <>
      {overview.simulated && (
        <div role="status" className="sim-banner">
          <FormattedMessage id="app.simulated_banner" />
        </div>
      )}
      {overview.data_health !== "ok" && (
        <div role="status" className={`health-banner health-${overview.data_health}`}>
          <FormattedMessage id={`health.banner.${overview.data_health}`} />{" "}
          <a href={statusHref}>
            <FormattedMessage id="health.banner.link" />
          </a>
        </div>
      )}
      {gaps.length > 0 && (
        <div role="alert" className="gap-banner">
          <ul>
            {gaps.map((gap) => (
              <li key={gap.id}>
                <FormattedMessage
                  id="gap.banner"
                  values={{
                    scope: (
                      <bdi key="s" dir="ltr">
                        {gap.scope}
                      </bdi>
                    ),
                  }}
                />
                {gap.reason && <> · {localized(gap.reason, "gap.reason.unknown")}</>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}
