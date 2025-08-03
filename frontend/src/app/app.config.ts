import { ApplicationConfig, provideZoneChangeDetection, isDevMode } from '@angular/core';
import { provideHttpClient, withFetch } from '@angular/common/http';
import { provideRouter, withInMemoryScrolling } from '@angular/router';
import { Location } from '@angular/common';

import { routes } from './app.routes';
import { provideClientHydration } from '@angular/platform-browser';
import { provideServiceWorker } from '@angular/service-worker';

export const appConfig: ApplicationConfig = {
// Original
//  providers: [provideZoneChangeDetection({ eventCoalescing: true }), provideRouter(routes), provideClientHydration(), provideServiceWorker('ngsw-worker.js', {
//            enabled: !isDevMode(),
//            registrationStrategy: 'registerWhenStable:30000'
//          })]
  providers: [
    provideZoneChangeDetection({ eventCoalescing: true }),
    provideClientHydration(),
    provideRouter(routes, withInMemoryScrolling({scrollPositionRestoration: 'enabled', anchorScrolling: 'enabled', }),),
    provideHttpClient(withFetch()),
    provideServiceWorker('ngsw-worker.js', {enabled: !isDevMode(),registrationStrategy: 'registerWhenStable:30000'}),
  ]
};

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
