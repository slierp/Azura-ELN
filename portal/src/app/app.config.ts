import { ApplicationConfig, provideZoneChangeDetection, isDevMode } from '@angular/core';
import { provideHttpClient, withFetch } from '@angular/common/http';
import { provideRouter, withInMemoryScrolling } from '@angular/router';

import { routes } from './app.routes';
import { TRAILING_SLASH_URL_PROVIDERS } from './core/url';
import { provideClientHydration, withNoIncrementalHydration } from '@angular/platform-browser';
import { provideServiceWorker } from '@angular/service-worker';

export const appConfig: ApplicationConfig = {
  providers: [
    provideZoneChangeDetection({ eventCoalescing: true }),
    provideClientHydration(withNoIncrementalHydration()),
    provideRouter(routes, withInMemoryScrolling({ scrollPositionRestoration: 'enabled', anchorScrolling: 'enabled' })),
    provideHttpClient(withFetch()),
    // Legacy trailing-slash URL convention: `TrailingSlashPathLocationStrategy`
    // plus the address-bar normalisation defined in src/app/core/url.ts (which
    // also documents why the old `Location.stripTrailingSlash` monkey-patch was
    // removed and what backend contract the trailing slash satisfies).
    ...TRAILING_SLASH_URL_PROVIDERS,
    provideServiceWorker('ngsw-worker.js', { enabled: !isDevMode(), registrationStrategy: 'registerWhenStable:30000' }),
  ]
};