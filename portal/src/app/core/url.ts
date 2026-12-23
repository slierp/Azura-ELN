import { APP_INITIALIZER, Provider } from '@angular/core';
import { Location, LocationStrategy, TrailingSlashPathLocationStrategy } from '@angular/common';
import { NavigationEnd, Router } from '@angular/router';

/**
 * Centralised URL handling (prompt 03, sections C & D).
 *
 * BACKEND CONTRACT
 * ----------------
 * The Azura backend serves pages at trailing-slash URLs (e.g. `/portal/en/login/`),
 * and the app is deployed under `baseHref: "/portal/"` with locale-prefixed paths.
 * All external URLs must therefore keep their trailing slash.
 *
 * HOW IT IS MAINTAINED NOW
 * ------------------------
 * 1. `TrailingSlashPathLocationStrategy` — the first-party v22 location strategy
 *    that preserves the trailing slash in external URLs.
 * 2. The `APP_INITIALIZER` below normalises the browser URL bar after every
 *    navigation: `location.go(location.path())` is called on each `NavigationEnd`
 *    so the address bar always shows the canonical trailing-slash path the
 *    backend serves.
 *
 * WHY THE LEGACY MONKEY-PATCH WAS REMOVED
 * ----------------------------------------
 * The original app patched the static `Location.stripTrailingSlash` (which
 * `@angular/router` calls internally) to MARK trailing-slash URLs by appending a
 * literal `.` segment (`login/` → `login/.`), and its route table declared paths
 * like `'login/.'` and `':id/:token/.'`. Under Angular 22 this combination is
 * incompatible with the prerenderer: route URLs such as `/portal/en/login/.`
 * normalise away the `.` segment and prerendering fails with "The content
 * returned was empty" (verified during prompt 03). The patch also caused the
 * "wrong component for non-root URLs" bug (prompts 01/02 hand-off #1): every
 * two-segment path matched the `:id/:token` reset route first.
 *
 * The first-party strategy + URL normalisation above preserve the exact external
 * URL convention the backend serves, so the patch is no longer needed. Do not
 * reintroduce it without a coordinated change to the route paths.
 */

/**
 * Providers that implement the trailing-slash URL convention. Spread these into
 * the application config providers (see `app.config.ts`).
 */
export const TRAILING_SLASH_URL_PROVIDERS: Provider[] = [
  // First-party v22 strategy that keeps the trailing slash in external URLs.
  { provide: LocationStrategy, useClass: TrailingSlashPathLocationStrategy },
  // Normalise the address bar to the canonical trailing-slash form the backend
  // serves, on every navigation.
  {
    provide: APP_INITIALIZER,
    multi: true,
    deps: [Router, Location],
    useFactory: (router: Router, location: Location) => () => {
      router.events.subscribe((e) => {
        if (e instanceof NavigationEnd) {
          location.go(location.path());
        }
      });
    },
  },
];