import { useIntl } from "react-intl";
import { useAlarmPreference } from "../alarm";
import { Icon } from "./Icon";

/** Turns the urgent-alert sound on or off. The click is what lets the browser play sound. */
export function AlarmToggle() {
  const intl = useIntl();
  const { on, toggle } = useAlarmPreference();
  const label = intl.formatMessage({ id: on ? "alarm.mute" : "alarm.enable" });
  return (
    <button
      type="button"
      className="icon-btn"
      aria-pressed={on}
      aria-label={label}
      title={`${label}. ${intl.formatMessage({ id: "alarm.hint" })}`}
      onClick={toggle}
    >
      <Icon name="alert" size={20} />
    </button>
  );
}
