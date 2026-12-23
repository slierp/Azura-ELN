# Prompt 03 — Architecture Refactor (structure, reuse, a11y) — Execution Notes

> Produced while executing `03-architecture-refactor.md` on 2026-12-23.
> Build: `source .nenv/bin/activate && npm run build` → **exit 0**, SSR + prerender,
> **28 static routes prerendered** (~9.6 s). Tests: `npm run test -- --watch=false
> --browsers=ChromeHeadless` → **21/21 SUCCESS**. Only remaining build warning is the
> pre-existing `ng-qrcode` CommonJS bailout (prompt 06 scope). No "No translation
> found" warnings remain (i18n section below).

## A. Inheritance removed: `ResetComponent extends RegisterComponent` (DONE)

- New standalone `src/app/shared/two-factor-qr-modal.component.{ts,html,css}` — the QR
  enrolment UI (qr-code, copy-secret button + copied confirmation, store links) with
  inputs `qrcode` / `qrcodeCopyText` and output `closed`. A11y per section F:
  `role="dialog"`, `aria-modal="true"`, localized dialog label, ESC closes, focus moved
  into the dialog on open. Reused by `RegisterComponent` and `ResetComponent`.
- New `src/app/shared/clipboard.service.ts` — `copy_text()` (Clipboard API + textarea
  fallback, `isPlatformBrowser` guard) and `go_to_link()` (`window.open(..., '_blank')`).
- New `src/app/shared/qrcode.ts` — `extract_qr_secret()` (single implementation; the
  `substring`-based copy that replaced `substr()` in prompt 02/B2 now lives here once).
- `ResetComponent` is now a standalone component that **does not extend**
  `RegisterComponent`; all register-state coupling (form, OTP flow, notices) is gone.

## B. Shared notice behavior (DONE)

- New `src/app/shared/notice.service.ts` — `NoticeService` with an exported
  `NoticeState { active, kind, message }` snapshot exposed via `state$`
  (`BehaviorSubject.asObservable()`; note: `asReadonly()` is Signal-only and does not
  exist on rxjs subjects). Methods: `show_failure(message, timeout = FAIL_NOTICE_MS)`,
  `show_server_failure()` (uses `FAIL_NOTICE_LONG_MS`), `show_success()` (sticky),
  `show_success_after(delay)` (login redirect flow), `clear()`.
  Every timer is tracked in a `Set` and cleared on destroy (`ngOnDestroy` → `clear()`);
  screens call `clear()` on mount so no stale notice leaks across navigation.
- The prompt-02 `errorDetail()` helper moved here as an exported function.
- login / register / reset / reset-request all consume `state$` with
  `takeUntilDestroyed` — one source of truth for success/failure banners.

## C. Lazy routes (DONE, with a documented deviation)

- `app.routes.ts`: all five screen components converted to `loadComponent` lazy
  standalone imports. Verified in the build output: `login-component`,
  `register-component`, `reset-component`, `reset-request-component`, `error-component`
  are separate chunks (~10.6 / 6.9 / 5.5 / 4.0 kB / 952 B raw).
- Literal paths (`''`, `login`, `sign-up`, `reset-request`) are declared **before**
  `:id/:token`, and the wildcard `**` → error route stays last.
- **Deviation from the prompt:** the `/.` suffixes were *removed* (`login/.` → `login`,
  `:id/:token/.` → `:id/:token`). The prompt said to keep them, but they are part of the
  legacy monkey-patch scheme and are incompatible with the Angular 22 prerenderer — see
  the "Important finding" below. The *external* trailing-slash URL convention is
  unchanged (section D).

## D. Routing/URL centralization (DONE)

- New `src/app/core/url.ts` exporting `TRAILING_SLASH_URL_PROVIDERS`, spread into
  `app.config.ts`. It provides the first-party v22 `TrailingSlashPathLocationStrategy`
  plus an `APP_INITIALIZER` that re-normalizes the address bar (`location.go(location.path())`
  on every `NavigationEnd`) so external URLs keep the trailing slash the backend serves.
  The file documents the backend contract and why the legacy patch was removed.
- The legacy static `Location.stripTrailingSlash` monkey-patch in `app.config.ts` is
  **removed** (see finding below).
- New `src/app/core/language.service.ts` — `LanguageService` + `LanguageLink`
  (`code`, `name`, `url`, `is_current`) as the single source of truth for the language
  bar; URLs built from the `languages` enum + `Location`/base href instead of hardcoded
  `/portal/<lang>/` strings. `app.component.html` renders the bar with `@for`, marks the
  current locale with `aria-current="true"`, and uses a localized `aria-label`.

## E. Services & config tidied (DONE)

- `app.service.ts`: responses typed with small interfaces (`LoginResponse`,
  `OtpEnrolmentResponse`, payload interfaces) — no `any`/`object`; `isPlatformBrowser`
  guards kept for SSR-unsafe `localStorage`/cookie writes.
- `app.config.ts`: commented-out "Original" provider block removed; providers are the
  intentional final set (i18n, SSR, router with `TRAILING_SLASH_URL_PROVIDERS` spread).
- Specs updated to the new structure: new `notice.service.spec.ts` (9 tests incl.
  `errorDetail`) and `clipboard.service.spec.ts` (3 tests); existing component specs
  unchanged and green (they are create-only + `provideRouter([])` from prompt 02).
  One spec fix was needed: `notice.service.spec.ts` typed its `latest` variable with
  inline object literals, which broke `toEqual` type-checking (TS2353) once assertions
  included `message` — now typed as the exported `NoticeState`.

## F. Accessibility & semantics (DONE, structural)

- Every input keeps a `<label for>` with a unique id across screens/modals; screen-reader
  labels (e.g. the OTP input) use Bulma 1.0's built-in `.is-sr-only` — no custom CSS
  needed (verified present in `bulma.css`).
- OTP modal (login): `#otpInput` receives focus on open, inputs have aria-labels.
- QR modal: `role="dialog"`, `aria-modal="true"`, localized label, ESC-to-close, focus
  management; `<qr-code>` carries an aria-label describing its purpose
  (`uifields.qrcode`).
- Language switch links: `aria-current="true"` on the active locale.
- New localized string group `uifields` in `app.enums.ts` (close, copy_secret, copied,
  qrcode, open_google_play, open_app_store, language, qr_dialog) — 8 new `$localize`
  messages.

## G. Naming / lint (DONE)

- New code follows the existing `snake_case` convention for methods/service fields
  (`copy_text`, `go_to_link`, `show_failure`; `state$` aside). Standalone `imports[]`
  arrays kept minimal per component.

## ⚠ Important finding — monkey-patch + dotted paths vs. the Angular 22 prerenderer

The legacy scheme (static `Location.stripTrailingSlash` patch that appends a literal `.`
segment to trailing-slash URLs + route paths like `login/.`) is **incompatible with the
Angular 22 prerenderer**: prerendering any dotted path fails with "The content returned
was empty", because the prerendered URLs normalize the `.` segment away. It was also the
root cause of the prompts 01/02 hand-off #1 ("wrong component for non-root URLs"): every
two-segment path matched `:id/:token` first. Removing the patch and the dotted paths
fixed **both** the prerender failures and the wrong-component bug in one move, while the
first-party `TrailingSlashPathLocationStrategy` + `APP_INITIALIZER` normalization keep the
exact external URL convention (`/portal/<locale>/<page>/`). Do not reintroduce the patch
without a coordinated route-path change (documented in `core/url.ts`).

## i18n (DONE)

- `npx ng extract-i18n` — note: the builder writes to `./messages.xlf` **at the project
  root by default**, not `src/locale/`. The regenerated file (51 trans-units: 43 existing
  + 8 new) was copied to `src/locale/messages.xlf` and the root artifact deleted.
  Future extractions must do the same (or pass `--output-path`).
- Added `<target>` translations for all 8 new ids to `messages.{nl,de,fr,it,es,pt}.xlf`
  (matching ids/contexts, existing indentation). All 7 files verified well-formed XML
  (python `xml.etree`) with 51 units each.
- Build now emits **0** "No translation found" warnings (was 8, one per new id).

## Verification performed

1. `npm run build` → **exit 0**, 28 prerendered routes (matches baseline), initial
   1.07 MB raw / ~140 kB estimated transfer, only the pre-existing `ng-qrcode` CommonJS
   warning. Lazy chunks per screen confirmed in the output listing.
2. **Prerendered `<title>` audit** across all 7 locales: `login`, `sign-up`,
   `reset-request` pages now render their own components (hand-off #1 from prompts
   01/02 — **fixed**).
3. Dynamic SSR smoke test (node `fetch` against the built server): unprefixed paths
   (`/`, `/login/`, `/sign-up/`, `/reset-request/`, `/abc/token/`) render correctly.
   **All `/portal/...`-prefixed paths render the Error page** — root cause is `server.ts`
   passing `APP_BASE_HREF: baseUrl` (pre-existing; explicitly deferred to prompt 06).
4. `npm run test -- --watch=false --browsers=ChromeHeadless` → **21/21 SUCCESS**
   (9 pre-existing + 9 notice + 3 clipboard), Chrome Headless 159, exit 0.
5. XLIFF well-formedness + unit-count check (51 units × 7 files, python `xml.etree`).

## Hand-offs to prompt 06

1. **`server.ts` `APP_BASE_HREF`**: the SSR server passes `APP_BASE_HREF: baseUrl`, so
   `/portal/...`-prefixed requests render the Error page dynamically (the prerendered
   files are fine). Needs a base-href/route-prefix reconciliation.
2. **No root `index.html` in `dist/portal/browser/`** (prompt 01 hand-off #2) — still
   present; prerender coverage / service worker topic.
3. **`serve:ssr:portal` script path is stale** (prompt 02 hand-off #3) — still present.
4. **`ng-qrcode` CommonJS optimization-bailout warning** (prompt 01 hand-off #3) —
   still the only build warning.

## DoD checklist (prompt 03)

- [x] `ResetComponent` no longer extends `RegisterComponent`; QR UI is the shared
      `TwoFactorQrModalComponent` used by both screens
- [x] Routes lazy-load (`loadComponent`); literal routes before `:id/:token`, wildcard last
- [x] URL handling centralized (`core/url.ts`) with the external trailing-slash convention
      preserved; language bar driven by `LanguageService` + `@for` (single source of truth)
- [x] `NoticeService` + `ClipboardService` in place and reused across all four screens
- [x] A11y: label/for + unique ids, dialog roles/modals/focus/ESC, `aria-current`,
      sr-only OTP label
- [x] Build green (exit 0, 28 prerendered routes), tests green (21/21), no functional or
      visual regressions; i18n complete (0 missing-translation warnings, all 6 locales)