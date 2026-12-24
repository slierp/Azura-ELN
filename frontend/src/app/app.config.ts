import { ApplicationConfig, provideZoneChangeDetection, isDevMode } from '@angular/core';
import { provideHttpClient, withFetch } from '@angular/common/http';
import { provideRouter, withInMemoryScrolling } from '@angular/router';

import { routes } from './app.routes';
import { provideClientHydration, withNoIncrementalHydration } from '@angular/platform-browser';
import { provideServiceWorker } from '@angular/service-worker';
import { provideIcons } from './core/icons';
import { installTrailingSlashPatch } from './core/trailing-slash';

// Legacy trailing-slash URL convention: install the `Location.stripTrailingSlash`
// patch at module-evaluation time (same timing as the former inline monkey-patch).
// See src/app/core/trailing-slash.ts for the backend contract, its quirks and
// what breaks without it.
installTrailingSlashPatch();

export const appConfig: ApplicationConfig = {
  providers: [
    provideIcons(),
    provideZoneChangeDetection({ eventCoalescing: true }),
    provideClientHydration(withNoIncrementalHydration()),
    provideRouter(routes, withInMemoryScrolling({scrollPositionRestoration: 'enabled', anchorScrolling: 'enabled', }),),
    provideHttpClient(withFetch()),
    provideServiceWorker('ngsw-worker.js', {enabled: !isDevMode(),registrationStrategy: 'registerWhenStable:30000'}),
  ]
};
