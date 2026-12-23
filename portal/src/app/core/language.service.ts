import { Injectable, Inject, DOCUMENT, LOCALE_ID } from '@angular/core';
import { languages } from '../app.enums';

/** One entry of the language switch bar. */
export interface LanguageLink {
  /** BCP-47 language code, e.g. "en". */
  code: string;
  /** Endonym shown to the user, e.g. "English". */
  name: string;
  /** Absolute URL of the home page in that locale. */
  url: string;
  /** True when this link is the currently active locale. */
  is_current: boolean;
}

/**
 * Single source of truth for the available locales and the language-switch URLs
 * (prompt 03, section D). The language bar in `app.component.html` loops over
 * `language_links()`, so adding or removing a locale is a one-edit change in
 * `app.enums.ts` (plus the matching `.xlf` file in `angular.json`).
 */
@Injectable({ providedIn: 'root' })
export class LanguageService {
  constructor(
    @Inject(LOCALE_ID) private locale: string,
    @Inject(DOCUMENT) private doc: Document,
  ) {}

  /** All available locales in declaration order. */
  get available(): LanguageLink[] {
    return this.build_links();
  }

  /** The currently active locale code (from LOCALE_ID). */
  get current(): string {
    return this.locale;
  }

  /**
   * Absolute switch URL for the given locale code, e.g. `/portal/nl/`.
   *
   * The application root is derived from the document's `<base href>` (`/portal/`
   * in dev, `/portal/<locale>/` in the localized build) instead of being
   * hardcoded here, so this file does not duplicate `baseHref` from
   * `angular.json` and produces the SAME URL during SSR/prerender and in the
   * browser (a differing value would be a hydration mismatch waiting to happen).
   */
  switch_url(code: string): string {
    return `${this.app_root()}${code}/`;
  }

  /** Language links (code, endonym, URL, is_current) for the language bar. */
  language_links(): LanguageLink[] {
    return this.build_links();
  }

  private build_links(): LanguageLink[] {
    return Object.entries(languages).map(([code, name]) => ({
      code,
      name,
      url: this.switch_url(code),
      is_current: code === this.locale,
    }));
  }

  /**
   * Deployment root path, always with a trailing slash and WITHOUT the locale
   * segment: `/portal/en/` -> `/portal/`, `/portal/` -> `/portal/`, `/` -> `/`.
   *
   * Implemented with plain string handling on purpose: the SSR document is a
   * domino DOM and domino throws `NotYetImplemented` on `document.baseURI`.
   */
  private app_root(): string {
    let href = this.doc.querySelector('base')?.getAttribute('href') ?? '/';
    // Drop query/fragment, then an absolute origin if the base href has one
    // (`http://host/portal/en/` and `//host/portal/en/` -> `/portal/en/`).
    href = href.split(/[?#]/)[0];
    href = href.replace(/^[a-zA-Z][a-zA-Z\d+\-.]*:\/\/[^/]*/, '').replace(/^\/\/[^/]*/, '');

    const segments = href.split('/').filter((segment) => segment.length > 0);
    const last = segments[segments.length - 1];
    // Drop the locale segment (`/portal/en/` -> `/portal/`) when present.
    if (last !== undefined && (languages as Record<string, string>)[last] !== undefined) {
      segments.pop();
    }

    return segments.length > 0 ? `/${segments.join('/')}/` : '/';
  }
}