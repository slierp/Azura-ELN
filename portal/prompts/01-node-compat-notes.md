# Prompt 01 — Node Compatibility & Baseline Notes

> Produced while executing `01-environment-setup.md` on 2026-12-23.

## Baseline facts

| Item | Value |
|---|---|
| Node (`.nenv/bin/node`) | **v26.13.1** |
| npm | 12.2.3 |
| @angular/cli | 22.3.2 |
| @angular/core | 22.3.4 |
| @angular-devkit/build-angular | 22.3.2 |
| @angular/ssr | 22.3.2 |
| typescript | 6.0.3 |
| esbuild | 0.28.2 |
| zone.js / rxjs | 0.15.1 / 7.8.2 |
| bulma | 1.0.4 |

### Node 26 compatibility — NO issue (no escalation needed)
The prompt assumed Angular 18 (engines `^18.19 || ^20.11 || ^22`), which would put
Node 26 out of range. **The repo is actually on Angular 22**: `@angular/cli@22.3.2`
and `@angular/core@22.3.4` declare
`engines.node: "^22.22.3 || ^24.15.0 || >=26.0.0"` — Node 26 is **officially
supported**. (The `00-overview.md` "Angular 18.2" description is outdated.)
Options (A)/(B) from the prompt were therefore NOT needed.

### Build
- `source .nenv/bin/activate && npm run build` → **exit 0** (~9 s), SSR + prerender,
  **28 static routes prerendered** (7 locales × 4 pages + CSR shells).
- Initial bundle: 1.06 MB raw / ~136 kB estimated transfer.

### Dev server
- Use `npm start` — **there is no `serve` script in `package.json`** (the prompt's
  `npm run serve` maps to `npm start` / `ng serve`).
- Bundles in ~2.3 s, serves at http://localhost:4200/portal.
- `/portal/` → HTTP 200, title "AZURA portal - Login", login form + password input
  render (SSR). ✓

## Warnings captured

1. **npm audit — 3 vulnerabilities (1 moderate, 2 high)**, all dev toolchain:
   - `http-proxy-middleware` (high) — GHSA-hvp5-3mrg-q5hg — pulled in by
     `@angular-devkit/build-angular` (dev-server proxy only).
   - `terser` (moderate) — GHSA-6jpm-p5cq-9q44 — sourcemap `sourcesContent` leak.
   - The only offered fix is `npm audit fix --force` → downgrade to
     `@angular-devkit/build-angular@21.2.34` (breaking) — **deliberately NOT applied**;
     revisit in prompt 06.
2. **npm 12 blocked install scripts** (not covered by `allowScripts`):
   `esbuild@0.28.2`, `lmdb@3.5.9`, `@parcel/watcher@2.6.0`. Verified benign:
   `@esbuild/linux-x64` platform binary is present, `esbuild --version` → 0.28.2,
   build green. If ever needed: `npm install-scripts approve <pkg>`.
3. **Build warning**: `ng-qrcode` imports the CommonJS `qrcode` module —
   "CommonJS or AMD dependencies can cause optimization bailouts".
   Candidate for prompt 02/06.
4. No deprecation warnings in the build log.

## Tests
- `npm run test` **not run**: no Chrome/Chromium binary and no `CHROME_BIN` in this
  environment (karma-chrome-launcher requires one). Not part of prompt 01's DoD;
  flagged for a later prompt / CI (install chromium or set `CHROME_BIN`).
  **RESOLVED in prompt 02** (2026-12-23 follow-up): Chrome for Testing 159 installed
  via `@puppeteer/browsers` (outside the repo); suite green — 9/9 SUCCESS.
  Exact commands + spec fixes: see `02-audit-notes.md` ("Tests (karma)" section).

## Change made in prompt 01 (scope-limited)
- `src/styles.css`: removed `@import "../node_modules/bulma/css/bulma.css";` —
  Bulma + bulma-switch are injected exactly once via `angular.json`
  `architect.build.options.styles`. Left an explanatory comment. No other styling
  changes made.

## Pre-existing issues observed — hand off to prompt 02 audit (NOT fixed here, per prompt rules)

1. **Every URL except `/portal/` renders the wrong component.** Verified on the dev
   server and in the prerendered output:
   - `/portal/login`, `/portal/sign-up`, `/portal/reset-request` → render
     **ResetComponent** (title "AZURA portal - Password reset").
   - Prerendered `{locale}/login/index.html`, `{locale}/sign-up/index.html`,
     `{locale}/reset-request/index.html` all contain reset-page content;
     `{locale}/index.html` contains the login page (correct).
   - Likely causes:
     a. Route order — `:id/:token` (reset) is declared BEFORE the literal
        `login` / `sign-up` / `reset-request` routes, so any two-segment path
        (`en/login`, `login/.`) matches reset first.
     b. `src/app/app.config.ts` enables **both** `TrailingSlashPathLocationStrategy`
        (line 25) **and** the legacy `Location.stripTrailingSlash` monkey-patch
        (lines 40–59). The comment claims the patch was replaced, but the code is
        still active; it rewrites navigation URLs (e.g. `login/` → `login/.`),
        producing the two-segment match above.
   - Dev server and prerender also disagree on `/portal/en/` (dev: reset;
     prerendered file: login) — the trailing-slash convention needs one source of truth.
2. **No root `index.html` in `dist/portal/browser/`** — prerender emitted only
   locale-prefixed routes; `/portal/` itself was not prerendered. Relevant to
   prompt 06 (prerender coverage / service worker).

## DoD checklist (prompt 01)
- [x] `npm run build` exits 0 (no compatibility report needed — Angular 22 supports Node 26)
- [x] Duplicate Bulma import removed
- [x] Dev server boots and the login screen renders at `/portal/`
- [x] This notes file exists with versions + warnings