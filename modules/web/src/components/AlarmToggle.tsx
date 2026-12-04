import { FormattedMessage, useIntl } from "react-intl";
import { useAlarmPreference } from "../alarm";

/** Turns the urgent-alert sound on or off. The click is what lets the browser play sound. */
export function AlarmToggle() {
  const intl = useIntl();
  const { on, toggle } = useAlarmPreference();
  return (
    <button
      type="button"
      className="ghost"
      aria-pressed={on}
      title={intl.formatMessage({ id: "alarm.hint" })}
      onClick={toggle}
    >
      <FormattedMessage id={on ? "alarm.mute" : "alarm.enable"} />
    </button>
  );
}
