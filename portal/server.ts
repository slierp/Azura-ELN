import { APP_BASE_HREF } from '@angular/common';
import { CommonEngine } from '@angular/ssr/node';
import express from 'express';
import type { ServerResponse } from 'node:http';
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join, resolve } from 'node:path';
import bootstrap from './src/main.server';

/**
 * Locales of the localized build: `angular.json` `i18n.sourceLocale` + the keys
 * of `i18n.locales`. Keep in sync with that config (also used by
 * `scripts/add-root-index.mjs`).
 */
const LOCALES = ['en', 'nl', 'de', 'fr', 'it', 'es', 'pt'];

/**
 * Deployment root of the app — `baseHref: "/portal/"` in `angular.json`, minus
 * the trailing slash. Override with PORTAL_BASE_PATH when the app is mounted
 * somewhere else (e.g. "" to serve it from the origin root).
 */
const BASE_PATH = (process.env['PORTAL_BASE_PATH'] ?? '/portal').replace(/\/+$/, '');

/**
 * `<base href>` (APP_BASE_HREF) for a request path: the deployment root plus the
 * locale segment when the URL carries one.
 *
 * WHY THIS EXISTS: the router reads the current URL *relative to the base href*.
 * Serving the app under `/portal/<locale>/…` therefore needs the base href set per
 * request — with a bare `/` base the router sees `portal/en/login` and matches the
 * wildcard (`:id/:token` even swallows `/portal/en/`), which used to render the
 * error/reset page for every deployed URL.
 *
 * NOTE: each per-locale SSR bundle only knows its own translations, so the
 * backend is expected to route `/portal/<locale>/*` to that locale's server.
 * The locale in the URL still selects the base href (and thus the routing) here.
 */
export function baseHrefFor(originalUrl: string): string {
  const path = originalUrl.split(/[?#]/)[0];
  const alternation = LOCALES.join('|');

  // `/portal/<locale>` or `/portal/<locale>/…`
  const prefixed = new RegExp(`^${BASE_PATH}/(${alternation})(?=/|$)`).exec(path);
  if (prefixed) {
    return `${BASE_PATH}/${prefixed[1]}/`;
  }

  // `/<locale>` or `/<locale>/…` — preview when mounted at the origin root.
  const bare = new RegExp(`^/(${alternation})(?=/|$)`).exec(path);
  if (bare) {
    return `/${bare[1]}/`;
  }

  // Deployment root without a locale (`/portal/…`) → the app's own base href.
  if (BASE_PATH && (path === BASE_PATH || path.startsWith(`${BASE_PATH}/`))) {
    return `${BASE_PATH}/`;
  }

  return '/';
}

/**
 * Locate the browser output folder for this server bundle.
 *
 * Without localization the layout is `dist/portal/server/server.mjs`, so the
 * sibling `../browser` is the browser output. With `localize: true` the bundles
 * are per locale (`dist/portal/server/<locale>/server.mjs`) while the browser
 * output stays ONE level up (`dist/portal/browser/<locale>/…`), so `../browser`
 * points at a folder that does not exist — which is why this server could never
 * serve its own static files (hashed bundles, `ngsw.json`, assets) and logged
 * "Unable to locate stylesheet" while rendering. Walking up until a `browser`
 * folder is found handles both layouts.
 */
export function browserDistFolderFor(serverDistFolder: string): string {
  let dir = serverDistFolder;
  for (let depth = 0; depth < 4; depth++) {
    const candidate = join(dir, 'browser');
    if (existsSync(candidate)) {
      return candidate;
    }
    dir = dirname(dir);
  }
  // Fall back to the conventional sibling folder.
  return resolve(serverDistFolder, '../browser');
}

/**
 * Per-request rendering targets: the `<base href>` (routing) and the folder the
 * engine resolves referenced assets from (`publicPath`).
 *
 * The `publicPath` is the locale folder of the localized output
 * (`browser/<locale>/`) when the URL carries a locale: the hashed stylesheet and
 * bundles live there, not at the output root. (The hashes are identical across
 * locales for locale-independent files such as the global stylesheet.)
 */
export function renderTargetsFor(
  originalUrl: string,
  browserDistFolder: string,
): { baseHref: string; publicPath: string } {
  const baseHref = baseHrefFor(originalUrl);
  const segments = baseHref.split('/').filter((segment) => segment.length > 0);
  const last = segments[segments.length - 1];
  const publicPath = last !== undefined && LOCALES.includes(last)
    ? join(browserDistFolder, last)
    : browserDistFolder;

  return { baseHref, publicPath };
}

// The Angular app is exported so that it can be used by serverless Functions.
export function app(): express.Express {
  const server = express();
  const serverDistFolder = dirname(fileURLToPath(import.meta.url));
  const browserDistFolder = browserDistFolderFor(serverDistFolder);
  const indexHtml = join(serverDistFolder, 'index.server.html');

  // SSR host validation (Angular v20+ SSRF protection).
  // localhost/127.0.0.1 are allowed for local dev & preview. In production, set the
  // NG_ALLOWED_HOSTS env var to the real domain(s), comma-separated (e.g. "eln.example.com").
  const commonEngine = new CommonEngine({ allowedHosts: ['localhost', '127.0.0.1'] });

  server.set('view engine', 'html');
  server.set('views', browserDistFolder);

  // Example Express Rest API endpoints
  // server.get('/api/**', (req, res) => { });
  // Serve static files from /browser: the localized build keeps everything per
  // locale (`browser/<locale>/<page>/index.html`), so the deployment root
  // (`/portal/<locale>/…`) is mapped onto it as well as the bare root. This also
  // makes the hashed bundles, the service-worker files and the prerendered pages
  // reachable at the URLs the browser actually requests.
  // HTML (prerendered pages, the root redirect page) must always be revalidated;
  // hashed assets keep the long max age.
  const staticOptions: {
    maxAge: string;
    index: string;
    setHeaders: (res: ServerResponse, path: string) => void;
  } = {
    maxAge: '1y',
    index: 'index.html',
    setHeaders: (res, path) => {
      if (path.endsWith('.html')) {
        res.setHeader('Cache-Control', 'no-cache');
      }
    },
  };
  if (BASE_PATH) {
    server.use(BASE_PATH, express.static(browserDistFolder, staticOptions));
  }
  server.use(express.static(browserDistFolder, staticOptions));

  // All regular routes use the Angular engine
  server.get('**', (req, res, next) => {
    const { protocol, originalUrl, headers } = req;
    const { baseHref, publicPath } = renderTargetsFor(originalUrl, browserDistFolder);

    commonEngine
      .render({
        bootstrap,
        documentFilePath: indexHtml,
        url: `${protocol}://${headers.host}${originalUrl}`,
        publicPath,
        providers: [{ provide: APP_BASE_HREF, useValue: baseHref }],
      })
      .then((html) => res.send(html))
      .catch((err) => next(err));
  });

  return server;
}

function run(): void {
  const port = process.env['PORT'] || 4000;

  // Start up the Node server
  const server = app();
  server.listen(port, () => {
    console.log(`Node Express server listening on http://localhost:${port}`);
  });
}

run();
