#!/usr/bin/env node
/**
 * Prompt 09 B — i18n consistency gate.
 *
 * Compares `src/locale/messages.xlf` (the extraction source) against every
 * `messages.<locale>.xlf` and reports:
 *   - missing   : source ids the locale does not carry  → the UI falls back
 *                 to English (and `ng build` warns "No translation found")
 *   - obsolete  : locale ids the source no longer has   → stale translations
 *   - empty     : units whose <target> is empty/whitespace → nothing renders
 *
 * Exits 1 when any locale has missing or empty targets; obsolete ids are
 * warnings only (they are harmless until the next extraction cleanup).
 *
 * Usage: node scripts/i18n-diff.mjs
 */
import { readFileSync, readdirSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const localeDir = resolve(here, '../src/locale');
const SOURCE = 'messages.xlf';

/** Ordered [id, targetText|null] pairs from one XLIFF file. */
function units(file) {
  const xml = readFileSync(resolve(localeDir, file), 'utf8');
  const out = [];
  const re = /<trans-unit\b[^>]*\bid="(\d+)"[^>]*>([\s\S]*?)<\/trans-unit>/g;
  let m;
  while ((m = re.exec(xml)) !== null) {
    const targetMatch = m[2].match(/<target>([\s\S]*?)<\/target>/);
    out.push({ id: m[1], target: targetMatch ? targetMatch[1].trim() : null });
  }
  return out;
}

const sourceIds = new Set(units(SOURCE).map((u) => u.id));
const locales = readdirSync(localeDir)
  .filter((f) => /^messages\..+\.xlf$/.test(f))
  .map((f) => f.replace(/^messages\./, '').replace(/\.xlf$/, ''))
  .sort();

let failures = 0;

if (locales.length === 0) {
  console.error('no locale files found next to messages.xlf');
  process.exit(1);
}

console.log(`source ${SOURCE}: ${sourceIds.size} trans-units`);
console.log(`locales: ${locales.join(', ')}\n`);

for (const locale of locales) {
  const file = `messages.${locale}.xlf`;
  const localeUnits = units(file);
  const localeIds = new Set(localeUnits.map((u) => u.id));

  const missing = [...sourceIds].filter((id) => !localeIds.has(id));
  const obsolete = [...localeIds].filter((id) => !sourceIds.has(id));
  const empty = localeUnits.filter((u) => u.target === null || u.target === '').map((u) => u.id);

  const problems = missing.length + empty.length;
  if (problems > 0) failures++;

  console.log(`${file}: ${localeUnits.length} units — ` +
    `${missing.length} missing, ${obsolete.length} obsolete, ${empty.length} empty` +
    (problems > 0 ? '  ✗' : '  ✓'));

  for (const id of missing) console.log(`  missing   ${id}`);
  for (const id of empty) console.log(`  empty     ${id}`);
  for (const id of obsolete) console.log(`  obsolete  ${id} (warning only)`);
}

if (failures > 0) {
  console.error(`\n${failures} locale(s) have missing or empty targets.`);
  process.exit(1);
}
console.log('\nall locales consistent with the source XLIFF.');