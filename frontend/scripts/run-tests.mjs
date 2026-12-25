#!/usr/bin/env node
/**
 * Portable test runner for the frontend app (prompt 09 §A).
 *
 * Mirrors `../portal/scripts/run-tests.mjs` (prompt 02 follow-up) so both
 * Angular apps resolve Chrome the same way. karma-chrome-launcher needs a
 * Chrome binary via CHROME_BIN; instead of a machine-specific manual export,
 * this wrapper:
 *   1. honours a pre-set CHROME_BIN if it points to an existing file;
 *   2. otherwise locates a Chrome-for-Testing install under the cache dir
 *      (default: ~/.cache/puppeteer — override with FRONTEND_CHROME_DIR);
 *   3. downloads the current stable Chrome there if nothing is found;
 *   4. sets CHROME_BIN and forwards all CLI args to `ng test`.
 *
 * Usage:
 *   npm run test                                     # ng test defaults (watch)
 *   npm run test:ci                                 # headless, single run
 *   npm run test -- --watch=false --browsers=ChromeHeadless
 */
import { spawnSync } from 'node:child_process';
import { existsSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  Browser,
  computeExecutablePath,
  detectBrowserPlatform,
  install,
  resolveBuildId,
} from '@puppeteer/browsers';

const rootDir = join(fileURLToPath(new URL('.', import.meta.url)), '..');
const cacheDir =
  process.env.FRONTEND_CHROME_DIR ??
  join(process.env.HOME ?? process.env.USERPROFILE ?? '.', '.cache', 'puppeteer');
const platform = detectBrowserPlatform();

/** Return the newest installed Chrome executable under cacheDir, or null. */
function findExistingChrome() {
  const chromeRoot = join(cacheDir, Browser.CHROME);
  if (!existsSync(chromeRoot)) return null;

  const prefix = `${platform}-`;
  const buildIds = readdirSync(chromeRoot)
    .filter((name) => name.startsWith(prefix))
    .map((name) => name.slice(prefix.length))
    .sort((a, b) => b.localeCompare(a, undefined, { numeric: true }));

  for (const buildId of buildIds) {
    try {
      const execPath = computeExecutablePath({ browser: Browser.CHROME, platform, buildId, cacheDir });
      if (existsSync(execPath)) return execPath;
    } catch {
      // Malformed entry — skip.
    }
  }
  return null;
}

async function ensureChrome() {
  // 1. Explicit override wins.
  if (process.env.CHROME_BIN && existsSync(process.env.CHROME_BIN)) {
    return process.env.CHROME_BIN;
  }

  // 2. Existing download in the cache dir.
  const existing = findExistingChrome();
  if (existing) return existing;

  // 3. Download current stable Chrome into the cache dir.
  if (!platform) {
    throw new Error(
      'No Chrome binary found and this platform cannot be auto-detected for download. ' +
      'Set CHROME_BIN to an existing Chrome/Chromium executable.'
    );
  }

  console.log(`[run-tests] No Chrome found in ${cacheDir} — downloading stable Chrome for Testing...`);
  const buildId = await resolveBuildId(Browser.CHROME, platform, 'stable');
  await install({
    browser: Browser.CHROME,
    buildId,
    cacheDir,
    buildIdAlias: 'stable',
    downloadProgressCallback: 'default',
  });
  const execPath = computeExecutablePath({ browser: Browser.CHROME, platform, buildId, cacheDir });
  if (!existsSync(execPath)) {
    throw new Error(`Chrome install completed but executable is missing: ${execPath}`);
  }
  return execPath;
}

let chromeBin;
try {
  chromeBin = await ensureChrome();
} catch (err) {
  console.error(`[run-tests] ${err.message}`);
  process.exit(1);
}

process.env.CHROME_BIN = chromeBin;
console.log(`[run-tests] Using CHROME_BIN=${chromeBin}`);

const ngBin = join(rootDir, 'node_modules', '.bin', process.platform === 'win32' ? 'ng.cmd' : 'ng');
const result = spawnSync(ngBin, ['test', ...process.argv.slice(2)], {
  stdio: 'inherit',
  cwd: rootDir,
  env: process.env,
  shell: process.platform === 'win32',
});
process.exit(result.status ?? 1);