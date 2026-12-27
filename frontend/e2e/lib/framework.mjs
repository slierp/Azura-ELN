/**
 * The live-sweep runner framework (prompt 12 §B).
 *
 * Turns the one-off probe into a runner: named suites with per-suite browser
 * contexts (admin/plain-user cookies cannot leak), a `check()` registry that
 * sets `process.exitCode`, conditional waits instead of fixed sleeps, a
 * console/API noise policy with a one-file allow-list, JUnit XML + JSON
 * artifacts and screenshots on failure only.
 *
 * THE :8000 BRIDGE (read this before touching anything):
 * the dev app hard-codes `http://localhost:8000/api` (computeBackendUrl in
 * core/api-client.ts - a frozen contract the harness must not edit), while
 * `e2e:up` runs the throwaway backend on E2E_API_PORT (default 8011) so the
 * :8000 dev backend / localhostdb are never touched. Every page therefore
 * rewrites `localhost:8000` -> `localhost:<E2E_API_PORT>` at the request
 * level (puppeteer interception): a transport bridge, exactly the pattern
 * §F uses with a real proxy for the prod-parity pass. Cookies are
 * port-independent on `localhost`, so the session survives the bridge.
 */
import puppeteer from 'puppeteer-core';
import { writeFileSync, mkdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { ADMIN, USER } from '../accounts.mjs';
import {
  API, API_PORT, BASE, SHOTS_DIR, resolveChrome, sleep,
  resolveDbConfig, psqlQuery, assertDbName, STATE_FILE,
} from './config.mjs';
import { EXPECTED_NOISE } from '../expected-noise.mjs';

export { ADMIN, USER };

/** CLI: --suite=<name> (repeatable), --grep=<regex>, --keep-open, --base, --api, --headed. */
export function parseArgs(argv) {
  const opts = {
    suites: [],
    grep: null,
    keepOpen: false,
    headed: false,
    base: BASE,
    api: API,
    checkTimeoutMs: 45_000,
  };
  for (const a of argv) {
    if (a.startsWith('--suite=')) opts.suites.push(a.slice('--suite='.length));
    else if (a.startsWith('--grep=')) opts.grep = new RegExp(a.slice('--grep='.length));
    else if (a === '--keep-open') opts.keepOpen = true;
    else if (a === '--headed') opts.headed = true;
    else if (a.startsWith('--base=')) opts.base = a.slice('--base='.length);
    else if (a.startsWith('--api=')) opts.api = a.slice('--api='.length);
    else if (a.startsWith('--check-timeout=')) opts.checkTimeoutMs = Number(a.slice(15));
    else throw new Error(`unknown argument: ${a}`);
  }
  return opts;
}

function withTimeout(promise, ms, label) {
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(`check '${label}' timed out after ${ms} ms`)), ms);
  });
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}

export const xmlEscape = (s) =>
  String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

export class Runner {
  constructor(opts) {
    this.opts = opts;
    this.results = [];
    this.info = {};
    this.noise = { console: [], api: [] };
    this.currentSuite = '<bootstrap>';
    this.shotsTaken = 0;
    this.maxShots = 25;
    this.dbConfig = null; // lazy: resolved from e2e/.tmp/state.json on first use
    this.startedAt = new Date();
  }

  // --- checks -----------------------------------------------------------------------

  // `timeoutMs` overrides opts.checkTimeoutMs for a single check - the session
  // suite's minute-granularity countdown proof needs more than the global budget.
  async check(name, okOrFn, detail = '', timeoutMs = this.opts.checkTimeoutMs) {
    const t0 = Date.now();
    let ok = false;
    let d = detail;
    try {
      if (typeof okOrFn === 'function') {
        const r = await withTimeout(Promise.resolve().then(okOrFn), timeoutMs, name);
        if (typeof r === 'boolean') ok = r;
        else if (r && typeof r === 'object') {
          ok = !!r.ok;
          if (r.detail) d = r.detail;
        } else ok = !!r;
      } else ok = !!okOrFn;
    } catch (e) {
      d = `threw: ${String(e.message ?? e).slice(0, 240)}`;
      ok = false;
    }
    const ms = Date.now() - t0;
    this.results.push({ suite: this.currentSuite, name, ok, detail: d, ms });
    if (!ok) await this.shootFailure(name);
    console.log(`${ok ? 'PASS' : 'FAIL'} [${this.currentSuite}] ${name}${ok ? '' : ` :: ${d}`}`);
    return ok;
  }

  note(key, value) {
    this.info[key] = value;
  }

  // --- artifacts ----------------------------------------------------------------------

  async shootFailure(name) {
    if (this.shotsTaken >= this.maxShots || !this.page) return;
    this.shotsTaken++;
    const slug = `${this.currentSuite}-${name}`.replace(/[^a-z0-9]+/gi, '-').toLowerCase().slice(0, 60);
    try {
      await this.page.screenshot({ path: join(SHOTS_DIR, `fail-${slug}.png`) });
    } catch {
      /* page gone - the check already failed */
    }
  }

  async shot(name) {
    if (!this.page || this.shotsTaken >= this.maxShots) return;
    this.shotsTaken++;
    try {
      await this.page.screenshot({ path: join(SHOTS_DIR, `${name}.png`) });
    } catch {
      /* non-fatal */
    }
  }

  // --- noise collection -----------------------------------------------------------------

  // NOTE: request interception MUST be enabled before the request handler can
  // continue() anything - without setRequestInterception(true) every continue()
  // rejects and the bridge below silently dies (first live run: zero /api/
  // requests ever reached the backend). Keep the await at the call site.
  async attachPage(page) {
    const suite = this.currentSuite;
    page.on('console', (m) => {
      const t = m.type();
      if (t === 'error' || t === 'warning') {
        let text = m.text().slice(0, 300);
        // "Failed to load resource: ..." carries no URL in the text - append
        // the failing resource URL so hygiene allow-lists can be precise
        // (first live run: the healthz-origin favicon.ico 404 was unattributable).
        if (/Failed to load resource/.test(text)) {
          const loc = m.location();
          text += ` @ ${loc?.url ?? '?'}`;
        }
        this.noise.console.push({ suite, type: t, text });
      }
    });
    page.on('pageerror', (e) => {
      this.noise.console.push({ suite, type: 'pageerror', text: String(e.message ?? e).slice(0, 300) });
    });
    page.on('response', (r) => {
      if (r.url().includes('/api/') && r.status() >= 400) {
        this.noise.api.push({ suite, status: r.status(), url: r.url() });
      }
    });
    await page.setRequestInterception(true);
    // The :8000 -> E2E_API_PORT bridge (see header comment). Every request
    // must be continued explicitly while interception is on.
    page.on('request', (req) => {
      const u = req.url();
      if (u.startsWith('http://localhost:8000/')) {
        req.continue({ url: u.replace('http://localhost:8000', `http://localhost:${API_PORT}`) }).catch(() => {});
      } else {
        req.continue().catch(() => {});
      }
    });
  }

  // --- out-of-band DB access (§E double verification) ------------------------------------

  getDbConfig() {
    if (this.dbConfig) return this.dbConfig;
    let dbName = null;
    try {
      dbName = JSON.parse(readFileSync(STATE_FILE, 'utf8')).db;
    } catch {
      /* stack not managed by e2e:up - fall back to env */
      dbName = process.env.E2E_DB_NAME;
    }
    if (!dbName) throw new Error('no e2e database known (e2e/.tmp/state.json missing) - run `npm run e2e:up`');
    assertDbName(dbName);
    this.dbConfig = resolveDbConfig(dbName);
    if (this.dbConfig.NAME !== dbName) throw new Error(`resolved DB '${this.dbConfig.NAME}' != '${dbName}'`);
    return this.dbConfig;
  }

  dbSql(sql) {
    return psqlQuery(this.getDbConfig(), sql);
  }

  dbCount(table, where = 'true') {
    return Number(this.dbSql(`select count(*) from ${table} where ${where}`));
  }

  /**
   * The DB counterpart of a conditional wait: poll dbCount until `pred` holds
   * or the budget runs out, and return the final count.
   *
   * Why this exists: a write lands in PostgreSQL a beat AFTER the list
   * re-renders (the component updates its model from the form/response before
   * the round trip completes), so an instant dbCount right after a DOM
   * assertion races. Measured in a full live run: "equipment: rename
   * double-verified in DB" failed on an instant read, while the duplicate-name
   * check a few lines later found that very row in the database.
   */
  async waitForDbCount(table, where = 'true', pred = (n) => n > 0, { timeoutMs = 10_000, intervalMs = 250 } = {}) {
    const t0 = Date.now();
    let n = this.dbCount(table, where);
    while (!pred(n) && Date.now() - t0 < timeoutMs) {
      // eslint-disable-next-line no-await-in-loop
      await sleep(intervalMs);
      n = this.dbCount(table, where);
    }
    return n;
  }

  // --- navigation helpers (conditional waits; a bare sleep only lives inside these) ----

  /** Login ON THE BACKEND ORIGIN (known-good quirk: an app-page load without a
   * session triggers readExpirationDate() -> countdown -> forced logout that
   * races the first navigation). Returns the HTTP status.
   *
   * ACCOUNT ISOLATION (probed in prompt 12): the app caches the session
   * identity in localStorage ('type', written by readAccountPrivileges() from
   * the account cookie) and session.service.refresh() prefers that cache over
   * a fresh cookie - readAccountPrivileges() returns early whenever 'type'
   * exists, so a previous account's cache leaks into the next login in the
   * same context (probed: profile-administration and tools canEdit() still
   * saw the PLAIN type after an admin re-login). loginAs() therefore emulates
   * a clean login: wipe the :4200 cache keys and the whole cookie jar first,
   * then PUT /api/login on the backend origin. The pre-login app-page load
   * below has no session (expireSession countdown starts) but the very next
   * goto abandons that page, so the countdown never fires. */
  async loginAs(page, creds) {
    await page.goto(`${this.opts.base}/`, { waitUntil: 'domcontentloaded', timeout: 30_000 }).catch(() => {});
    await page
      .evaluate(() => {
        try {
          localStorage.removeItem('type');
          localStorage.removeItem('expiration');
        } catch {
          /* storage unavailable - the cookie wipe below still isolates */
        }
      })
      .catch(() => {});
    const cookies = await page.cookies().catch(() => []);
    if (cookies.length) await page.deleteCookie(...cookies).catch(() => {});
    await page.goto(`${this.opts.api}/healthz`, { waitUntil: 'domcontentloaded', timeout: 15_000 }).catch(() => {});
    const { status, hasSession } = await page.evaluate(async (e, p) => {
      const r = await fetch('/api/login', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ email: e, password: p, auto_login: false }),
      });
      // 'expiration' is a non-httponly cookie - the cheapest session proof
      return { status: r.status, hasSession: document.cookie.includes('expiration=') };
    }, creds.email, creds.pass);
    // A 200 WITHOUT a session cookie is the 2FA handoff answer (LoginView
    // returns it for every non-superuser while Globals.enforce_2fa): the bare
    // status lied to every suite in the first live run (FEUB "logged in", then
    // 401'd on every call). Fail loudly here instead.
    if (status === 200 && !hasSession) {
      throw new Error(
        `login ${creds.email} answered 200 but set no session cookie - 2FA handoff? ` +
          '(Globals.enforce_2fa must be false in the throwaway DB - e2e/seed.py step 5)',
      );
    }
    return status;
  }

  /** goto with one conditional retry (a cold `ng serve` can reset the first request). */
  async gotoFE(path, { timeout = 60_000 } = {}) {
    for (let i = 0; i < 2; i++) {
      try {
        await this.page.goto(`${this.opts.base}${path}`, { waitUntil: 'networkidle2', timeout });
        return true;
      } catch (e) {
        this.note(`goto${path}_try${i}`, e.message.slice(0, 80));
        // eslint-disable-next-line no-await-in-loop
        await sleep(1500);
      }
    }
    return false;
  }

  /**
   * Visit a route and WAIT for its component selector (conditional, not a
   * fixed sleep). Retries the goto once when the selector never appears
   * (cold lazy-route compile). Throws when the route cannot be reached, so
   * the caller's check fails with a reason instead of passing on an error page.
   */
  async visit(path, { selector, timeoutMs = 20_000 } = {}) {
    const ok = await this.gotoFE(path);
    if (!ok) throw new Error(`goto ${path} failed twice`);
    if (selector) {
      try {
        await this.page.waitForSelector(selector, { timeout: timeoutMs });
      } catch {
        // one conditional retry: cold ng serve may have reset mid-compile
        await this.gotoFE(path);
        await this.page.waitForSelector(selector, { timeout: timeoutMs });
      }
    }
    return this.page;
  }

  /** Run `action` and resolve with the first /api/ response matching `pred`. */
  async waitForApi(action, pred, { timeoutMs = 15_000 } = {}) {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.page.off('response', onResp);
        reject(new Error(`no /api/ response matching predicate within ${timeoutMs} ms`));
      }, timeoutMs);
      const onResp = (r) => {
        if (!r.url().includes('/api/')) return;
        let hit = false;
        try {
          hit = pred(r);
        } catch {
          hit = false;
        }
        if (hit) {
          clearTimeout(timer);
          this.page.off('response', onResp);
          resolve(r);
        }
      };
      this.page.on('response', onResp);
      Promise.resolve(action()).catch(reject);
    });
  }

  async bodyText() {
    return this.page.evaluate(() => document.body.innerText).catch(() => '');
  }
}

// ----------------------------------------------------------------------------------
// api-hygiene (§D11): after every suite, the collected console/pageerror/API
// noise is matched against e2e/expected-noise.mjs. Anything not allow-listed
// fails the run, and the counts are reported (not just a boolean).
// ----------------------------------------------------------------------------------

export async function apiHygiene(runner) {
  runner.currentSuite = 'api-hygiene';
  // Entries may carry `suites`: an allow-listed pattern then only excuses noise
  // from those suites, so a deliberate probe elsewhere can never mask a defect.
  const isAllowed = (text, suite) =>
    EXPECTED_NOISE.some((e) => (!e.suites || e.suites.includes(suite)) && e.pattern.test(text));

  const consoleUniq = [...new Map(runner.noise.console.map((n) => [`${n.type}|${n.text}`, n])).values()];
  const apiUniq = [...new Map(runner.noise.api.map((n) => [`${n.status}|${n.url.replace(/\d+/g, '#')}`, n])).values()];

  const badConsole = consoleUniq.filter((n) => !isAllowed(n.text, n.suite));
  const badApi = apiUniq.filter((n) => !isAllowed(`${n.status} ${n.url}`, n.suite) && !isAllowed(n.url, n.suite));
  const ng0 = consoleUniq.filter((n) => /NG0\d{3}/.test(n.text));

  await runner.check(
    'zero unexpected console errors/warnings/pageerrors (allow-listed noise excepted)',
    badConsole.length === 0,
    badConsole.slice(0, 6).map((n) => `[${n.suite}/${n.type}] ${n.text.slice(0, 120)}`).join(' | ') || '',
  );
  await runner.check(
    'zero unexpected /api/ responses >= 400 (allow-listed excepted)',
    badApi.length === 0,
    badApi.slice(0, 6).map((n) => `${n.status} ${n.url.slice(0, 120)}`).join(' | ') || '',
  );
  await runner.check(
    'zero NG0* framework warnings (dev mode)',
    ng0.length === 0,
    ng0.slice(0, 4).map((n) => n.text.slice(0, 120)).join(' | ') || '',
  );

  runner.note('hygiene.consoleTotal', runner.noise.console.length);
  runner.note('hygiene.consoleUnique', consoleUniq.length);
  runner.note('hygiene.consoleUnexpected', badConsole.length);
  runner.note('hygiene.apiTotal', runner.noise.api.length);
  runner.note('hygiene.apiUnexpected', badApi.length);
  runner.note('hygiene.ng0', ng0.length);
}

function suiteCounts(runner) {
  const counts = {};
  for (const r of runner.results) {
    counts[r.suite] = counts[r.suite] ?? { pass: 0, fail: 0 };
    counts[r.suite][r.ok ? 'pass' : 'fail']++;
  }
  return counts;
}

export function writeReports(runner) {
  mkdirSync(SHOTS_DIR, { recursive: true });
  const pass = runner.results.filter((r) => r.ok);
  const fail = runner.results.filter((r) => !r.ok);

  writeFileSync(
    join(SHOTS_DIR, 'live-sweep-report.json'),
    JSON.stringify(
      {
        startedAt: runner.startedAt.toISOString(),
        durationMs: Date.now() - runner.startedAt.getTime(),
        pass: pass.length,
        fail: fail.length,
        failures: fail,
        perSuite: suiteCounts(runner),
        info: runner.info,
        consoleNoise: runner.noise.console,
        apiNoise: runner.noise.api,
      },
      null,
      1,
    ),
  );

  const suites = [...new Set(runner.results.map((r) => r.suite))];
  const totalMs = Date.now() - runner.startedAt.getTime();
  const xml = [
    `<testsuites name="e2e-live" tests="${runner.results.length}" failures="${fail.length}" time="${(totalMs / 1000).toFixed(1)}">`,
    ...suites.map((s) => {
      const rs = runner.results.filter((r) => r.suite === s);
      const f = rs.filter((r) => !r.ok);
      const ms = rs.reduce((a, r) => a + r.ms, 0);
      return [
        `  <testsuite name="${xmlEscape(s)}" tests="${rs.length}" failures="${f.length}" time="${(ms / 1000).toFixed(1)}">`,
        ...rs.map(
          (r) =>
            `    <testcase classname="e2e.${xmlEscape(s)}" name="${xmlEscape(r.name)}" time="${(r.ms / 1000).toFixed(3)}">` +
            (r.ok ? '' : `      <failure message="${xmlEscape(r.detail || 'failed')}">${xmlEscape(r.detail || '')}</failure>`) +
            `    </testcase>`,
        ),
        `  </testsuite>`,
      ].join('\n');
    }),
    `</testsuites>`,
  ].join('\n');
  writeFileSync(join(SHOTS_DIR, 'report.xml'), `${xml}\n`);
}

// ----------------------------------------------------------------------------------
// Summary block (< ~40 lines): PASS/FAIL, per-suite counts, slowest 5, info.
// ----------------------------------------------------------------------------------

export function printSummary(runner) {
  const pass = runner.results.filter((r) => r.ok).length;
  const fail = runner.results.length - pass;
  console.log('\n================ live-sweep summary ================');
  console.log(`PASS=${pass} FAIL=${fail}  (${runner.results.length} checks, ${((Date.now() - runner.startedAt.getTime()) / 1000).toFixed(0)} s)`);
  for (const [s, c] of Object.entries(suiteCounts(runner))) {
    console.log(`  ${s.padEnd(18)} pass=${c.pass} fail=${c.fail}`);
  }
  const slowest = [...runner.results].sort((a, b) => b.ms - a.ms).slice(0, 5);
  console.log('slowest checks:');
  for (const r of slowest) console.log(`  ${(r.ms / 1000).toFixed(1)}s  [${r.suite}] ${r.name}`);
  if (fail) {
    console.log('failures:');
    for (const r of runner.results.filter((x) => !x.ok)) console.log(`  [${r.suite}] ${r.name} :: ${r.detail}`);
  }
  const infoKeys = Object.keys(runner.info);
  if (infoKeys.length) console.log(`info notes: ${infoKeys.length} (see live-sweep-report.json)`);
  console.log('=====================================================');
}

// ----------------------------------------------------------------------------------
// The run itself: per-suite browser contexts, hard per-check timeouts, filters.
// ----------------------------------------------------------------------------------

export async function runSuites(suiteDefs, opts) {
  const chrome = typeof opts.chrome === 'string' ? opts.chrome : resolveChrome();
  if (typeof chrome !== 'string') throw new Error(chrome.error);

  const runner = new Runner(opts);
  mkdirSync(SHOTS_DIR, { recursive: true });

  const selected = suiteDefs.filter(
    (s) =>
      (opts.suites.length === 0 || opts.suites.includes(s.name)) &&
      (!opts.grep || opts.grep.test(s.name)),
  );
  if (!selected.length) {
    throw new Error(`no suite matches the filter (available: ${suiteDefs.map((s) => s.name).join(', ')})`);
  }

  const browser = await puppeteer.launch({
    executablePath: chrome,
    headless: opts.headed ? false : 'new',
    args: ['--no-sandbox', '--disable-dev-shm-usage'],
  });

  try {
    for (const suite of selected) {
      runner.currentSuite = suite.name;
      console.log(`\n--- suite ${suite.name} ---`);
      // Per-suite context: admin/plain-user cookies cannot leak between suites.
      const context = await browser.createBrowserContext();
      const page = await context.newPage();
      await page.setViewport({ width: 1600, height: 900 });
      runner.page = page;
      runner.context = context;
      await runner.attachPage(page);
      try {
        await suite.run(runner);
      } catch (e) {
        runner.results.push({
          suite: suite.name,
          name: '<suite crashed>',
          ok: false,
          detail: String(e.message ?? e).slice(0, 300),
          ms: 0,
        });
        console.log(`FAIL [${suite.name}] <suite crashed> :: ${e.message}`);
      }
      if (!opts.keepOpen) await context.close().catch(() => {});
    }

    // api-hygiene always runs last, over everything collected.
    await apiHygiene(runner);
  } finally {
    if (!opts.keepOpen) await browser.close().catch(() => {});
  }

  writeReports(runner);
  printSummary(runner);
  runner.exitCode = runner.results.some((r) => !r.ok) ? 1 : 0;
  return runner;
}