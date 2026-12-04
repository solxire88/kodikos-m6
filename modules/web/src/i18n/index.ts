import ar from "./ar.json";
import en from "./en.json";

export type Locale = "en" | "ar";

export const messages: Record<Locale, Record<string, string>> = { en, ar };

export const DEFAULT_LOCALE: Locale = "ar";

export function dirFor(locale: Locale): "ltr" | "rtl" {
  return locale === "ar" ? "rtl" : "ltr";
}

/** Apply lang and dir to <html> so CSS logical properties flip the whole layout. */
export function applyDocumentLocale(locale: Locale): void {
  document.documentElement.lang = locale;
  document.documentElement.dir = dirFor(locale);
}
