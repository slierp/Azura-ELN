#!/usr/bin/env node
/**
 * `npm run e2e:prod` - the §F prod-parity pass (prompt 12), opt-in and
 * separate from `e2e:live` because it needs a build.
 *
 * Shape exercised (the SHIPPED one, not the dev hard-code):
 *   - `dist/frontend` served by the real SSR server (server.ts, which
 *     deliberately 404s `/backend/api`);
 *   - e2e/proxy.mjs in front of it, mapping `/backend/api/*` -> the throwaway
 *     backend exactly like nginx does in production;
 *   - the app's prod `computeBackendUrl()` therefore calls
 *     `${origin}/backend/api` on the proxy origin - same-origin, no CORS,
 *     no :8000 bridge.
 *
 * Checks (§F): the same 26 routes render from the built output; `/backend/api`
 * calls reach the backend (the SSR 404 handler is proven NOT to answer);
 * fixture data flows through the proxy; the service worker registers (on a
 * locale route - the SW files are per-locale in the localized build).
 *
 * The throwaway stack must be up (`npm run e2e:up`). The build is reused when
 * `dist/frontend` exists; set E2E_PROD_BUILD=1 (or `rm -rf dist/frontend`) to
 * force a fresh `ng build`.
 *
 * NOTE: this pass overwrites e2e/shots/report.xml + live-sweep-report.json -
 * run `e2e:live` last when CI artifacts matter.
 */
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, openSync, closeSync } from 'node:fs';
import { join } from 'node:path';
import { ADMIN } from './accounts.mjs';
import { API, FE_ROOT, SHOTS_DIR, TMP_DIR, sleep } from './lib/config.mjs';
import { parseArgs, runSuites } from './lib/framework.mjs';
import { ROUTES } from './suites/read-only.mjs';
import { waitForText } from './lib/dom.mjs';
import { startProxy } from './proxy.mjs';

const SSR_PORT = Number(process.env.E2E_SSR_PORT || 4301);
const PROXY_PORT = Number(process.env.E2E_PROXY_PORT || 4300);
const SSR_ORIGIN = `http://localhost:${SSR_PORT}`;
const PROXY_BASE = `http://localhost:${PROXY_PORT}`;
const SERVER_ENTRY = join(FE_ROOT, 'dist/frontend/server/en/server.mjs');

function log(msg) {
  console.log(`[prod ${new Date().toISOString().slice(11, 19)}] ${msg}`);
}

function die(msg) {
  console.error(`[prod] FATAL: ${msg}`);
  process.exit(1);
}

async function httpStatus(url, timeoutMs = 3000) {
  try {
    const r = await fetch(url, { signal: AbortSignal.timeout(timeoutMs) });
    return r.status;
  } catch {
    return null;
  }
}

async function poll(label, fn, { tries, intervalMs }) {
  for (let i = 0; i < tries; i++) {
    // eslint-disable-next-line no-await-in-loop
    const v = await fn();
    if (v) return v;
    // eslint-disable-next-line no-await-in-loop
    await sleep(intervalMs);
  }
  throw new Error(`${label} did not become ready within ${tries * intervalMs} ms`);
}

// --------------------------------------------------------------------------------------
// 0. prerequisites
// --------------------------------------------------------------------------------------

if ((await httpStatus(`${API}/healthz`)) !== 200) {
  die(`e2e backend not answering on ${API}/healthz - run \`npm run e2e:up\` first`);
}

mkdirSync(TMP_DIR, { recursive: true });
mkdirSync(SHOTS_DIR, { recursive: true });

// 1. the build (reused unless missing or E2E_PROD_BUILD=1).
let builtFresh = false;
if (process.env.E2E_PROD_BUILD === '1' || !existsSync(SERVER_ENTRY)) {
  log('building (ng build, 7 locales)...');
  const b = spawnSync('npm', ['run', 'build'], { cwd: FE_ROOT, stdio: 'inherit' });
  if (b.status !== 0) die(`npm run build failed (${b.status})`);
  builtFresh = true;
} else {
  log(`reusing existing build at ${FE_ROOT}/dist/frontend (E2E_PROD_BUILD=1 to force a rebuild)`);
}
if (!existsSync(SERVER_ENTRY)) die(`SSR server entry missing after build: ${SERVER_ENTRY}`);

// --------------------------------------------------------------------------------------
// 2. SSR server + proxy
// --------------------------------------------------------------------------------------

const ssrLogFd = openSync(join(TMP_DIR, 'prod-ssr.log'), 'w');
const ssrProc = spawn(process.execPath, [SERVER_ENTRY], {
  cwd: FE_ROOT,
  env: { ...process.env, PORT: String(SSR_PORT) },
  detached: true,
  stdio: ['ignore', ssrLogFd, ssrLogFd],
});
closeSync(ssrLogFd);
ssrProc.unref();
log(`SSR server started (pid ${ssrProc.pid}) on :${SSR_PORT}, log e2e/.tmp/prod-ssr.log`);

const proxy = await startProxy({
  proxyPort: PROXY_PORT,
  ssrOrigin: SSR_ORIGIN,
  apiOrigin: API,
});
log(`proxy started on ${proxy.proxyBase} (/backend/api/* -> ${API}/api/*)`);

try {
  await poll('SSR server root', async () => (await httpStatus(SSR_ORIGIN)) !== null, {
    tries: 60,
    intervalMs: 500,
  });
  await poll('proxy root', async () => (await httpStatus(PROXY_BASE)) !== null, {
    tries: 30,
    intervalMs: 500,
  });

  // ------------------------------------------------------------------------------------
  // 3. the origin suite
  // ------------------------------------------------------------------------------------

  const originSuite = {
    name: 'origin',

    async run(runner) {
      const { page } = runner;

      // notes first so they land in live-sweep-report.json (written by runSuites)
      runner.note('origin.ssrPort', SSR_PORT);
      runner.note('origin.proxyPort', PROXY_PORT);
      runner.note('origin.buildFresh', builtFresh);

      await runner.check('login admin on the backend origin returns 200', async () =>
        (await runner.loginAs(page, ADMIN)) === 200,
      );

      // §F: the same 26 routes render from the built output.
      for (const [path, selector, label] of ROUTES) {
        await runner.check(`prod route ${label} renders (${path})`, async () => {
          await runner.visit(path, { selector });
          return !!(await page.$(selector));
        });
      }

      // §F: /backend/api reaches the BACKEND, not the SSR 404 handler - the same
      // request answered by both servers, contrasted in one check.
      await runner.check('/backend/api/* reaches the backend (SSR 404 handler proven absent)', async () => {
        const viaProxy = await page.evaluate(async (creds) => {
          const r = await fetch('/backend/api/login', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            credentials: 'include',
            body: JSON.stringify({ email: creds.email, password: creds.pass, auto_login: false }),
          });
          return r.status;
        }, ADMIN);
        const directToSsr = await httpStatus(`${SSR_ORIGIN}/backend/api/login`);
        runner.note('origin.apiViaProxy', viaProxy);
        runner.note('origin.ssrDirect', directToSsr);
        return viaProxy < 400 && directToSsr === 404;
      });

      // §F: fixture data flows through the proxy into a rendered page.
      await runner.check('fixture data renders through the proxy (materials: vial/plate)', async () => {
        await runner.visit('/facilities/materials/.', { selector: 'app-samples' });
        const text = await runner.bodyText();
        return text.includes('vial') && text.includes('plate');
      });

      // §F bonus: the localized build renders real translations - the check the
      // Vite dev server cannot make (one bundle, source locale; see
      // e2e/suites/i18n.mjs). /nl/ is a prerendered locale route.
      await runner.check('prod /nl/ renders the Dutch shell (Apparatuur)', async () => {
        await runner.visit('/nl/', { selector: 'nav.side-nav' });
        await waitForText(page, ['Apparatuur'], { timeoutMs: 15_000 });
        return true;
      });

      // §F: the service worker registers. THE SLOWEST WAIT of this pass:
      // registrationStrategy is 'registerWhenStable:30000', so registration
      // lands ~30 s after the app stabilises; the poll budget is 75 s. The SW
      // files are per-locale in the localized build, so this runs on /en/.
      await runner.check('service worker registers on a locale route', async () => {
        await runner.visit('/en/', { selector: 'app-root' });
        const deadline = Date.now() + 75_000;
        let scopes = [];
        while (Date.now() < deadline) {
          // eslint-disable-next-line no-await-in-loop
          scopes = await page.evaluate(async () => {
            const regs = await navigator.serviceWorker.getRegistrations();
            return regs.map((r) => r.scope);
          });
          if (scopes.length) break;
          // eslint-disable-next-line no-await-in-loop
          await sleep(1000);
        }
        runner.note('origin.swScopes', scopes.join(',') || '(none)');
        return scopes.length > 0;
      });
    },
  };

  // ------------------------------------------------------------------------------------
  // 4. run against the proxy origin
  // ------------------------------------------------------------------------------------

  const opts = { ...parseArgs(process.argv.slice(2)), base: PROXY_BASE, api: API };
  const runner = await runSuites([originSuite], opts);
  process.exitCode = runner.exitCode;
} finally {
  await proxy.close().catch(() => {});
  try {
    process.kill(-ssrProc.pid, 'SIGTERM');
  } catch {
    try {
      ssrProc.kill('SIGTERM');
    } catch {
      /* already gone */
    }
  }
  log('SSR server + proxy stopped');
}