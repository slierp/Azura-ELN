# Prompt 02 — Audit, Bug Fixes & Low-Risk Optimizations — Execution Notes

> Produced while executing `02-audit-and-bug-fixes.md` on 2026-12-23.
> Build: `source .nenv/bin/activate && npm run build` → **exit 0**, SSR + prerender,
> **28 static routes prerendered** (~9.6 s). Only remaining warning is the pre-existing
> `ng-qrcode` CommonJS bailout (deferred to prompt 06 per prompt 01 notes).

## B1 — Unguarded error access (FIXED)
All `err.error.detail` occurrences replaced with a module-local helper:
```ts
function errorDetail(err: unknown): string {
  const detail = (err as { error?: { detail?: string } })?.error?.detail;
  return detail ?? apiresponses.noresponse;
}
```
Applied in `login.component.ts` (login, auto_login, OTP branches), `register.component.ts`,
`reset-request.component.ts`, `reset.component.ts`. `err` is now typed `unknown` and the
status is read via a safe cast — no `any`, no crash on empty/string error bodies.

## B2 — Deprecated `substr()` (FIXED)
`reset.component.ts` now uses `substring` like `register.component.ts`. (Shared-helper
refactor of the QR extraction deferred to prompt 03, as the prompt allows.)

## B3 — Timer/subscription leaks (FIXED)
- Every component injects `DestroyRef`; all HTTP subscriptions use
  `takeUntilDestroyed(this.destroyRef)`.
- Every `setTimeout` id is stored in a `Set<...>` (`timers`) and cleared in
  `ngOnDestroy()` — no state writes after destroy.
- `ResetComponent` (extends `RegisterComponent`) has its own `showRequestFail` timer
  tracking and `override ngOnDestroy()` → `super.ngOnDestroy()`; `timers` in the base
  class is `protected` for this.

## B4 — Reactive-form checkbox binding (FIXED)
`login.component.html`: removed the bogus `checked="{{auto_login}}"` interpolation.
The `(click)="toggle_auto_login()"` handler remains and reads/writes the control value
cleanly via `setValue` + `markAsTouched`. Progress bar condition unchanged
(`auto_login?.value && auto_login_counter_enabled` — real boolean only).

## B5 — `updateOn: 'submit'` vs instant toggle (FIXED)
The `auto_login` control now uses `this.formBuilder.control(false, { validators:
[Validators.required], updateOn: 'change' })`, overriding the group's `updateOn: 'submit'`,
so the toggle reflects immediately. `submit()` still reads via `getRawValue()`.

## B6 — Double Bulma import (CONFIRMED GONE)
`bulma.css` + `bulma-switch` are injected exactly once via `angular.json`
`architect.build.options.styles`; `src/styles.css` contains no `@import` (removed in
prompt 01). Verified this run.

## B7 — Inconsistent failure handling (FIXED, scoped)
Magic numbers replaced with named constants in the new `src/app/app.constants.ts`:
`FAIL_NOTICE_MS` (5000), `FAIL_NOTICE_LONG_MS` (10000), `SUCCESS_NOTICE_MS` (1000),
`COPY_CONFIRM_MS` (3000), `AUTO_LOGIN_TICK_MS` (100), `AUTO_LOGIN_TICK_STEP` (0.1),
`AUTO_LOGIN_COUNTDOWN_MAX` (9.9). All failure/success notices now go through small
per-component helpers that cancel on destroy. Full centralization into a shared
helper/service remains prompt 03 scope.
## B8 — SSR safety (FIXED / VERIFIED)
- `app.service.ts`: injects `PLATFORM_ID`; `login()` localStorage/cookie writes and
  `get_auto_login_localstorage()` are guarded by a new private `isBrowser()` helper.
- `login.component.ts` constructor already guarded `get_auto_login_localstorage()` with
  `isPlatformBrowser`; kept.
- `register.component.ts` `navigator.clipboard` / `document` usage is click-only
  (browser event handlers) — safe by nature; `goToLink` already checks `defaultView`.
- `Location.stripTrailingSlash` monkey-patch: **kept unchanged** (see important finding
  below). Verified it does not throw during SSR/prerender: build prerendered 28 routes
  with exit 0, and the SSR server rendered pages with no errors in the log.

### ⚠ Important finding — the monkey-patch IS live
The patch assigns a **static** `Location.stripTrailingSlash`, and `@angular/router`
actually calls `Location.stripTrailingSlash(...)` (e.g. route-equality checks in the
compiled router). It therefore affects routing semantics. It was briefly removed during
this prompt; an SSR smoke test showed the rendered components changed vs. HEAD, so it
was **restored verbatim** (comment added in `app.config.ts`). The pre-existing
"wrong component for non-root URLs" bug from the prompt 01 notes is **unchanged** and
remains prompt 03 scope (routing fixes explicitly excluded here).

## Low-risk optimizations (DONE)
- **`err` typing**: `unknown` + safe casts + `errorDetail()` helper (see B1).
- **`auto_login_progress()`**: replaced the recursive `setTimeout` with
  `interval(AUTO_LOGIN_TICK_MS).pipe(takeWhile(...), takeUntilDestroyed(this.destroyRef))`.
  Same UX: 0.1 per 100 ms up to 9.9 (~10 s), then `auto_login_submit()`; stops silently
  if toggled off; no leak on destroy. Method renamed `startAutoLoginCountdown()`
  (private; was only called from the constructor).
- **Magic numbers** → named constants (see B7).
- **`javascript-obfuscator`**: not referenced anywhere in source or build config —
  **removed from `dependencies`** (lockfile synced with `npm install`). If obfuscation is
  ever wanted, re-add as a `devDependencies` entry and wire it into a build step.

## Verification performed
1. `npm run build` → exit 0, 28 prerendered routes, no new warnings.
2. `npx tsc -p tsconfig.spec.json --noEmit` → exit 0 (specs still type-check; they are
   trivial "should create" tests that assert no old behavior, so no spec updates needed).
3. SSR smoke test (`node dist/portal/server/en/server.mjs`, fetch `/portal/`,
   `/portal/en/login/`, `/portal/en/sign-up/`, `/portal/en/reset-request/`):
   all HTTP 200, no server-side errors; titles **identical to a HEAD build** run in the
   same harness (confirms no behavior regression from this prompt).
4. `grep` sweep: no `substr(`, no unguarded `err.error.detail`, no stray untracked
   `setTimeout` — every remaining `setTimeout` is tracked and cleared on destroy.

## Tests (karma) — GREEN (Chrome installed for testing, 2026-12-23 follow-up)
Chrome for Testing **159.0.8154.112** installed non-invasively (no system packages).

**Follow-up (same day) — made portable:** `@puppeteer/browsers` added as a devDependency
and `package.json` `"test"` now runs `scripts/run-tests.mjs`, which:
1. honours a pre-set `CHROME_BIN`;
2. otherwise finds an existing Chrome under the cache dir (`~/.cache/puppeteer`,
   override with `PORTAL_CHROME_DIR`);
3. downloads current stable Chrome for Testing there if nothing is found;
4. sets `CHROME_BIN` and forwards all args to `ng test`.

Verified both paths on this machine: cache-reuse (no download) and fresh-download
(empty `PORTAL_CHROME_DIR`) → suite green in both.

Run the suite with:
```bash
source .nenv/bin/activate
npm run test -- --watch=false --browsers=ChromeHeadless
```
Result: **TOTAL: 9 SUCCESS** (exit 0), Chrome Headless 159.

### Spec fixes required to get green (pre-existing breakage — first test run ever)
The specs had never been runnable in this environment (prompt 01: no Chrome), so latent
defects surfaced. Fixed per the prompt 02 DoD ("update specs if they assert old behavior"):
1. **All five component specs** (login, register, reset, reset-request, error) failed with
   `NG0201: No provider found for ActivatedRoute` — `RouterLink` requires router
   providers. Added `providers: [provideRouter([])]` to each `TestBed` config.
2. **`app.component.spec.ts` "should render title"** asserted the old Angular-CLI
   scaffold (`h1` containing "Hello, portal"); the actual template renders an `h2`
   "AZURA" brand header. Updated the assertion to match the real template (renamed to
   "should render the AZURA brand header") and added `provideRouter([])` there too.
No production code was changed for the tests.

## Pre-existing issues carried forward (NOT fixed here, per prompt rules)
1. **Wrong component for non-root URLs** (prompt 01 hand-off #1) — routing semantics are
   prompt 03 scope. Confirmed still present and unchanged by this prompt.
2. **No root `index.html` in `dist/portal/browser/`** — only locale-prefixed routes are
   prerendered (prompt 01 hand-off #2, prompt 06 scope). Still present.
3. **`serve:ssr:portal` script path is stale**: `package.json` points at
   `dist/portal/server/server.mjs`, but the Angular 22 i18n build emits locale-specific
   bundles at `dist/portal/server/{locale}/server.mjs` (no root `server.mjs`). The
   `serve:ssr` script fails as-is. Fix in prompt 06 (or point it at a locale bundle /
   adjust `server.ts`).
4. `ng-qrcode` CommonJS optimization-bailout warning (prompt 01 hand-off #3, prompt 06).

## DoD checklist (prompt 02)
- [x] B1–B8 fixed (B8 patch verified SSR-safe and intentionally preserved)
- [x] `npm run build` green (exit 0, 28 prerendered routes)
- [x] No timer leaks (all timers tracked + cleared in `ngOnDestroy`; subscriptions via
      `takeUntilDestroyed`)
- [x] Malformed server responses render the error toast instead of crashing (B1)
- [x] No unused prod dependencies (`javascript-obfuscator` removed)
- [x] `npm run test` green — **9/9 SUCCESS** (ChromeHeadless, Chrome 159 via
      `@puppeteer/browsers`; see "Tests (karma)" section above for the exact command)