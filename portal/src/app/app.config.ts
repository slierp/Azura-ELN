import { APP_INITIALIZER, ApplicationConfig, provideZoneChangeDetection, inject, isDevMode } from '@angular/core';
import { provideHttpClient, withFetch } from '@angular/common/http';
import { provideRouter, withInMemoryScrolling, NavigationEnd, Router } from '@angular/router';
import { Location, TrailingSlashPathLocationStrategy, LocationStrategy } from '@angular/common';

import { routes } from './app.routes';
import { provideClientHydration, withNoIncrementalHydration } from '@angular/platform-browser';
import { provideServiceWorker } from '@angular/service-worker';

export const appConfig: ApplicationConfig = {
// Original
//  providers: [provideZoneChangeDetection({ eventCoalescing: true }), provideRouter(routes), provideClientHydration(), provideServiceWorker('ngsw-worker.js', {
//            enabled: !isDevMode(),
//            registrationStrategy: 'registerWhenStable:30000'
//          })]

  providers: [
    provideZoneChangeDetection({ eventCoalescing: true }),
    provideClientHydration(withNoIncrementalHydration()),
    provideRouter(routes, withInMemoryScrolling({scrollPositionRestoration: 'enabled', anchorScrolling: 'enabled', }),),
    provideHttpClient(withFetch()),
    // Keep the legacy trailing-slash URL convention (e.g. /portal/en/login/) that the
    // backend serves, using the first-party v22 strategy instead of the old monkey-patch
    // of Location.stripTrailingSlash.
    { provide: LocationStrategy, useClass: TrailingSlashPathLocationStrategy },
    // Normalize router-generated link hrefs ("." internal form) to the trailing-slash
    // external form the backend serves, by calling location.go() on every navigation.
    { provide: APP_INITIALIZER, multi: true, deps: [Router, Location], useFactory: (router: Router, location: Location) => () => {
      router.events.subscribe((e) => {
        if (e instanceof NavigationEnd) {
          location.go(location.path());
        }
      });
    } },
    provideServiceWorker('ngsw-worker.js', { enabled: !isDevMode(), registrationStrategy: 'registerWhenStable:30000' }),
  ]
};

// NOTE (prompt 02, B8): this legacy static patch IS live — the Angular router
// calls `Location.stripTrailingSlash(...)` (see @angular/router), so it affects
// routing semantics and is intentionally kept unchanged here (routing fixes are
// prompt 03 scope). Verified in prompt 02: it runs during SSR/prerender without
// throwing (build prerendered 28 routes, exit 0).
const __stripTrailingSlash = (Location as any).stripTrailingSlash;
Location.stripTrailingSlash = function (url) {

  if (url.endsWith('/')) {
    url = url;
  }
  else {
    url = url + '/';
  }

  const queryString = url.match(/([^?]*)?(.*)/);

  if (queryString) {
    if (queryString[2].length > 0) {
      return /[^\/]\/$/.test(queryString[1]) ? queryString[1] + '.' + queryString[2] : __stripTrailingSlash(url);
    }
  }

  return /[^\/]\/$/.test(url) ? url + '.' : __stripTrailingSlash(url);
};