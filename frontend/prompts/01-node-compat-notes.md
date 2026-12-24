# Prompt 01 — Node Compatibility & Baseline Notes (`frontend`)

> Produced while executing `01-environment-setup.md` on 2026-12-24.
> Structure mirrors `../../portal/prompts/01-node-compat-notes.md`.

## Baseline facts

| Item | Value |
|---|---|
| Node (`.nenv/bin/node`) | **v26.13.1** |
| npm | 11.20.0 |
| @angular/cli | 18.2.21 |
| @angular/core (+ all @angular/* runtime) | 18.2.14 |
| @angular-devkit/build-angular | 18.2.21 |
| @angular/ssr | 18.2.21 |
| typescript | 5.5.4 |
| zone.js / rxjs | 0.14.10 / 7.8.2 |
| bulma / bulma-switch | 1.0.4 / 2.0.4 |
| @revolist/angular-datagrid | 4.35.0 (range `^4.11.7`) |
| ngx-linky | 4.0.0 |
| @fortawesome/free-solid-svg-icons | 6.7.2 (range `^6.5.2`) |
| package-lock.json | **was absent** — generated in this prompt (see below) |

Toolchain resolution verified: `which node npm npx ng` all resolve into
`/home/ronald/git/Azura-ELN/frontend/.nenv/bin`.

### Node 26 compatibility — runs, but flagged *Unsupported*

`npx ng version` prints verbatim:

```
Angular CLI: 18.2.21
Node: 26.13.1 (Unsupported)
Package Manager: npm 11.20.0
...
Warning: The current version of Node (26.13.1) is not supported by Angular.
```

Nuance vs. the prompt's assumption: the installed `@angular/cli@18.2.21` actually
declares `engines.node: "^18.19.1 || ^20.11.1 || >=22.0.0"` (not `^22.0.0`), so
Node 26 **numerically satisfies** the engines range — the "(Unsupported)" flag comes
from Angular's *tested-versions* check, and npm does not block the install. The
toolchain runs (verified by both gate builds below). Upgrading to a major that
officially supports Node 26 is **prompt 02** — no dependency was changed here.

## Dependency state / lockfile policy

- `npm ls --depth=0` → **exit 0, no unmet/invalid peer dependencies**. The anticipated
  problem candidates (`@revolist/angular-datagrid@4.35.0`, `ngx-linky@4.0.0`,
  `bulma-switch@2.0.4`) are all clean in the tree.
- **Decision (recorded):** generate and commit `package-lock.json` (matches `portal`,
  which has one). Executed `npm install --package-lock-only` → exit 0,
  `package-lock.json` 528,205 bytes, 1045 resolved packages. Spot-checked resolved
  versions match the installed tree exactly (`@angular/core` 18.2.14, `@angular/cli`
  18.2.21, `typescript` 5.5.4), so lock ↔ `node_modules` are consistent.
  **Proof the resolved tree still builds:** both gate builds below were re-run
  *after* lockfile generation and exit 0.
- `npm audit` (run after the lockfile existed; it fails with `ENOLOCK` without one):
  **76 vulnerabilities (7 low, 35 moderate, 29 high, 5 critical)** — see
  *Warnings captured* §1. The only offered remediation is `npm audit fix --force`
  → install `@angular/cli@22.3.2` (breaking). **Deliberately NOT applied** per the
  prompt's rules; expected to be resolved naturally by the prompt 02 upgrade.

## Build baseline

### 1. FAILING full build — defect **B1** (captured, NOT fixed; stays red until prompt 03)

`npm run build` (default configuration `production`, prerender **on**):

```
❯ Building...
(node:6243) [DEP0205] DeprecationWarning: `module.register()` is deprecated. Use `module.registerHooks()` instead.
ERROR ReferenceError: document is not defined
    at Object.RT [as useFactory] (file:///home/ronald/git/Azura-ELN/frontend/.angular/prerender-root/4b68eb7a-ac6a-42fe-9028-66c2d6e3f649/chunk-PPXSJQYP.mjs:34:31270)
    at Object.r [as factory] (file:///home/ronald/git/Azura-ELN/frontend/.angular/prerender-root/4b68eb7a-ac6a-42fe-9028-66c2d6e3f649/chunk-PPXSJQYP.mjs:7:12477)
    at Zn.hydrate (file:///home/ronald/git/Azura-ELN/frontend/.angular/prerender-root/4b68eb7a-ac6a-42fe-9028-66c2d6e3f649/chunk-PPXSJQYP.mjs:7:11610)
    ...
✖ Building... [FAILED: Cannot destructure property 'routes' of '(intermediate value)' as it is undefined.]
An unhandled exception occurred: Cannot destructure property 'routes' of '(intermediate value)' as it is undefined.
```

- The two error lines match the `00-overview.md` prediction verbatim. The failing
  factory lives in the prerender bundle chunk
  `.angular/prerender-root/4b68eb7a-ac6a-42fe-9028-66c2d6e3f649/chunk-PPXSJQYP.mjs`
  (minified; `Object.RT [as useFactory]`). Note: **no `useFactory` exists anywhere in
  `src/`** — the offending factory is at framework/library level; prompt 03 should
  start by un-minifying that chunk or bisecting providers.
- The nested shell wrapper reported exit code **127** for this call; ng itself exits
  with the unhandled-exception above. Either way the gate is red, as expected.
- Secondary observation: `[DEP0205] module.register() is deprecated` — Node 26
  deprecating the API Angular 18's prerenderer uses. Disappears with the prompt 02
  upgrade.

### 2. Working interim gates (the before-numbers for prompt 08)

```
npx ng build --prerender=false                                   → EXIT=0  [29.872 seconds]
npx ng build --configuration production-static --prerender=false → EXIT=0  [32.347 seconds]
```

Log tails (verbatim, identical shape for both):

```
...and 14 more lazy chunks files. Use "--verbose" to show all the files.

Application bundle generation complete. [29.872 seconds]   (32.347 for production-static)

Output location: /home/ronald/git/Azura-ELN/frontend/dist/frontend
```

Browser bundle numbers (production, from `/tmp/fe-noprerender.log`):

| Metric | Value |
|---|---|
| **Initial total** | **2.36 MB raw / 427.37 kB estimated transfer** |
| Largest initial chunk #1 | `chunk-WIYCRRW6.js` — **1.22 MB** / 294.18 kB (Font Awesome pack) |
| Largest initial chunk #2 | `styles-LWWZEQ4Y.css` — **720.39 kB** / 39.73 kB |
| Largest initial chunk #3 | `main-PKZUS4WQ.js` — 178.39 kB / 31.84 kB |
| Lazy chunks | **28 browser** (15 listed + "13 more"), 27 server |
| Files in `dist/frontend/browser/en/` | 39 `.js` + `index.csr.html` + `assets/` |

Font Awesome pack location (the `helicopter` probe):

- Production build log: the 1.22 MB initial chunk is `chunk-WIYCRRW6.js`.
- In the current `dist/` (production-**static** output):
  `grep -c helicopter dist/frontend/browser/en/chunk-*.js` →
  **`dist/frontend/browser/en/chunk-GX47357H.js:1`** (the only hit).

Budgets (recorded for prompt 08): `initial` **maximumWarning 4MB == maximumError 4MB**
in *both* `production` and `production-static` — a budget that can never warn, only
fail. `anyComponentStyle` 2kB/4kB is fine.

Build warnings: **none** in either green build (no CommonJS bailouts — `dayjs` is
whitelisted in `allowedCommonJsDependencies`; no deprecation lines).

## Runtime smoke test (static demo, no backend)

- `npx ng serve --configuration development-static` **boots**: bundle in 7.250 s,
  "Watch mode enabled", listens on `http://localhost:4200/`. Process confirmed via
  `pgrep` (`ng serve --configuration development-static`).
- **However `http://localhost:4200/` returns HTTP 500**, verbatim:

  ```
  NG0210: The document object is not available in this context. Make sure the
  DOCUMENT injection token is provided.
      at getDocument (.../.angular/cache/18.2.21/frontend/vite/deps_ssr/chunk-QLVVUCFH.js:7630:9)
      at Object.initTransferState (.../.angular/cache/18.2.21/frontend/vite/deps_ssr/chunk-QLVVUCFH.js:76...)
  ```

  This is the **dev-SSR manifestation of the same defect family as B1** (server-side
  `document` access during DI/bootstrap). The dev-server builder exposes no
  `--ssr`/`--prerender` toggle (schema checked: only `host`/`port`), so it cannot be
  worked around by a flag. **Not fixed here** (prompt rules) — hand-off item for
  prompt 03; re-run this smoke test after the B1 fix.
- **CSR verification instead** (proves the shell renders with the static fixtures):
  served `dist/frontend/browser` (production-static output) with a plain Node static
  server on :4300 →
  - `http://localhost:4300/en/` → **HTTP 200**, 128,237 bytes
    (`en/index.csr.html`; note: with `localize: true` and prerender *off*, the builder
    emits only `{locale}/index.csr.html` — there is **no root `index.html`**).
  - Headless **Chrome for Testing 159.0.8154.112**
    (`~/.cache/puppeteer/chrome/linux-159.0.8154.112/chrome-linux64/chrome`, verified
    working) `--headless=new --dump-dom` → rendered DOM **191,193 bytes** containing:
    `<app-root ng-version="18.2.14">`, `<app-page-header>`, `<app-main>` (dashboard),
    `<nav class="navbar is-dark">`, `<aside class="menu">` sidebar, nav entries
    (Facilities ×3, Experiment sheets, Schedule, Messages, User guide), AZURA logo,
    title "AZURA - Home", and the **"Demo version" banner** — confirming the
    `*.service.static.ts` fixture swap + `environment.STATIC` work. ✓ Shell renders.
- Serve entries documented (per prompt): `npm start` (`ng serve`) is the **only** dev
  serve entry — `package.json` has no `serve` script. `npm run serve:ssr:frontend`
  runs the built SSR server (`server.ts`: express + `CommonEngine`, static passthrough
  from `../browser`, then Angular render; port `process.env.PORT || 4000`).
- Environment note: **`curl` is not installed** in this shell — use Node's built-in
  `fetch` (Node 26) or headless Chrome for HTTP checks.

## Warnings captured

1. **npm audit — 76 vulnerabilities (7 low, 35 moderate, 29 high, 5 critical)**, all
   inside the Angular 18 dev/build toolchain. Direct advisories include:
   `websocket-driver` (critical, 8 advisories), `piscina` (critical), `tar` (critical),
   `@angular/common` / `@angular/compiler` / `@angular/core` <=19.2.25 (high),
   `http-proxy-middleware` (high), `parse5` (high), `picomatch` (high), `postcss`
   (high), `rollup` (high), `serialize-javascript` (high), `tmp` (high),
   `webpack-dev-middleware` (high), plus moderate: `terser`, `esbuild`, `glob`,
   `minimatch`, `semver`, `uuid`, `@babel/core`, `@sigstore/core`, `ajv`, `css-what`,
   `domutils`. The only offered fix is `npm audit fix --force` →
   `@angular/cli@22.3.2` / `@angular-devkit/build-angular@22.3.2` (breaking).
   **NOT applied** — revisit after prompt 02 (the upgrade should clear most of these).
2. **npm 11.20.0 blocked install scripts** (not covered by `allowScripts`):
   `esbuild@0.23.0`, `lmdb@3.0.13`, `msgpackr-extract@3.0.7`, `nice-napi@1.0.2`,
   `esbuild@0.21.5`. Verified benign: both gate builds are green (the esbuild platform
   binaries work). If ever needed: `npm install-scripts approve <pkg>`.
3. **`ng version`**: `Node: 26.13.1 (Unsupported)` +
   `Warning: The current version of Node (26.13.1) is not supported by Angular.`
   (See *Node 26 compatibility* above — engines range is technically satisfied.)
4. **Node 26 `[DEP0205]`** `module.register()` deprecation during prerender
   (Angular 18 prerenderer) — goes away with prompt 02.
5. No build warnings in either green gate build.

## Tests

- `npm run test` **not run**: no `CHROME_BIN` and no test helper in this repo
  (`portal` has `scripts/run-tests.mjs`; `frontend` has none). Not part of prompt
  01's DoD. Chrome for Testing 159 **is** installed and verified working at
  `~/.cache/puppeteer/chrome/linux-159.0.8154.112/chrome-linux64/chrome` (used above
  for the `--dump-dom` smoke test) — wire it up via `CHROME_BIN` in prompt 09.

## Change made in prompt 01 (scope-limited)

1. **Generated `frontend/package-lock.json`** (`npm install --package-lock-only`,
   exit 0) and committed it (policy decision above; both gate builds re-run green
   afterwards).
2. **`frontend/.gitignore`**: added the missing trailing newline (the working-tree
   version already contained the required `node_modules/`, `.venv`, `.nenv` entries;
   the root `.gitignore` covers `dist`, `.angular`, `build`, so no other artefacts
   need ignoring — `git status` shows only `prompts/` untracked, which is intended).
   **No code, styling, or dependency changes.**

## Pre-existing issues observed — hand-offs (NOT fixed here, per prompt rules)

1. **B1 — prerender crash** (`npm run build`, verbatim errors above) → **prompt 03**.
   Same family as …
2. **Dev-SSR HTTP 500 `NG0210`** on every request while `ng serve` runs → **prompt 03**
   (fixing B1 should clear both; re-run the smoke test afterwards).
3. **Budgets `initial` warning == error == 4MB** in both production configurations →
   **prompt 08** (realistic budgets alongside the FA-pack / initial-payload shrink).
4. **No root `index.html`** in `dist/frontend/browser/` (only `{locale}/index.csr.html`;
   prerendered `index.html`s would normally cover `/`, but prerender is red) —
   relevant to the B1 fix and **prompt 06/08** (prerender coverage, SW, static serving).
5. **npm audit force-fix path = Angular 22** → resolved by **prompt 02**.
6. `app.config.ts` monkey-patches `Location.stripTrailingSlash` at module level
   (the `/.` URL convention) — recorded per the overview's "do not fix, centralise"
   note; centralisation belongs to **prompt 04**.

## DoD checklist (prompt 01)

- [x] Versions, warnings, peer-dep state and the lockfile decision recorded (this file)
- [x] `npx ng build --prerender=false` exits **0** (tail pasted above)
- [x] `npx ng build --configuration production-static --prerender=false` exits **0** (tail pasted above)
- [~] Dev server (static config): **boots and watches**, but answers **HTTP 500 NG0210**
      on `/` — the dev-SSR face of defect B1, which prompt 01 forbids fixing. The
      shell-render requirement was instead verified via the CSR route: static-served
      production-static build + headless Chrome → HTTP 200 and a fully rendered
      sidebar + dashboard + "Demo version" banner (evidence above). **Re-verify with
      `ng serve` after prompt 03 fixes B1.**