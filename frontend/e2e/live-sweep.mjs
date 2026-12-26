#!/usr/bin/env node
/**
 * `npm run e2e:live` - the live-backend suite entry point (prompt 12 §B/§D).
 *
 * Loads the named suites from e2e/suites/*.mjs (default exports) in the order
 * §D demands - read-only FIRST (a write failure must be distinguishable from a
 * broken app), session LAST (it destroys the login) - and hands them to
 * runSuites(), which owns the browser lifecycle, the per-suite contexts, the
 * api-hygiene pass, the JUnit XML + JSON artifacts and the exit code.
 *
 * CLI (parseArgs): --suite=<name> (repeatable), --grep=<regex>, --keep-open,
 * --base=<url>, --api=<url>, --headed, --check-timeout=<ms>.
 *
 * The throwaway stack must be up: `npm run e2e:up` (doctor included).
 */
import { parseArgs, runSuites } from './lib/framework.mjs';

import readOnly from './suites/read-only.mjs';
import writeResources from './suites/write-resources.mjs';
import writeRunsheets from './suites/write-runsheets.mjs';
import writeScheduling from './suites/write-scheduling.mjs';
import ganttGeometry from './suites/gantt-geometry.mjs';
import dialogs from './suites/dialogs.mjs';
import privileges from './suites/privileges.mjs';
import responsive from './suites/responsive.mjs';
import i18n from './suites/i18n.mjs';
import session from './suites/session.mjs';

/** §D order: read-only before the writes, session last (destroys the login). */
const SUITES = [
  readOnly,
  writeResources,
  writeRunsheets,
  writeScheduling,
  ganttGeometry,
  dialogs,
  privileges,
  responsive,
  i18n,
  session,
];

const opts = parseArgs(process.argv.slice(2));

try {
  const runner = await runSuites(SUITES, opts);
  process.exitCode = runner.exitCode;
} catch (e) {
  console.error(`\n[live-sweep] FATAL: ${e.message}`);
  console.error(
    '[live-sweep] is the throwaway stack up? run `npm run e2e:doctor` then `npm run e2e:up`',
  );
  process.exitCode = 1;
}
