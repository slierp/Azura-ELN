#!/usr/bin/env node
/**
 * `npm run e2e:doctor` - read-only preflight for the live-backend suite
 * (prompt 12 §G). Exits non-zero with an actionable message per failed check;
 * `e2e:up` calls this first and aborts on any failure. Touches nothing: no
 * database is created, no process is started.
 *
 * Checks, in order:
 *   1. .nenv active, node v26.x, puppeteer-core installed
 *   2. Chrome binary resolves (E2E_CHROME or the puppeteer cache)
 *   3. psql/createdb/dropdb on PATH and a real `select 1` succeeds
 *   4. backend venv exists and Django imports
 *   5. settings_local.py COOKIE literals == src/app/app.environment.core.ts
 *   6. resolved e2e DB name passes prefix + forbidden guards (prints the dict)
 *   7. E2E_API_PORT / E2E_FE_PORT free (or report what holds them)
 *   8. dev CORS list contains the frontend origin (+ live OPTIONS preflight
 *      when a backend is already up on E2E_API_PORT)
 */
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import {
  BE_PY, BE_ROOT, FE_ROOT, API_PORT, FE_PORT, BASE, FE_ORIGIN, API,
  resolveDbConfig, resolveCorsOrigins, resolveChrome, portInUse, pgEnv,
} from './lib/config.mjs';

const require = createRequire(join(FE_ROOT, 'package.json'));
let failures = 0;

function ok(msg) { console.log(`  OK   ${msg}`); }
function fail(msg) { failures++; console.log(`  FAIL ${msg}`); }

function check(label, fn) {
  console.log(`\n[${label}]`);
  try {
    fn();
  } catch (e) {
    fail(e.message);
  }
}

// --- 1. nodeenv + node version + puppeteer-core -----------------------------------
check('nodeenv / node / puppeteer-core', () => {
  if (!process.execPath.includes('.nenv')) {
    fail(`node is ${process.execPath}, not inside .nenv - run: source .nenv/bin/activate`);
  } else ok(`node ${process.version} from .nenv`);
  if (!/^v26\./.test(process.version)) fail(`node is ${process.version}, expected v26.x (.nenv)`);
  else ok('node major = 26');
  try {
    require.resolve('puppeteer-core');
    ok('puppeteer-core installed');
  } catch {
    fail('puppeteer-core missing - run npm ci in frontend/');
  }
});

// --- 2. Chrome binary ---------------------------------------------------------------
check('Chrome binary', () => {
  const resolved = resolveChrome();
  if (typeof resolved === 'string') ok(resolved);
  else fail(resolved.error);
});

// --- 3. postgres client tools --------------------------------------------------------
check('psql / createdb / dropdb on PATH', () => {
  for (const tool of ['psql', 'createdb', 'dropdb']) {
    const r = spawnSync('which', [tool], { encoding: 'utf8' });
    if (r.status !== 0) fail(`${tool} not on PATH (install postgresql-client)`);
    else ok(`${tool} -> ${r.stdout.trim()}`);
  }
});

// --- 4. backend venv + Django import ------------------------------------------------
check('backend venv + Django', () => {
  if (!existsSync(BE_PY)) fail(`backend venv missing: ${BE_PY}`);
  else {
    const r = spawnSync(BE_PY, ['-c', 'import django; print(django.get_version())'], {
      cwd: BE_ROOT, encoding: 'utf8', timeout: 30_000,
    });
    if (r.status !== 0) fail(`django import failed: ${r.stderr}`);
    else ok(`Django ${r.stdout.trim()} at ${BE_PY}`);
  }
});

// --- 5. cookie literal alignment ----------------------------------------------------
check('COOKIE literals: settings_local.py == app.environment.core.ts', () => {
  const ts = readFileSync(join(FE_ROOT, 'src/app/app.environment.core.ts'), 'utf8');
  const py = readFileSync(join(BE_ROOT, 'backend/settings_local.py'), 'utf8');
  // settings_local re-assigns some names (COOKIE_VALUE appears twice); python
  // semantics = last assignment wins, so take the LAST match per key. The TS
  // side is an object literal (`COOKIE: '...'`), the py side an assignment
  // (`COOKIE = '...'`) - accept both spellings.
  const lastAssign = (text, key) => {
    const re = new RegExp(`^\\s*${key}\\s*[:=]\\s*['\"]([^'\"]+)['\"]`, 'gm');
    let last = null;
    let m;
    while ((m = re.exec(text)) !== null) last = m[1];
    return last;
  };
  for (const key of ['COOKIE', 'COOKIE_VALUE', 'COOKIE_VALUE_STAFF', 'COOKIE_VALUE_ADMIN']) {
    const fe = lastAssign(ts, key);
    const be = lastAssign(py, key);
    if (fe === null) fail(`${key} not found in app.environment.core.ts`);
    else if (be === null) fail(`${key} not found in settings_local.py - privilege gating would fail silently`);
    else if (fe !== be) fail(`${key} mismatch: frontend='${fe}' backend='${be}' - client-side privilege gating fails silently`);
    else ok(`${key} aligned ('${fe}')`);
  }
});

// --- 6. resolved e2e DB name guards + connectivity ----------------------------------
check('e2e DB name guards + resolved DATABASES', () => {
  const probeName = 'azura_fe_e2e_doctor';
  const dbConfig = resolveDbConfig(probeName);
  console.log(`       resolved DATABASES['default'] for '${probeName}': ${JSON.stringify(dbConfig)}`);
  if (dbConfig.NAME !== probeName) fail(`resolved NAME '${dbConfig.NAME}' != '${probeName}'`);
  else ok(`NAME resolves to ${dbConfig.NAME} on ${dbConfig.HOST}`);
  if (['localhostdb', 'azura_scratch', 'azura_prodcopy'].includes(dbConfig.NAME)) {
    fail('resolved to a real database - settings chain broken');
  }
  const r = spawnSync(
    'psql', ['-h', dbConfig.HOST, '-U', dbConfig.USER, '-Atc', 'select 1'],
    { env: pgEnv(dbConfig), encoding: 'utf8', timeout: 15_000 },
  );
  if (r.status !== 0 || r.stdout.trim() !== '1') fail(`psql select 1 failed: ${r.stderr}`);
  else ok('psql select 1 -> 1');
});

// --- 7. ports free --------------------------------------------------------------------
console.log('\n[ports]');
for (const [label, port] of [['E2E_API_PORT', API_PORT], ['E2E_FE_PORT', FE_PORT]]) {
  const busy = await portInUse(port);
  if (!busy) ok(`${label}=${port} free`);
  else {
    const lsof = spawnSync('lsof', ['-i', `:${port}`, '-P', '-n'], { encoding: 'utf8' });
    fail(`${label}=${port} is occupied:\n       ${(lsof.stdout || '').split('\n').slice(0, 4).join('\n       ')}`);
  }
}

// --- 8. CORS --------------------------------------------------------------------------
check('CORS: dev list contains the frontend origin', () => {
  const origins = resolveCorsOrigins();
  console.log(`       CORS_ALLOWED_ORIGINS = ${JSON.stringify(origins)}`);
  if (!origins.includes(FE_ORIGIN)) {
    fail(`${FE_ORIGIN} not in AZURA_CORS_ALLOWED_ORIGINS (dev.py default must include it)`);
  } else ok(`${FE_ORIGIN} allowed with credentials`);
});

// Live preflight when a backend is already up (the §Verified-facts correction:
// the dev flavour DOES serve CORS headers - prove it instead of arguing).
console.log('\n[live CORS preflight (only when a backend is up)]');
{
  const up = await portInUse(API_PORT);
  if (!up) {
    console.log('  SKIP  no backend on E2E_API_PORT - start one with `npm run e2e:up` and re-run for the live probe');
  } else {
    try {
      const res = await fetch(`${API}/api/login`, {
        method: 'OPTIONS',
        headers: { Origin: FE_ORIGIN, 'Access-Control-Request-Method': 'PUT' },
        signal: AbortSignal.timeout(5000),
      });
      const acao = res.headers.get('access-control-allow-origin');
      const acac = res.headers.get('access-control-allow-credentials');
      if (acao === FE_ORIGIN && acac === 'true') ok(`preflight: allow-origin=${acao} allow-credentials=${acac}`);
      else fail(`preflight headers wrong: allow-origin=${acao} allow-credentials=${acac}`);
    } catch (e) {
      fail(`preflight request failed: ${e.message}`);
    }
  }
}

console.log(`\ndoctor: ${failures === 0 ? 'ALL CHECKS PASSED' : `${failures} FAILURE(S)`} (app under test: ${BASE}, api: ${API})`);
process.exitCode = failures === 0 ? 0 : 1;