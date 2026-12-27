#!/usr/bin/env node
/**
 * `npm run e2e:up` / `npm run e2e:down` - the throwaway-stack lifecycle
 * (prompt 12 §A). Owns the whole run: a per-run `azura_fe_e2e_*` database,
 * the Django backend on E2E_API_PORT and `ng serve` on E2E_FE_PORT, with
 * pidfiles, logs in e2e/.tmp/ and a teardown that proves nothing is left.
 *
 * SAFETY RAILS (mirror backend/tests/conftest.py):
 *   - every db name passes assertDbName() (prefix ^azura_fe_e2e_[a-z0-9_]+$
 *     and the forbidden set) before ANY create/drop/migrate/seed touches it;
 *   - the resolved DATABASES['default'] is printed and read back BEFORE the
 *     first write (backend prompts/03 §3);
 *   - `dropdb --if-exists` is only ever called on prefix-matching names;
 *   - the :8000 dev backend is never touched - this stack uses its own ports
 *     and points at its own database;
 *   - SIGINT/SIGTERM run the same teardown as `e2e:down`.
 *
 * `up` calls the doctor first and aborts on any failure (§G).
 */
import { spawn, spawnSync } from 'node:child_process';
import { closeSync, mkdirSync, openSync, readFileSync, rmSync, writeFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { ADMIN, USER } from './accounts.mjs';
import {
  API, API_PORT, BASE, BE_PY, BE_ROOT, E2E_DIR, FE_PORT, FE_ROOT, STATE_FILE,
  SHOTS_DIR, TMP_DIR, assertDbName, createdb, dropdb, listE2eDatabases,
  portInUse, resolveDbConfig, runDbName, sleep,
} from './lib/config.mjs';

const cmd = process.argv[2];

function log(msg) {
  console.log(`[stack ${new Date().toISOString().slice(11, 19)}] ${msg}`);
}

function die(msg) {
  console.error(`[stack] FATAL: ${msg}`);
  process.exit(1);
}

function e2eEnv(dbName) {
  return {
    ...process.env,
    PYTHONPATH: BE_ROOT,
    DJANGO_SETTINGS_MODULE: 'backend.settings.e2e',
    AZURA_E2E_DB_NAME: dbName,
  };
}

function readState() {
  try {
    return JSON.parse(readFileSync(STATE_FILE, 'utf8'));
  } catch {
    return null;
  }
}

function writeState(patch) {
  const state = { ...(readState() ?? {}), ...patch };
  writeFileSync(STATE_FILE, `${JSON.stringify(state, null, 1)}\n`);
  return state;
}

/** Poll `fn` until truthy or the bounded budget runs out. Returns the value. */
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

async function httpOk(url, timeoutMs = 3000) {
  try {
    const r = await fetch(url, { signal: AbortSignal.timeout(timeoutMs) });
    return r.status;
  } catch {
    return null;
  }
}

// ----------------------------------------------------------------------------------
// e2e:up
// ----------------------------------------------------------------------------------

async function up() {
  mkdirSync(TMP_DIR, { recursive: true });
  mkdirSync(SHOTS_DIR, { recursive: true });

  // 0. preflight - abort on any doctor failure (§G).
  log('preflight: e2e/doctor.mjs');
  const doc = spawnSync(process.execPath, [join(E2E_DIR, 'doctor.mjs')], { stdio: 'inherit' });
  if (doc.status !== 0) die('doctor failed - fix the listed problems first');

  // 1. the throwaway database name (one per run, guard-enforced).
  const dbName = runDbName();
  assertDbName(dbName);
  log(`throwaway database: ${dbName}`);

  // 2. resolve + PRINT the config before the first write (prompts/03 §3).
  const dbConfig = resolveDbConfig(dbName);
  log(`resolved DATABASES['default'] BEFORE first write: ${JSON.stringify(dbConfig)}`);
  if (dbConfig.NAME !== dbName) die(`settings chain broken: resolved NAME '${dbConfig.NAME}' != '${dbName}'`);

  // 3. stale-run cleanup + create (dropdb is --if-exists and prefix-guarded).
  dropdb(dbConfig, dbName);
  createdb(dbConfig, dbName);
  // State FIRST: if anything below fails, teardown still knows what to drop.
  writeState({ db: dbName, apiPort: API_PORT, fePort: FE_PORT, startedAt: new Date().toISOString() });
  log('database created');

  try {
    // 4. migrate (expect 14 migrations, ~40 s).
    log('migrating...');
    const mig = spawnSync(BE_PY, ['manage.py', 'migrate', '--no-input'], {
      cwd: BE_ROOT, env: e2eEnv(dbName), encoding: 'utf8', timeout: 300_000,
    });
    writeFileSync(join(TMP_DIR, 'migrate.log'), `${mig.stdout}\n${mig.stderr}`);
    if (mig.status !== 0) die(`migrate failed (${mig.status}) - see e2e/.tmp/migrate.log`);
    log(`migrate ok: ${(mig.stdout.match(/Applied \d+ migrations?/) || ['(see log)'])[0]}`);

    // 5. fixtures (static base) + seed (re-stamp, DST item, availability, counts).
    log('loading fixtures.json...');
    const fix = spawnSync(BE_PY, ['manage.py', 'loaddata', join(E2E_DIR, 'fixtures.json')], {
      cwd: BE_ROOT, env: e2eEnv(dbName), encoding: 'utf8', timeout: 120_000,
    });
    writeFileSync(join(TMP_DIR, 'loaddata.log'), `${fix.stdout}\n${fix.stderr}`);
    if (fix.status !== 0) die(`loaddata failed (${fix.status}) - see e2e/.tmp/loaddata.log`);
    log((fix.stdout.split('\n').find((l) => l.includes('Installed')) || 'fixtures loaded').trim());

    log('seeding...');
    const seed = spawnSync(BE_PY, [join(E2E_DIR, 'seed.py')], {
      cwd: BE_ROOT, env: e2eEnv(dbName), encoding: 'utf8', timeout: 120_000,
    });
    writeFileSync(join(TMP_DIR, 'seed.log'), `${seed.stdout}\n${seed.stderr}`);
    process.stdout.write(seed.stdout);
    if (seed.status !== 0) die(`seed failed (${seed.status}) - see e2e/.tmp/seed.log`);

    // 6. backend on E2E_API_PORT with the e2e settings (pidfile + log).
    const apiFd = openSync(join(TMP_DIR, 'api.log'), 'w');
    const apiProc = spawn(BE_PY, ['manage.py', 'runserver', String(API_PORT), '--noreload'], {
      cwd: BE_ROOT, env: e2eEnv(dbName), detached: true, stdio: ['ignore', apiFd, apiFd],
    });
    closeSync(apiFd);
    apiProc.unref();
    writeState({ apiPid: apiProc.pid });
    log(`backend started (pid ${apiProc.pid}) on :${API_PORT}, log e2e/.tmp/api.log`);

    // 7. healthz poll (bounded: 60 x 500 ms).
    await poll('backend /healthz', async () => (await httpOk(`${API}/healthz`, 2000)) === 200, {
      tries: 60, intervalMs: 500,
    });
    log('backend /healthz -> 200');

    // 8. ng serve (development configuration), log to e2e/.tmp/ng-serve.log.
    const ngFd = openSync(join(TMP_DIR, 'ng-serve.log'), 'w');
    const ngBin = join(FE_ROOT, 'node_modules', '.bin', 'ng');
    const ngProc = spawn(ngBin, ['serve', '--port', String(FE_PORT)], {
      cwd: FE_ROOT, detached: true, stdio: ['ignore', ngFd, ngFd],
    });
    closeSync(ngFd);
    ngProc.unref();
    writeState({ fePid: ngProc.pid });
    log(`ng serve started (pid ${ngProc.pid}) on :${FE_PORT}, log e2e/.tmp/ng-serve.log`);

    // Cold compiles can take a minute; poll until the root answers (bounded 240 s).
    await poll('frontend root', async () => {
      const s = await httpOk(BASE, 3000);
      return s !== null && s < 500;
    }, { tries: 240, intervalMs: 1000 });
    log('frontend answering');

    // 9. summary.
    log('stack is UP:');
    log(`  database : ${dbName} on ${dbConfig.HOST} (throwaway - dropped by e2e:down)`);
    log(`  api      : ${API}  (pid ${apiProc.pid})`);
    log(`  frontend : ${BASE}  (pid ${ngProc.pid})`);
    log(`  accounts : ${ADMIN.email} (admin) / ${USER.email} (plain user)`);
    log('  NOTE: the :8000 dev backend, if running, points at a DIFFERENT database (localhostdb).');
  } catch (e) {
    log(`up failed after partial provisioning: ${e.message}`);
    log('running teardown so no process/database is left behind...');
    await down();
    process.exit(1);
  }
}

// ----------------------------------------------------------------------------------
// e2e:down - stops both processes (pidfile first, then a pkill scoped to the
// EXACT port argument - never a broad pattern), drops the run's database,
// removes e2e/.tmp/ and proves via pg_database that nothing azura_fe_e2e_*
// is left. Safe to run with no state (idempotent).
// ----------------------------------------------------------------------------------

function killPid(pid, label) {
  if (!pid) return;
  for (const sig of ['SIGTERM', 'SIGKILL']) {
    try {
      // detached:true made the child a process-group leader: kill the group so
      // ng serve's esbuild workers die with it.
      process.kill(-pid, sig);
    } catch {
      try {
        process.kill(pid, sig);
      } catch {
        /* already gone */
      }
    }
  }
  log(`stopped ${label} (pid ${pid})`);
}

async function down() {
  const state = readState();
  let failures = 0;

  // 1. processes: pidfiles first...
  if (state) {
    killPid(state.fePid, 'ng serve');
    killPid(state.apiPid, 'backend runserver');
  }

  // ...then a port-scoped pkill fallback (exact argument, never broad).
  for (const pattern of [`runserver ${API_PORT}`, `ng serve --port ${FE_PORT}`]) {
    spawnSync('pkill', ['-f', pattern]);
  }

  // 2. ports actually released (bounded).
  for (const [label, port] of [['api', API_PORT], ['frontend', FE_PORT]]) {
    let busy = false;
    for (let i = 0; i < 20; i++) {
      // eslint-disable-next-line no-await-in-loop
      busy = await portInUse(port);
      if (!busy) break;
      // eslint-disable-next-line no-await-in-loop
      await sleep(500);
    }
    if (busy) {
      failures++;
      console.error(`[stack] FAIL: :${port} (${label}) still occupied after teardown`);
    } else {
      log(`port :${port} (${label}) released`);
    }
  }

  // 3. the run's database (prefix-guarded inside dropdb).
  if (state?.db) {
    try {
      const dbConfig = resolveDbConfig(state.db);
      dropdb(dbConfig, state.db);
      log(`dropped database ${state.db}`);
    } catch (e) {
      failures++;
      console.error(`[stack] FAIL: dropping ${state.db}: ${e.message}`);
    }
  } else {
    log('no state file - nothing to drop');
  }

  // 4. remove e2e/.tmp/.
  rmSync(TMP_DIR, { recursive: true, force: true });
  log('removed e2e/.tmp/');

  // 5. teardown proof: no azura_fe_e2e_* database may remain anywhere.
  //    The resolved name stays prefix-compliant (the settings chain may
  //    validate AZURA_E2E_DB_NAME), but psql must CONNECT to a database that
  //    exists - the proof query targets pg_database. Measured failure: the
  //    first version connected to the never-created 'azura_fe_e2e_proof'
  //    itself and the proof errored with "database ... does not exist".
  //
  //    Before proving, sweep the strays: a run that died without teardown
  //    (kill -9, a cancelled CI job, a power loss) leaves its azura_fe_e2e_*
  //    behind, and the proof alone would then fail with no way out but hand-
  //    written psql. Every such name is by construction a throwaway - dropdb
  //    re-runs assertDbName() (prefix + forbidden list) - so dropping them
  //    stays inside the safety rails. E2E_KEEP_STRAY_DBS=1 leaves them alone,
  //    e.g. when a second run is deliberately in flight on the same server.
  try {
    const proofConfig = { ...resolveDbConfig('azura_fe_e2e_proof'), NAME: 'postgres' };
    const strays = listE2eDatabases(proofConfig);
    if (strays.length && process.env.E2E_KEEP_STRAY_DBS === '1') {
      log(`keeping stray database(s) because E2E_KEEP_STRAY_DBS=1: ${strays.join(', ')}`);
    } else {
      for (const name of strays) {
        try {
          dropdb(proofConfig, name);
          log(`dropped stray database ${name} (left by a run that never tore down)`);
        } catch (e) {
          failures++;
          console.error(`[stack] FAIL: dropping stray ${name}: ${e.message}`);
        }
      }
    }
    const left = process.env.E2E_KEEP_STRAY_DBS === '1' ? [] : listE2eDatabases(proofConfig);
    if (left.length) {
      failures++;
      console.error(`[stack] FAIL: databases still present: ${left.join(', ')}`);
    } else {
      log("pg_database proof: select datname ... like 'azura_fe_e2e_%' -> (empty)");
    }
  } catch (e) {
    failures++;
    console.error(`[stack] FAIL: teardown proof query failed: ${e.message}`);
  }

  if (existsSync(STATE_FILE)) rmSync(STATE_FILE, { force: true });
  if (failures) {
    console.error(`[stack] teardown finished with ${failures} FAILURE(S)`);
    process.exitCode = 1;
  } else {
    log('teardown complete - stack is DOWN and nothing is left behind');
  }
}

// ----------------------------------------------------------------------------------
// dispatch + signals
// ----------------------------------------------------------------------------------

if (cmd === 'up') {
  // Teardown on Ctrl-C / kill too (§What NOT to do).
  for (const sig of ['SIGINT', 'SIGTERM']) {
    process.on(sig, async () => {
      console.error(`\n[stack] ${sig} received - tearing down...`);
      await down();
      process.exit(130);
    });
  }
  await up();
} else if (cmd === 'down') {
  await down();
} else {
  console.error('usage: node e2e/stack.mjs up|down');
  process.exit(2);
}