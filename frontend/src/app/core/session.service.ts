import { Injectable, Inject, DOCUMENT, signal, computed, inject } from '@angular/core';
import { environment } from '../app.environment';
import { timezones } from '../app.timezones';
import { API_CLIENT } from './api-client';
import { Globals } from '../shared/models/globals.model';

/**
 * Single source of truth for session/global state (prompt 04, cluster B).
 *
 * Previously every page component destructured `[this.locale, this.timezone,
 * this.type] = someService.getGlobals()` — four services carried a
 * near-identical localStorage reader, and ~17 components kept their own
 * copies of the values plus hand-rolled privilege comparisons.
 *
 * `SessionService` owns the values as signals:
 * - `refresh()` reads the cached globals from localStorage (browser-guarded,
 *   mirroring the B1 SSR guard) and updates the signals;
 * - `syncGlobalsFromBackend()` reproduces the old `AppServiceCore.getGlobals()`
 *   behaviour: when the localStorage cache is incomplete it fetches
 *   `/get-globals`, derives locale/timezone via `calc()`, caches the result
 *   and updates the signals;
 * - `isStaff` / `isAdmin` / `canEdit` replace the scattered
 *   `type === environment.COOKIE_VALUE_*` comparisons. These are UX-only
 *   gating, never a security boundary (see app.environment.core.ts B12).
 */
@Injectable({ providedIn: 'root' })
export class SessionService {
  /** UI locale tag, e.g. `'en-GB'`. Mirrors the `locale` localStorage key. */
  readonly locale = signal<string>('en-GB');
  /** IANA timezone, e.g. `'Europe/Amsterdam'`. Mirrors the `timezone` key. */
  readonly timezone = signal<string>('Europe/Amsterdam');
  /**
   * Privilege cookie value. Mirrors the `type` localStorage key (which the
   * shell seeds from the privileges cookie). UX-only gating — see B12.
   */
  readonly type = signal<string>(environment.COOKIE_VALUE);
  /** Fileserver base URL used by runsheets. Mirrors the `fileserver_path` key. */
  readonly fileserverPath = signal<string>('');
  /**
   * Wall-clock session expiration, or `null` while unresolved. Owned by
   * `AppComponentCore.readExpirationDate()` (prompt 03 B7 cookie rules); the
   * shell's `SessionCountdownComponent` ticks off this signal instead of
   * polling (prompt 06 A). Stays `null` in the static demo build.
   */
  readonly expirationTime = signal<Date | null>(null);
  /**
   * `true` once the session is expired: the shell shows the expired dialog and
   * schedules the logout redirect. Set by `AppComponentCore.expireSession()`.
   */
  readonly sessionExpired = signal(false);

  readonly isStaff = computed(() => this.type() === environment.COOKIE_VALUE_STAFF);
  readonly isAdmin = computed(() => this.type() === environment.COOKIE_VALUE_ADMIN);
  readonly canEdit = computed(() => this.isStaff() || this.isAdmin());

  private api = inject(API_CLIENT);

  constructor(
    @Inject(DOCUMENT) private _doc: Document,
  ) { }

  /**
   * Read the cached globals from localStorage into the signals.
   *
   * Call it from `ngOnInit` of anything that renders session-derived values:
   * the old code re-read localStorage on every page load (so a save in
   * global-settings was picked up after navigation), and this keeps that
   * behaviour. Browser-guarded: during SSR/prerender the domino document has
   * no `localStorage`, so the signals keep their defaults (B1).
   */
  refresh(): void {
    if (environment.STATIC) {
      // Demo build: no backend and no login flow. Mirror the old static
      // service `getGlobals()` overrides so the demo runs as an admin session
      // with the same fixed locale/timezone/fileserver it used to report.
      this.locale.set('en-GB');
      this.timezone.set('Europe/Amsterdam');
      this.type.set(environment.COOKIE_VALUE_ADMIN);
      this.fileserverPath.set('http://192.168.0.1/');
      return;
    }

    // `defaultView` exists in the SSR (domino) window too, but without
    // `localStorage` — guard the storage itself so prerendering skips it (B1).
    if (!this._doc.defaultView?.localStorage) { return; }

    try {
      const storage = this._doc.defaultView.localStorage;
      const locale = storage.getItem('locale');
      const timezone = storage.getItem('timezone');
      const type = storage.getItem('type');
      const fileserverPath = storage.getItem('fileserver_path');

      if (locale) { this.locale.set(locale); }
      if (timezone) { this.timezone.set(timezone); }
      if (type) { this.type.set(type); }
      // Runsheets accepted any string here (empty string included); keep that.
      if (fileserverPath !== null) { this.fileserverPath.set(fileserverPath); }
    } catch (error) { }
  }

  /**
   * Fetch global settings from the backend when the localStorage cache is
   * incomplete, then cache them (old `AppServiceCore.getGlobals()`).
   *
   * No-op in the static demo build and during SSR/prerender (no storage to
   * consult, and the demo has no backend).
   */
  syncGlobalsFromBackend(): void {
    if (environment.STATIC) { return; }
    if (!this._doc.defaultView?.localStorage) { return; }

    let locale: string | null = null;
    let timezone: string | null = null;
    let fileserverPath: string | null = null;

    try {
      const storage = this._doc.defaultView.localStorage;
      locale = storage.getItem('locale');
      timezone = storage.getItem('timezone');
      fileserverPath = storage.getItem('fileserver_path');
    } catch (error) { }

    // Fetch global settings from backend if localStorage fails
    if (locale && timezone && fileserverPath) { return; }

    this.api.get<Globals>('/get-globals').subscribe(
      {
        next: (res: Globals | null) => {
          if (res != null) {
            const [calculatedLocale, calculatedTimezone] = this.calc(res);
            this.locale.set(calculatedLocale);
            this.timezone.set(calculatedTimezone);
            this.fileserverPath.set(res.fileserver_path);

            // Store fetched settings in localStorage
            if (this._doc.defaultView?.localStorage) {
              try {
                this._doc.defaultView.localStorage.setItem('locale', calculatedLocale);
                this._doc.defaultView.localStorage.setItem('timezone', calculatedTimezone);
                this._doc.defaultView.localStorage.setItem('fileserver_path', res.fileserver_path);
              } catch (error) { }
            }
          }
        },
      }
    );
  }

  /**
   * Map backend `Globals` indices to concrete locale/timezone strings.
   * (Moved verbatim from `AppServiceCore.calc()`.)
   */
  private calc(globals: Globals): [string, string] {
    const globeArea = environment.globe_areas[globals.globe_area];
    const areaTimezones: string[] = [];

    for (const timezone of timezones) {
      const split = timezone.split('/');
      if (split[0] === globeArea) { areaTimezones.push(split[1]); }
    }

    // Sort the area timezones
    areaTimezones.sort();

    // Construct the timezone and locale strings
    const timezone = `${globeArea}/${areaTimezones[globals.timezone]}`;
    const locale = environment.locales[globals.locale];

    return [locale, timezone];
  }
}