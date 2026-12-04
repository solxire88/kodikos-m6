import { useCallback, useEffect, useState } from "react";
import { FormattedMessage, IntlProvider } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { api, ApiError, setToken } from "./api";
import { LanguageSwitcher } from "./components/LanguageSwitcher";
import { StatusBanners } from "./components/StatusBanners";
import {
  applyDocumentLocale,
  DEFAULT_LOCALE,
  intlLocale,
  isLocale,
  type Locale,
  messages,
  TIME_ZONE,
} from "./i18n";
import { CowPage } from "./pages/Cow";
import { Login } from "./pages/Login";
import { Overview } from "./pages/Overview";
import { overviewHref, useRoute } from "./route";

type Props = { initialLocale?: Locale };

/** `undefined` while the session is being checked, `null` when signed out. */
type UserState = Schemas["User"] | null | undefined;

export function App({ initialLocale = DEFAULT_LOCALE }: Props) {
  const [locale, setLocale] = useState<Locale>(initialLocale);
  const [user, setUser] = useState<UserState>(undefined);
  const [overview, setOverview] = useState<Schemas["HerdOverview"] | null>(null);
  const route = useRoute();

  useEffect(() => {
    applyDocumentLocale(locale);
  }, [locale]);

  const signedIn = useCallback((next: Schemas["User"]) => {
    setUser(next);
    if (isLocale(next.locale)) setLocale(next.locale);
  }, []);

  // Restore the session (cookie or stored token) once.
  useEffect(() => {
    api.me().then(signedIn, (err: unknown) => {
      if (err instanceof ApiError && err.status === 401) setToken(null);
      setUser(null);
    });
  }, [signedIn]);

  // Herd status drives the SIMULATED and data-gap banners on every page.
  useEffect(() => {
    if (!user) return;
    let live = true;
    api.herdOverview().then(
      (data) => live && setOverview(data),
      () => live && setOverview(null),
    );
    return () => {
      live = false;
    };
  }, [user, route]);

  function changeLocale(next: Locale) {
    setLocale(next);
    if (user) api.updateMe({ locale: next }).catch(() => undefined); // saved per user
  }

  function logout() {
    api.logout().catch(() => undefined);
    setToken(null);
    setUser(null);
    setOverview(null);
    window.location.hash = overviewHref;
  }

  return (
    <IntlProvider
      locale={intlLocale(locale)}
      messages={messages[locale]}
      defaultLocale="en"
      timeZone={TIME_ZONE}
    >
      <StatusBanners overview={overview} />
      <header className="topbar">
        <a href={overviewHref} className="brand">
          <FormattedMessage id="app.title" />
        </a>
        <div className="topbar-actions">
          {user && (
            <>
              <bdi className="who">{user.display_name || user.username}</bdi>
              <button type="button" className="ghost" onClick={logout}>
                <FormattedMessage id="auth.logout" />
              </button>
            </>
          )}
          <LanguageSwitcher locale={locale} onChange={changeLocale} />
        </div>
      </header>
      {user === undefined && (
        <main className="page">
          <p className="muted">
            <FormattedMessage id="common.loading" />
          </p>
        </main>
      )}
      {user === null && <Login onLogin={(session) => signedIn(session.user)} />}
      {user &&
        (route.name === "cow" ? (
          <CowPage key={route.cowId} cowId={route.cowId} />
        ) : (
          <Overview overview={overview} />
        ))}
    </IntlProvider>
  );
}
