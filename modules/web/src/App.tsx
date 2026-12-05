import { useCallback, useEffect, useRef, useState } from "react";
import { FormattedMessage, IntlProvider } from "react-intl";
import type { Schemas } from "@barn/contracts";
import { subscribeAlerts } from "./alertStream";
import { alarmEnabled, playAlarm, shouldSound } from "./alarm";
import { api, ApiError, setToken, setUnauthorizedHandler } from "./api";
import { AlarmToggle } from "./components/AlarmToggle";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Icon } from "./components/Icon";
import { LanguageSwitcher } from "./components/LanguageSwitcher";
import { Logo } from "./components/Logo";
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
import { AlertPage } from "./pages/Alert";
import { ApprovalsPage } from "./pages/Approvals";
import { HerdPage } from "./pages/Herd";
import { CowPage } from "./pages/Cow";
import { LivePage } from "./pages/Live";
import { Overview } from "./pages/Overview";
import { ModelsPage } from "./pages/Models";
import { StatusPage } from "./pages/Status";
import { useOnline } from "./pwa";
import {
  approvalsHref,
  herdHref,
  liveHref,
  modelsHref,
  overviewHref,
  statusHref,
  useRoute,
} from "./route";

type Props = { initialLocale?: Locale };

/** Bursts of alert changes cause one refresh, not one per event. */
const LIVE_DEBOUNCE_MS = 1_000;

/** `undefined` while the session is being checked, `null` when signed out. */
type UserState = Schemas["User"] | null | undefined;

export function App({ initialLocale = DEFAULT_LOCALE }: Props) {
  const [locale, setLocale] = useState<Locale>(initialLocale);
  const [user, setUser] = useState<UserState>(undefined);
  const [overview, setOverview] = useState<Schemas["HerdOverview"] | null>(null);
  const [liveTick, setLiveTick] = useState(0);
  const route = useRoute();
  const online = useOnline();
  const debounce = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => {
    applyDocumentLocale(locale);
  }, [locale]);

  const signedIn = useCallback((next: Schemas["User"]) => {
    setUser(next);
    if (isLocale(next.locale)) setLocale(next.locale);
  }, []);

  // A request answered 401 means the barn service is not reachable as a user: show the retry panel.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      setToken(null);
      setUser(null);
      setOverview(null);
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  // Ask the API who is using the app once; the web server signs requests in on the server side.
  useEffect(() => {
    api.me().then(signedIn, (err: unknown) => {
      if (err instanceof ApiError && err.status === 401) setToken(null);
      setUser(null);
    });
  }, [signedIn]);

  // Live alerts: any change refreshes what is on screen (attention list, alert, status).
  useEffect(() => {
    if (!user) return;
    const stop = subscribeAlerts((event) => {
      if (alarmEnabled() && shouldSound(event)) playAlarm();
      clearTimeout(debounce.current);
      debounce.current = setTimeout(() => setLiveTick((n) => n + 1), LIVE_DEBOUNCE_MS);
    });
    return () => {
      stop();
      clearTimeout(debounce.current);
    };
  }, [user]);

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
  }, [user, route, liveTick]);

  function changeLocale(next: Locale) {
    setLocale(next);
    if (user) api.updateMe({ locale: next }).catch(() => undefined); // saved per user
  }

  return (
    <IntlProvider
      locale={intlLocale(locale)}
      messages={messages[locale]}
      defaultLocale="en"
      timeZone={TIME_ZONE}
    >
      <StatusBanners overview={overview} />
      {!online && (
        <div className="offline-banner" role="status">
          <FormattedMessage id="offline.banner" />
        </div>
      )}
      <header className="topbar">
        <a href={overviewHref} className="brand">
          <Logo />
        </a>
        {user && (
          <nav className="nav" aria-label="main">
            <a href={overviewHref} aria-current={route.name === "overview" ? "page" : undefined}>
              <Icon name="herd" />
              <FormattedMessage id="nav.overview" />
            </a>
            <a href={liveHref()} aria-current={route.name === "live" ? "page" : undefined}>
              <Icon name="camera-view" />
              <FormattedMessage id="nav.live" />
            </a>
            <a href={herdHref} aria-current={route.name === "herd" ? "page" : undefined}>
              <Icon name="cow" />
              <FormattedMessage id="nav.herd" />
            </a>
            <a href={modelsHref} aria-current={route.name === "models" ? "page" : undefined}>
              <Icon name="report" />
              <FormattedMessage id="nav.models" />
            </a>
            <a href={statusHref} aria-current={route.name === "status" ? "page" : undefined}>
              <Icon name="health" />
              <FormattedMessage id="nav.status" />
            </a>
          </nav>
        )}
        <div className="topbar-actions">
          {user && (
            <>
              <AlarmToggle />
              <bdi className="who">{user.display_name || user.username}</bdi>
            </>
          )}
          <LanguageSwitcher locale={locale} onChange={changeLocale} />
        </div>
      </header>
      <ErrorBoundary key={JSON.stringify(route)}>
        {user === undefined && (
          <main className="page">
            <p className="muted">
              <FormattedMessage id="common.loading" />
            </p>
          </main>
        )}
        {user === null && (
          <main className="page page-narrow">
            <div className="card" role="alert">
              <h1>
                <FormattedMessage id="session.unavailable.title" />
              </h1>
              <p className="muted">
                <FormattedMessage id="session.unavailable.body" />
              </p>
              <button type="button" className="primary" onClick={() => window.location.reload()}>
                <FormattedMessage id="session.unavailable.retry" />
              </button>
            </div>
          </main>
        )}
        {user && route.name === "cow" && <CowPage key={route.cowId} cowId={route.cowId} />}
        {user && route.name === "alert" && (
          <AlertPage key={route.alertId} alertId={route.alertId} refreshKey={liveTick} />
        )}
        {user && route.name === "live" && <LivePage camId={route.camId} />}
        {user && route.name === "herd" && <HerdPage />}
        {user && route.name === "approvals" && <ApprovalsPage />}
        {user && route.name === "models" && <ModelsPage />}
        {user && route.name === "status" && <StatusPage refreshKey={liveTick} />}
        {user && route.name === "overview" && (
          <Overview overview={overview} refreshKey={liveTick} />
        )}
      </ErrorBoundary>
    </IntlProvider>
  );
}
