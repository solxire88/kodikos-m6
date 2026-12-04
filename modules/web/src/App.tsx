import { useEffect, useState } from "react";
import { FormattedMessage, IntlProvider } from "react-intl";
import { LanguageSwitcher } from "./components/LanguageSwitcher";
import { applyDocumentLocale, DEFAULT_LOCALE, type Locale, messages } from "./i18n";
import { Overview } from "./pages/Overview";

type Props = { initialLocale?: Locale; simulated?: boolean };

export function App({ initialLocale = DEFAULT_LOCALE, simulated = true }: Props) {
  const [locale, setLocale] = useState<Locale>(initialLocale);

  useEffect(() => {
    applyDocumentLocale(locale);
  }, [locale]);

  return (
    <IntlProvider locale={locale} messages={messages[locale]} defaultLocale="en">
      {simulated && (
        <div role="status" className="sim-banner">
          <FormattedMessage id="app.simulated_banner" />
        </div>
      )}
      <header className="topbar">
        <strong>
          <FormattedMessage id="app.title" />
        </strong>
        <LanguageSwitcher locale={locale} onChange={setLocale} />
      </header>
      <Overview />
    </IntlProvider>
  );
}
