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
 * of `i18n.locales`. Keep in sync with that config.
 */
const LOCALES = ['en', 'nl', 'de', 'fr', 'it', 'es', 'pt'];

/**
 * `<base href>` (APP_BASE_HREF) for a request path: the locale segment when the
 * URL carries one, otherwise the origin root.
 *
 * WHY THIS EXISTS: the router reads the current URL *relative to the base href*.
 * The localized build emits per-locale bundles (`browser/<locale>/…`), so a
 * request for `/en/…` must render with base href `/en/` — with a bare `/` base
 * the router would see `en/…` as the route and fall through to the wildcard
 * error component.
 *
 * NOTE: each per-locale SSR bundle only knows its own translations, so the
 * deployment (nginx) is expected to route `/<locale>/*` to that locale's server.
 */
export function baseHrefFor(originalUrl: string): string {
  const path = originalUrl.split(/[?#]/)[0];
  const alternation = LOCALES.join('|');

  // `/<locale>` or `/<locale>/…` — the app is deployed at the origin root.
  const bare = new RegExp(`^/(${alternation})(?=/|$)`).exec(path);
  if (bare) {
    return `/${bare[1]}/`;
  }

  return '/';
}

/**
 * Locate the browser output folder for this server bundle.
 *
 * Without localization the layout is `dist/frontend/server/server.mjs`, so the
 * sibling `../browser` is the browser output. With `localize: true` the bundles
 * are per locale (`dist/frontend/server/<locale>/server.mjs`) while the browser
 * output stays ONE level up (`dist/frontend/browser/<locale>/…`), so `../browser`
 * points at a folder that does not exist — walking up until a `browser` folder
 * is found handles both layouts.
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
 * bundles live there, not at the output root.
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

// The Express app is exported so that it can be used by serverless Functions.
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

  // Serve static files from /browser: the localized build keeps everything per
  // locale (`browser/<locale>/…`), so the deployment root is mapped onto it as
  // well. This also makes the hashed bundles, the service-worker files and the
  // prerendered pages reachable at the URLs the browser actually requests.
  // HTML (prerendered pages, the root redirect page) must always be revalidated;
  // hashed assets keep the long max age.
  //
  // NOTE: `/backend/api` is NOT served here — in production nginx fronts this app
  // and proxies the API separately (AppService.backend_URL = `${origin}/backend/api`).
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
  server.use(express.static(browserDistFolder, staticOptions));

  // All regular routes use the Angular engine
  server.get('**', (req, res, next) => {
    const { protocol, originalUrl, headers } = req;

    // `/backend/api` is proxied by nginx in production (see note above); the
    // demo server must not fake API answers with SSR HTML, or a browser can
    // heuristically cache an "API" response (prompt 10 B7 proof).
    if (originalUrl.startsWith('/backend/api')) {
      res.status(404).json({ error: 'API not served by the frontend demo server' });
      return;
    }

    // SSR output is per-request dynamic: never let the browser heuristically
    // cache it (prompt 10 B7 proof).
    res.setHeader('Cache-Control', 'no-store');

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
