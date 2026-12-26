/**
 * Shared configuration for the live-backend e2e harness (prompt 12).
 *
 * Everything the doctor, the stack lifecycle and the suites need to agree on
 * lives here: paths, ports, the throwaway-database name guards, Chrome
 * resolution and the read-only resolution of the Django database config
 * through the `backend.settings.e2e` flavour (§A option 1).
 *
 * SAFETY: nothing in this harness may ever create, drop, migrate or write a
 * database outside the `azura_fe_e2e_*` prefix, and never one of the
 * FORBIDDEN names (mirrors backend/tests/conftest.py philosophy).
 */
import { existsSync, readdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import { connect } from 'node:net';
import { Browser, computeExecutablePath, detectBrowserPlatform } from '@puppeteer/browsers';

export const E2E_DIR = dirname(dirname(fileURLToPath(import.meta.url))); // <repo>/frontend/e2e
export const FE_ROOT = dirname(E2E_DIR); // <repo>/frontend
export const BE_ROOT = join(FE_ROOT, '..', 'backend'); // <repo>/backend
export const BE_PY = join(BE_ROOT, '.venv', 'bin', 'python');

export const TMP_DIR = join(E2E_DIR, '.tmp');
export const SHOTS_DIR = join(E2E_DIR, 'shots');
export const STATE_FILE = join(TMP_DIR, 'state.json');

export const API_PORT = Number(process.env.E2E_API_PORT || 8011);
export const FE_PORT = Number(process.env.E2E_FE_PORT || 4200);
export const BASE = process.env.E2E_FRONTEND || `http://localhost:${FE_PORT}`;
export const API = process.env.E2E_BACKEND || `http://localhost:${API_PORT}`;

/** The frontend origin the dev CORS list must contain (preflight assertion). */
export const FE_ORIGIN = new URL(BASE).origin;

// ----------------------------------------------------------------------------------
// Database name guards (prompt 12 §A). One name per run, always prefixed.
// ----------------------------------------------------------------------------------

export const DB_PREFIX = 'azura_fe_e2e_';
export const DB_NAME_RE = /^azura_fe_e2e_[a-z0-9_]+$/;

/** Mirrors backend/tests/conftest.py FORBIDDEN_TEST_DB_NAMES + the prompt's additions. */
export const FORBIDDEN_DB_NAMES = new Set([
  'localhostdb',
  'azura_scratch',
  'azura_prodcopy',
  'postgres',
  'template0',
  'template1',
  'azura_scratch_test',
]);

/** Build the per-run database name; refuse anything that would escape the prefix. */
export function runDbName(pid = process.pid) {
  const name = `${DB_PREFIX}${String(pid).toLowerCase().replace(/[^a-z0-9_]/g, '_')}`;
  assertDbName(name);
  if (name.length > 63) throw new Error(`e2e db name too long for PostgreSQL: ${name}`);
  return name;
}

/** The single guard every create/drop/migrate/loaddata path must pass through. */
export function assertDbName(name) {
  if (!DB_NAME_RE.test(name)) {
    throw new Error(
      `refusing to touch database '${name}': must match ${DB_NAME_RE} (throwaway e2e databases only)`,
    );
  }
  if (FORBIDDEN_DB_NAMES.has(name)) {
    throw new Error(`refusing to touch database '${name}': it is on the forbidden list`);
  }
}

// ----------------------------------------------------------------------------------
// Django config resolution (read-only): the DATABASES dict and the CORS list,
// printed before the first write, exactly as backend prompts/03 §3 requires.
// ----------------------------------------------------------------------------------

/** Run a python one-liner inside the backend venv with the e2e flavour selected. */
export function backendPy(code, { dbName, cwd = BE_ROOT } = {}) {
  const env = {
    ...process.env,
    PYTHONPATH: BE_ROOT,
    DJANGO_SETTINGS_MODULE: 'backend.settings.e2e',
  };
  if (dbName) env.AZURA_E2E_DB_NAME = dbName;
  const r = spawnSync(BE_PY, ['-c', code], { cwd, env, encoding: 'utf8', timeout: 60_000 });
  if (r.status !== 0) {
    throw new Error(`backend python failed (${r.status}): ${r.stderr || r.stdout}`);
  }
  return r.stdout.trim();
}

/** Resolve DATABASES['default'] for the given throwaway db name. */
export function resolveDbConfig(dbName) {
  const out = backendPy(
    "import json; from django.conf import settings; print(json.dumps(settings.DATABASES['default']))",
    { dbName },
  );
  return JSON.parse(out.split('\n').pop());
}

/** Resolve CORS_ALLOWED_ORIGINS under the e2e flavour (dev chain -> settings_local). */
export function resolveCorsOrigins() {
  const out = backendPy(
    "import json; from django.conf import settings; print(json.dumps(getattr(settings, 'CORS_ALLOWED_ORIGINS', [])))",
  );
  return JSON.parse(out.split('\n').pop());
}

// ----------------------------------------------------------------------------------
// psql / createdb / dropdb helpers (connection params come from the resolved
// Django config, never hard-coded here).
// ----------------------------------------------------------------------------------

export function pgEnv(dbConfig) {
  return { ...process.env, PGPASSWORD: String(dbConfig.PASSWORD ?? '') };
}

export function psqlQuery(dbConfig, sql) {
  const r = spawnSync(
    'psql',
    // -d is MANDATORY: without it psql connects to the database named after
    // the USER ('postgres'), which exists but has none of the app tables -
    // the first live run failed every dbCount with "relation ... does not
    // exist" because of exactly this missing flag.
    ['-h', dbConfig.HOST, '-U', dbConfig.USER, '-d', dbConfig.NAME, '-Atc', sql],
    { env: pgEnv(dbConfig), encoding: 'utf8', timeout: 30_000 },
  );
  if (r.status !== 0) throw new Error(`psql failed (${r.status}): ${r.stderr}`);
  return r.stdout.trim();
}

export function createdb(dbConfig, name) {
  assertDbName(name);
  const r = spawnSync('createdb', ['-h', dbConfig.HOST, '-U', dbConfig.USER, name], {
    env: pgEnv(dbConfig), encoding: 'utf8', timeout: 60_000,
  });
  if (r.status !== 0) throw new Error(`createdb failed (${r.status}): ${r.stderr}`);
}

export function dropdb(dbConfig, name) {
  assertDbName(name);
  const r = spawnSync('dropdb', ['--if-exists', '-h', dbConfig.HOST, '-U', dbConfig.USER, name], {
    env: pgEnv(dbConfig), encoding: 'utf8', timeout: 60_000,
  });
  if (r.status !== 0) throw new Error(`dropdb failed (${r.status}): ${r.stderr}`);
}

/** Any azura_fe_e2e_* databases still present on the server (teardown proof). */
export function listE2eDatabases(dbConfig) {
  return psqlQuery(dbConfig, "select datname from pg_database where datname like 'azura_fe_e2e_%'")
    .split('\n')
    .filter(Boolean);
}

// ----------------------------------------------------------------------------------
// Chrome resolution: E2E_CHROME wins, else the newest Chrome-for-Testing under
// the puppeteer cache (the same resolution scripts/run-tests.mjs uses). Read-only:
// the doctor reports, it never downloads.
// ----------------------------------------------------------------------------------

export function resolveChrome() {
  if (process.env.E2E_CHROME) {
    return existsSync(process.env.E2E_CHROME)
      ? process.env.E2E_CHROME
      : { error: `E2E_CHROME=${process.env.E2E_CHROME} does not exist` };
  }
  const cacheDir =
    process.env.FRONTEND_CHROME_DIR ??
    join(process.env.HOME ?? process.env.USERPROFILE ?? '.', '.cache', 'puppeteer');
  const chromeRoot = join(cacheDir, Browser.CHROME);
  if (!existsSync(chromeRoot)) {
    return { error: `no Chrome under ${chromeRoot}; run 'npm run test' once (it downloads Chrome) or set E2E_CHROME` };
  }
  const platform = detectBrowserPlatform();
  const prefix = `${platform}-`;
  const buildIds = readdirSync(chromeRoot)
    .filter((n) => n.startsWith(prefix))
    .map((n) => n.slice(prefix.length))
    .sort((a, b) => b.localeCompare(a, undefined, { numeric: true }));
  for (const buildId of buildIds) {
    try {
      const execPath = computeExecutablePath({ browser: Browser.CHROME, platform, buildId, cacheDir });
      if (existsSync(execPath)) return execPath;
    } catch {
      // malformed entry - skip
    }
  }
  return { error: `no usable Chrome executable under ${chromeRoot}; set E2E_CHROME` };
}

/** True when something is listening on localhost:port (used for the port checks). */
export function portInUse(port) {
  return new Promise((resolve) => {
    const sock = connect({ host: '127.0.0.1', port });
    const done = (v) => { sock.destroy(); resolve(v); };
    sock.setTimeout(1500, () => done(false));
    sock.on('connect', () => done(true));
    sock.on('error', () => done(false));
  });
}

export function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}