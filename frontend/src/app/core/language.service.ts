import { Injectable, Inject, DOCUMENT } from '@angular/core';

/**
 * Locale switching that preserves the current page (prompt 03 B6, deferred
 * to prompt 06 and implemented here).
 *
 * Before: the shell hard-coded `<a href="/nl">`-style links, so switching
 * language from `/experiments/sheet/123/.` landed on `/nl/` instead of
 * `/nl/experiments/sheet/123/.` — and the active locale was never marked.
 *
 * The deployed app serves the source locale (`en`) unprefixed at the root and
 * every other locale under a `/<code>/` prefix (the six `angular.json`
 * `i18n.locales` targets). `switchUrl()` rewrites only that prefix and keeps
 * the rest of the URL intact — including the legacy trailing `/.` segment,
 * the query string and the fragment.
 */
@Injectable({ providedIn: 'root' })
export class LanguageService {
  /**
   * Deployed locale codes: the source locale plus the `angular.json` i18n
   * targets. Kept as the single in-code source of truth for the menu; if a
   * locale is added to `angular.json`, add it here too.
   */
  readonly codes: readonly string[] = ['en', 'nl', 'de', 'fr', 'it', 'es', 'pt'];

  constructor(@Inject(DOCUMENT) private _doc: Document) { }

  /**
   * Locale code of the current URL: the first path segment when it is a known
   * code, otherwise the source locale. Used to mark the active entry with
   * `aria-current="true"` in the language menu.
   */
  currentLocale(): string {
    const segments = this.pathnameSegments();
    const first = segments.length ? segments[0] : '';
    return first !== '' && this.codes.includes(first) ? first : 'en';
  }

  /**
   * Absolute URL for `lang` that preserves the current page (path, query and
   * fragment). The source locale stays unprefixed; other locales get their
   * `/<code>` prefix. Unknown codes fall back to the source locale.
   */
  switchUrl(lang: string): string {
    const target = this.codes.includes(lang) ? lang : 'en';
    const segments = this.pathnameSegments();
    // Drop an existing locale prefix so switching never double-prefixes.
    if (segments.length && this.codes.includes(segments[0])) {
      segments.shift();
    }
    const rest = segments.length ? `/${segments.join('/')}` : '/';
    const prefix = target === 'en' ? '' : `/${target}`;
    // `/nl` + `/` would read as `/nl/`; the root URL for a prefixed locale is
    // simply `/nl` (matching the legacy menu links).
    const path = rest === '/' && prefix !== '' ? '' : rest;
    const loc = this._doc.location;
    return `${prefix}${path}${loc?.search ?? ''}${loc?.hash ?? ''}`;
  }

  /** Pathname split into non-empty segments (guards SSR documents without one). */
  private pathnameSegments(): string[] {
    return (this._doc.location?.pathname ?? '/').split('/').filter((segment) => segment !== '');
  }
}