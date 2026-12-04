import { useIntl } from "react-intl";
import type { Locale } from "../i18n";

type Props = { locale: Locale; onChange: (next: Locale) => void };

export function LanguageSwitcher({ locale, onChange }: Props) {
  const intl = useIntl();
  const next: Locale = locale === "ar" ? "en" : "ar";
  return (
    <button
      type="button"
      className="lang-switch"
      lang={next}
      aria-label={intl.formatMessage({ id: "lang.switch.label" })}
      onClick={() => onChange(next)}
    >
      {intl.formatMessage({ id: "lang.switch" })}
    </button>
  );
}
