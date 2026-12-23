import { Injectable, Inject, DOCUMENT, PLATFORM_ID, LOCALE_ID } from '@angular/core';
import { isPlatformBrowser } from '@angular/common';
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
    @Inject(PLATFORM_ID) private platformId: object,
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
   * The `/portal/` base mirrors `baseHref` in `angular.json`; the origin comes
   * from the document so the same code works in the browser and under SSR.
   */
  switch_url(code: string): string {
    const base = isPlatformBrowser(this.platformId)
      ? `${this.doc.location.origin}/portal/`
      : `/portal/`;
    return `${base}${code}/`;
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
}