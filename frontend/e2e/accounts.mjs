/**
 * The throwaway accounts the live suite logs in with (prompt 12 §C).
 *
 * Both exist in `e2e/fixtures.json` (password hashes included on purpose, so
 * `loaddata` into the throwaway DB is enough) and are referenced by BOTH the
 * seeder (`e2e/seed.py` asserts they exist) and the suites. Never reuse a real
 * account here; these are local-only logins on a database that is dropped at
 * teardown.
 */
export const ADMIN = {
  email: process.env.E2E_ADMIN_EMAIL || 'fe-probe@azura.local',
  pass: process.env.E2E_ADMIN_PASS || 'Probe!2026tmp',
  name: 'FEPA',
};

export const USER = {
  email: process.env.E2E_USER_EMAIL || 'fe-user@azura.local',
  pass: process.env.E2E_USER_PASS || 'User!2026tmp',
  name: 'FEUB',
};

/**
 * The seeded names the suite assertions depend on (prompt 12 §C table).
 * Kept in one place so a fixture change has exactly one place to update.
 */
export const SEEDED = {
  tools: ['TOOLA', 'TOOLB'],
  operators: ['OP1', 'OP2'],
  sampleTypes: ['vial', 'plate'],
  categories: ['prep', 'analysis', 'wash'],
  sheets: [
    { code: 1001, title: 'E2E Alpha sheet' },
    { code: 1002, title: 'E2E Beta sheet' },
  ],
  eventLog: 'FE probe run',
  message: 'Ping from the fixture user',
};