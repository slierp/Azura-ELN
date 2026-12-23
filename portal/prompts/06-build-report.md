# Prompt 06 — Build, Verify & Optimize: Report

Date: 2026-12-23 · Scope: production build health, budgets, styles, service worker,
SSR, i18n, tests, and a recorded before/after. All commands run with
`source .nenv/bin/activate`.

## Environment

| Tool | Version |
| --- | --- |
| Node.js | v26.13.1 (`.nenv` venv) |
| npm | 12.2.3 |
| Angular CLI | 22.3.2 |
| @angular/core (and friends) | 22.3.4 |
| Builder | `@angular-devkit/build-angular:application` (SSR + prerender + SW) |
| Test browser | Chrome Headless 159.0.0.0 (Chrome for Testing 159.0.8154.112, auto-resolved by `scripts/run-tests.mjs`) |

## A. Production build health

- `npm run build` → **exit 0**, SSR + prerender + service worker, ~10 s.
- **28 prerendered routes** (7 locales × 4 static pages: locale root `''`, `login`,
  `sign-up`, `reset-request`). Parameterised (`:id/:token`) and wildcard routes are
  dynamic by design. Prerendered HTML verified under `dist/portal/browser/<locale>/`.
- **0 build warnings** after this prompt's fixes. The one historical warning —
  *"Module 'qrcode' used by ng-qrcode is not ESM"* (esbuild CommonJS bailout) — is
  pre-existing (present since before the prompt series) and is now explicitly
  acknowledged via `"allowedCommonJsDependencies": ["qrcode"]` in `angular.json`.
  Rationale: `qrcode` is a CJS transitive dependency of `ng-qrcode`; it is only ever
  pulled into the lazy QR-modal chunk (never the initial payload), and esbuild's
  CJS↔ESM interop works correctly. Revisit if `ng-qrcode` ever ships an ESM
  `qrcode`.

## B. Budgets + lazy-loading before/after

### Budget change (`angular.json`)

| Budget | Before | After | Rationale |
| --- | --- | --- | --- |
| `initial` warning | 2MB | **1.15MB** | Current initial is 1.07 MB → ~7 % headroom; a regression of ≳80 kB now warns. |
| `initial` error | 2MB | **1.5MB** | Accepted ceiling (~40 % above current). Warning ≠ error, as required. |
| `anyComponentStyle` | 2kB / 4kB | unchanged | Largest component style is `app.component.css` (1 565 B) — under the 2 kB warning; budgets already differentiated. |

### Measured sizes (raw / estimated transfer)

| Chunk | Before (commit `87b5687d`, prompt-02 baseline) | After (current, prompts 03–05) |
| --- | --- | --- |
| styles | 708.32 kB / 37.81 kB | 700.18 kB / 38.18 kB |
| main | 318.12 kB / 87.66 kB | 331.41 kB / 91.12 kB |
| polyfills | 34.67 kB / 11.39 kB | 34.67 kB / 11.41 kB |
| **Initial total** | **1.06 MB / 136.85 kB** | **1.07 MB / 140.71 kB** |
| Lazy: qrcode vendor (`ng-qrcode`+`qrcode`) | 143.85 kB / 32.48 kB | 146.16 kB / 33.14 kB |
| Lazy: icons vendor | 39.94 kB / 12.97 kB | 36.08 kB / 12.10 kB |
| Lazy: login / register / reset / reset-request / error | 10.04 / — / 7.01 / 3.95 kB / 953 B | 10.87 / 7.28 / 6.34 / 3.74 kB / 788 B |

"Before" was re-measured by building commit `87b5687d` in a throwaway git worktree
(package.json identical to HEAD at that point; `bulma-switch` temporarily restored
with `npm install --no-save`, then pruned).

### Honest finding: lazy-loading predates the measurement window

The prompt assumed prompt 03 introduced lazy routes and would shrink the initial
payload. Git archaeology (`git log -S loadComponent -- portal/src/app/app.routes.ts`)
shows `loadComponent` routes were introduced in **`b04c7920` (Angular v22 upgrade),
before the prompt series began**; prompt 01's recorded 1.06 MB baseline therefore
*already* reflects code-splitting. Prompt 03's route work was cleanup: removal of
leftover unused eager imports, literal paths declared before `:id/:token`, and
removal of the legacy `.`-marker scheme. Consequently:

- **Per-route chunks: confirmed present** — all five screens plus two shared vendor
  chunks are lazy in the current build (table above).
- **Initial payload did not shrink between prompt 02 and now**: +13.29 kB main JS
  (theme UI code, eye-icon imports, new shell) and −8.14 kB styles (theme CSS
  replaces `bulma-switch` + restyle), i.e. **+3.86 kB net transfer**. The ~180 kB of
  screen/vendor code was already outside the initial bundle at the baseline.
- A true pre-lazy measurement (commit `5406decb`, Angular 21 sources) was considered
  and rejected: building v21 sources against the Angular 22 toolchain would mix
  version skew into the numbers.

## C. Styles loading

- Final order (compiled into one `styles-HY2XCZN5.css`, 700.18 kB raw / 38.18 kB
  transfer): `bulma.css` → `_tokens.css` → `azura-theme.css` → `base.css` →
  `utilities.css` → `styles.css`.
- Prerendered HTML links the single bundle once. Beasties emits a second link with
  `media="print"` for the same file — standard critical-CSS media splitting, **not
  a duplicate Bulma**.
- Built-CSS spot checks: `--az-*` tokens present, `.az-btn-primary` present, Bulma
  card/progress variable overrides present, **zero** `bulma-switch` references.
- `bulma-switch` remains fully removed (angular.json, package.json, node_modules).

## D. Service worker

- **Bug found + fixed**: `ngsw-config.json`'s app group matched `/*.js.gz`, but the
  build emits plain `.js` — the pattern matched *nothing*, so `ngsw.json` precached
  only HTML/manifest/favicon/styles and **no JS at all** (offline support broken).
  Changed to `/*.js`.
- After rebuild, `ngsw.json` (per locale) precaches **14 files**: `main`,
  `polyfills`, all 7 lazy chunks, `styles-*.css` (the theme ships inside it ✓),
  `index.html`, `index.csr.html`, `manifest.webmanifest`, `favicon.ico`. SW index →
  `/portal/<locale>/index.csr.html`; `navigationUrls` standard (navigations → index,
  file-like paths excluded); `dataGroups` empty (no API caching — correct for auth
  flows).
- Registration config unchanged: `provideServiceWorker('ngsw-worker.js', { enabled:
  !isDevMode(), registrationStrategy: 'registerWhenStable:30000' })`. Verified
  `ngsw.json` (application/json) and `ngsw-worker.js` (application/javascript) serve
  200 under `/portal/en/` in the production-equivalent preview. Actual browser
  registration waits 30 s after app stability and was not observed in the headless
  DOM dump; HTTP-level verification is complete.
- **Fixed `serve:ssr:portal` script**: `node dist/portal/server/server.mjs` does not
  exist with `localize: true` (output is per-locale) → now
  `node dist/portal/server/en/server.mjs`. SSR verified: `/login/` and `/sign-up/`
  → 200.
- Known quirk (pre-existing, deliberately unchanged): the standalone per-locale SSR
  server resolves `browserDistFolder` to `server/browser`, which does not exist
  under `localize` (the real output is `dist/portal/browser`). It therefore cannot
  serve static assets/SW files, and unknown paths get an HTML 200 (SSR wildcard)
  instead of 404 — this also explains the cosmetic beasties "Unable to locate
  stylesheet" server-log warning. Acceptable for its role as an SSR fallback behind
  the backend's static file serving; a full fix needs locale-aware mounting
  (`/portal/<locale>/…` → `browser/<locale>/…`), i.e. backend-topology work.
- The realistic production preview used for verification: static-serve
  `dist/portal/browser` at `/portal` (mimics the backend's locale mapping). All
  sampled URLs 200 with correct content types (pages en/nl, `ngsw.json`, worker,
  styles, main.js, logo SVG).

## E. SSR specifics

- Prerender re-run clean: 28 routes, **no SSR errors**; the prompt-02 B8
  `isPlatformBrowser` guards hold (no `localStorage`/`navigator` throws).
- `<base href>`: prerendered per-locale pages carry the locale-aware rewrite
  `<base href="/portal/<locale>/">` (source config `baseHref: "/portal/"` ✓). This
  is what makes client-side routing correct in production: the backend serves
  `browser/<locale>/<page>/index.html`, and the client router then sees `/<page>/`.
- `ng serve` per-locale check (documented, pre-existing behaviour — not a
  regression): the dynamic dev server resolves `/portal/` → Login ✓ and unprefixed
  routes; **locale-prefixed dynamic paths do not map to locales** (the router
  consumes `nl`/`de`/… as path segments → `:id/:token` or wildcard). Production is
  unaffected because locale URLs are served as prerendered static files (above).
  Same behaviour class as the prompt-01 era.
- `server.ts` `APP_BASE_HREF: baseUrl` (empty at root mount — deferred from prompt
  03): for the SSR-fallback role this is benign — unknown/locale-prefixed paths
  render the Error page, which is the correct outcome for a fallback. Changing it
  would require locale stripping + locale-aware base handling coordinated with the
  backend; documented, not changed.

## F. i18n verification

- `npx ng extract-i18n` → exit 0. Regenerated `messages.xlf` is **byte-identical**
  to `src/locale/messages.xlf` → no new/obsolete keys since prompt 05 (53 units,
  7 locales). Root artifact deleted (repo convention: store in `src/locale/`).
- Build emits **0** "No translation found" warnings.
- Per-locale route/title resolution: see section E.

## G. Tests

- `npm run test -- --watch=false --browsers=ChromeHeadless` → **21/21 SUCCESS**,
  exit 0 (Chrome Headless 159, auto-resolved via `@puppeteer/browsers` cache).
- Spec sweep clean: no spec references removed behaviour (`topBarActivelang`,
  `toggleTopBarLang`, `hero`, `is-link`, `has-background`, RegisterComponent
  inheritance).

## Manual browser check (login route)

Production-equivalent preview (static `dist/portal/browser` at `/portal`), Chrome
Headless 159 (`--dump-dom`, `--virtual-time-budget=10000`, console logging):

- `/portal/en/login/`: HTTP 200, `<title>AZURA portal - Login</title>`, themed
  markup present (`.az-card`, `.az-btn-primary`), **0 console messages** — no JS
  errors or warnings from the page.
- First paint: the prerendered HTML contains the full screen (first paint does not
  wait for JS); beasties inlines critical CSS; initial JS transfer is 140.71 kB.
  (No numeric FCP — the headless CLI exposes no paint-timing API; structural
  verification + zero console errors is the quick manual check the prompt allows.)

## Known issues / follow-ups

1. Per-locale SSR server static-asset path gap (section D) — cosmetic for the
   fallback role; fix only if SSR is ever asked to serve assets.
2. Locale-prefixed dynamic routing (section E) — production relies on prerendered
   static files; if the backend ever delegates locale URLs to SSR, `server.ts`
   needs locale stripping + locale-aware base. Pre-existing since before the
   prompts.
3. Styles bundle ≈700 kB raw, mostly Bulma — pruning unused Bulma is a possible
   future optimisation (budgets currently have ~40 % headroom; not done here).
4. `allowedCommonJsDependencies: ["qrcode"]` silences the bailout warning
   deliberately (section A).
5. Beasties "Unable to locate stylesheet" line in the SSR server log — cosmetic
   server-bundle quirk under `localize`; browser CSS resolves fine.

## Config changes made by this prompt

- `angular.json`: initial budgets 2MB/2MB → **1.15MB warning / 1.5MB error**;
  added `"allowedCommonJsDependencies": ["qrcode"]`.
- `ngsw-config.json`: app-group pattern `/*.js.gz` → **`/*.js`** (SW now precaches
  all JS bundles).
- `package.json`: `serve:ssr:portal` → `node dist/portal/server/en/server.mjs`
  (the old path does not exist with `localize: true`).

## Next

Prompt 07: copy `src/themes/` (`_tokens.css`, `azura-theme.css`, `base.css`,
`utilities.css`) verbatim into the `frontend` app, then commit the working tree
(prompts 04–06 changes: modified app files + untracked `src/themes/`,
`prompts/04-…-notes.md`, `prompts/05-…-notes.md`, this report).
