#!/usr/bin/env node
/**
 * One-off (prompt 09 B): insert the prompt-06 shell strings that are missing
 * from every locale XLIFF into all six locale files, preserving the source
 * file's unit order.
 *
 * For each contiguous run of missing units, the translated block is inserted
 * before the first source sibling that the locale already contains — the
 * locales keep the source order, so this reproduces the source layout exactly.
 *
 * The translations below were written by hand for this repo's tone (UI
 * labels / aria text); review them like any other translator output.
 */
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const localeDir = resolve(here, '../src/locale');

/** id → { source, file, line } — extracted from the source XLF below. */
const MISSING = new Map([
  ['6685978388892787789', {
    source: 'Redirecting to the login portal in <x id="PH" equiv-text="this.redirect_seconds()"/> seconds',
    file: 'src/app/app.component.core.ts', line: '67',
    targetPH: true,
  }],
  ['3411805131914952915', { source: 'Skip to content', file: 'src/app/app.enums.ts', line: '144' }],
  ['2102825898069375693', { source: 'Menu', file: 'src/app/app.enums.ts', line: '145' }],
  ['7172610509240246759', { source: 'Breadcrumb', file: 'src/app/app.enums.ts', line: '146' }],
  ['6553658937712657269', { source: 'Collapse navigation', file: 'src/app/app.enums.ts', line: '148' }],
  ['7779688372777658604', { source: 'Expand navigation', file: 'src/app/app.enums.ts', line: '149' }],
  ['8110367050267853536', { source: 'More options', file: 'src/app/app.enums.ts', line: '150' }],
  ['128882352589398024', { source: 'Demo session', file: 'src/app/app.enums.ts', line: '151' }],
  ['3432829306936850573', { source: 'Continue to login', file: 'src/app/app.enums.ts', line: '152' }],
  ['3868088849938444301', { source: 'Quick jump', file: 'src/app/shared/main/main.enums.ts', line: '7' }],
]);

/** Per-locale `<target>` text (the Redirecting unit keeps its PH placeholder). */
const TRANSLATIONS = {
  nl: {
    '6685978388892787789': 'Doorverwijzen naar het inlogportal in <x id="PH"/> seconden',
    '3411805131914952915': 'Naar inhoud springen',
    '2102825898069375693': 'Menu',
    '7172610509240246759': 'Kruimelpad',
    '6553658937712657269': 'Navigatie samenvouwen',
    '7779688372777658604': 'Navigatie uitklappen',
    '8110367050267853536': 'Meer opties',
    '128882352589398024': 'Demosessie',
    '3432829306936850573': 'Doorgaan naar inloggen',
    '3868088849938444301': 'Snel springen',
  },
  de: {
    '6685978388892787789': 'Weiterleitung zum Login-Portal in <x id="PH"/> Sekunden',
    '3411805131914952915': 'Zum Inhalt springen',
    '2102825898069375693': 'Menü',
    '7172610509240246759': 'Brotkrümelnavigation',
    '6553658937712657269': 'Navigation einklappen',
    '7779688372777658604': 'Navigation ausklappen',
    '8110367050267853536': 'Weitere Optionen',
    '128882352589398024': 'Demo-Sitzung',
    '3432829306936850573': 'Weiter zum Login',
    '3868088849938444301': 'Schnellsprung',
  },
  fr: {
    '6685978388892787789': 'Redirection vers le portail de connexion dans <x id="PH"/> secondes',
    '3411805131914952915': 'Aller au contenu',
    '2102825898069375693': 'Menu',
    '7172610509240246759': "Fil d'Ariane",
    '6553658937712657269': 'Réduire la navigation',
    '7779688372777658604': 'Développer la navigation',
    '8110367050267853536': "Plus d'options",
    '128882352589398024': 'Session de démo',
    '3432829306936850573': 'Continuer vers la connexion',
    '3868088849938444301': 'Saut rapide',
  },
  it: {
    '6685978388892787789': 'Reindirizzamento al portale di accesso tra <x id="PH"/> secondi',
    '3411805131914952915': 'Vai al contenuto',
    '2102825898069375693': 'Menu',
    '7172610509240246759': 'Percorso',
    '6553658937712657269': 'Comprimi navigazione',
    '7779688372777658604': 'Espandi navigazione',
    '8110367050267853536': 'Altre opzioni',
    '128882352589398024': 'Sessione demo',
    '3432829306936850573': "Continua verso l'accesso",
    '3868088849938444301': 'Salto rapido',
  },
  es: {
    '6685978388892787789': 'Redirigiendo al portal de inicio de sesión en <x id="PH"/> segundos',
    '3411805131914952915': 'Ir al contenido',
    '2102825898069375693': 'Menú',
    '7172610509240246759': 'Miga de pan',
    '6553658937712657269': 'Contraer navegación',
    '7779688372777658604': 'Expandir navegación',
    '8110367050267853536': 'Más opciones',
    '128882352589398024': 'Sesión de demostración',
    '3432829306936850573': 'Continuar al inicio de sesión',
    '3868088849938444301': 'Salto rápido',
  },
  pt: {
    '6685978388892787789': 'Redirecionando para o portal de login em <x id="PH"/> segundos',
    '3411805131914952915': 'Pular para o conteúdo',
    '2102825898069375693': 'Menu',
    '7172610509240246759': 'Trilha de navegação',
    '6553658937712657269': 'Recolher navegação',
    '7779688372777658604': 'Expandir navegação',
    '8110367050267853536': 'Mais opções',
    '128882352589398024': 'Sessão de demonstração',
    '3432829306936850573': 'Continuar para o login',
    '3868088849938444301': 'Salto rápido',
  },
};

/** Extract `<trans-unit id="X" ...> ... </trans-unit>` blocks, in order. */
function extractUnits(xml) {
  const units = [];
  const re = /<trans-unit\b[^>]*\bid="(\d+)"[^>]*>[\s\S]*?<\/trans-unit>/g;
  let m;
  while ((m = re.exec(xml)) !== null) {
    units.push({ id: m[1], block: m[0] });
  }
  return units;
}

/** Build the locale block for one missing unit at the given indentation. */
function buildBlock(unit, indent, target) {
  const lines = [
    `${indent}<trans-unit id="${unit.id}" datatype="html">`,
    `${indent}  <source>${unit.source}</source>`,
    `${indent}  <context-group purpose="location">`,
    `${indent}    <context context-type="sourcefile">${unit.file}</context>`,
    `${indent}    <context context-type="linenumber">${unit.line}</context>`,
    `${indent}  </context-group>`,
    `${indent}  <target>${target}</target>`,
    `${indent}</trans-unit>`,
  ];
  return lines.join('\n');
}

const sourceXml = readFileSync(resolve(localeDir, 'messages.xlf'), 'utf8');
const sourceIds = extractUnits(sourceXml).map((u) => u.id);

// Sanity: every MISSING id must exist in the source.
for (const id of MISSING.keys()) {
  if (!sourceIds.includes(id)) {
    console.error(`source XLF is missing trans-unit ${id} — aborting`);
    process.exit(1);
  }
}

for (const [locale, targets] of Object.entries(TRANSLATIONS)) {
  const path = resolve(localeDir, `messages.${locale}.xlf`);
  let xml = readFileSync(path, 'utf8');
  const localeIds = new Set(extractUnits(xml).map((u) => u.id));

  // Contiguous runs of missing ids (in source order); insert each run before
  // the first source sibling the locale already has.
  const runs = [];
  let run = [];
  for (const id of sourceIds) {
    if (localeIds.has(id)) {
      if (run.length) { runs.push(run); run = []; }
    } else if (MISSING.has(id)) {
      run.push(id);
    }
  }
  if (run.length) { runs.push(run); }

  // Detect the locale's indentation from its first <trans-unit> line.
  const indentMatch = xml.match(/^[ \t]*<trans-unit\b/m);
  const indent = indentMatch ? indentMatch[0].match(/^[ \t]*/)[0] : '            ';

  let inserted = 0;
  for (const ids of runs) {
    // First source sibling after the run that exists in the locale.
    const runEnd = sourceIds.indexOf(ids[ids.length - 1]);
    let anchorId = null;
    for (let i = runEnd + 1; i < sourceIds.length; i++) {
      if (localeIds.has(sourceIds[i])) { anchorId = sourceIds[i]; break; }
    }
    const block = ids.map((id) => {
      const info = MISSING.get(id);
      const target = targets[id];
      if (!target) { throw new Error(`no ${locale} translation for ${id} (${info.source})`); }
      return buildBlock({ id, ...info }, indent, target);
    }).join('\n');

    if (anchorId) {
      const anchorRe = new RegExp(`[ \\t]*<trans-unit\\b[^>]*\\bid="${anchorId}"`);
      const m = xml.match(anchorRe);
      if (!m) { throw new Error(`anchor ${anchorId} not found in ${locale}`); }
      const at = m.index;
      xml = xml.slice(0, at) + block + '\n' + xml.slice(at);
    } else {
      // Run is at the very end: insert before </body>.
      xml = xml.replace(/(\n[ \t]*)<\/body>/, `\n${block}$1</body>`);
    }
    inserted += ids.length;
  }

  writeFileSync(path, xml);
  console.log(`${locale}: inserted ${inserted} trans-units (${runs.length} run(s))`);
}
console.log('done');