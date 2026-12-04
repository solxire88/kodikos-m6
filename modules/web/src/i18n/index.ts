import { useIntl } from "react-intl";
import type { Schemas } from "@barn/contracts";
import ar from "./ar.json";
import en from "./en.json";

export type Locale = "en" | "ar";

export const messages: Record<Locale, Record<string, string>> = { en, ar };

export const DEFAULT_LOCALE: Locale = "ar";

/** Barn time zone (brief: Algeria). Dates are shown in barn time, not the browser's. */
export const TIME_ZONE = "Africa/Algiers";

/** Western digits in both languages (`-u-nu-latn`): cow numbers must read the same everywhere. */
export function intlLocale(locale: Locale): string {
  return locale === "ar" ? "ar-u-nu-latn" : "en";
}

export function dirFor(locale: Locale): "ltr" | "rtl" {
  return locale === "ar" ? "rtl" : "ltr";
}

export function isLocale(value: unknown): value is Locale {
  return value === "en" || value === "ar";
}

/** Apply lang and dir to <html> so CSS logical properties flip the whole layout. */
export function applyDocumentLocale(locale: Locale): void {
  document.documentElement.lang = locale;
  document.documentElement.dir = dirFor(locale);
}

type Params = Record<string, unknown>;

/**
 * Translate an API message key. The API returns keys, never English text; a key this build
 * does not know yet falls back to `fallbackKey` (or a generic label), never to raw English.
 */
export function useT() {
  const intl = useIntl();
  return (key: string, params: Params = {}, fallbackKey = "common.unknown"): string => {
    const id = key in intl.messages ? key : fallbackKey;
    return intl.formatMessage({ id }, params as Record<string, string | number>);
  };
}

export function useLocalized() {
  const t = useT();
  return (msg: Schemas["LocalizedMessage"] | null | undefined, fallbackKey?: string): string =>
    msg ? t(msg.key, msg.params ?? {}, fallbackKey) : fallbackKey ? t(fallbackKey) : "";
}
