# Prompt 02 — Audit, Bug Fixes & Low-Risk Optimizations

## Objective
Fix concrete defects and apply safe, behavior-preserving optimizations identified during
audit. Do NOT change visual design yet (that is prompts 04–05). Keep every screen
functionally identical, only more correct and robust.

## Context
Always: `source .nenv/bin/activate` before commands. Run `npm run build` after.

## Confirmed bugs to fix (with file + reason)

### B1. Unguarded error access → runtime crash
Files: `login.component.ts`, `register.component.ts`, `reset.component.ts`,
`reset-request.component.ts`.
Pattern used:
```ts
this.error = `${err.status} ${err.error.detail || apiresponses.noresponse}`;
```
When the backend returns an empty body or a string error, `err.error` is `undefined`/a
string and `.detail` throws. Replace every occurrence with optional chaining:
```ts
const detail = err?.error?.detail ?? apiresponses.noresponse;
this.error = `${err.status} ${detail}`;
```
Do the same for the OTP branch in `login.component.ts` (`err.error.detail`).

### B2. Deprecated `substr()`
File: `reset.component.ts` uses `this.qrcode.substr(secretIndex + 7)` while
`register.component.ts` correctly uses `substring`. Standardize on `substring` (and, if you
refactor QR extraction into a shared helper per prompt 03, do it once).

### B3. Memory leaks — timers never cancelled
Files: `login.component.ts` (`auto_login_progress()` recursive `setTimeout`, `showLoginFail`
timer, `login_success` timer), `register.component.ts` (`register_fail` timers,
`text_copy_confirm` timer), `reset-request.component.ts` / `reset.component.ts`
(`showRequestFail` timer).
Fix: track every `setTimeout` id and clear them in `ngOnDestroy()`, OR (preferred) use
`takeUntilDestroyed(this.destroyRef)` from `@angular/core/rxjs-interop` for reactive work
and a single helper that stores timer ids and clears them on destroy. Ensure no state is
written after the component is destroyed.

### B4. Reactive-form control bound incorrectly
File: `login.component.html` — the auto-login checkbox:
```html
<input formControlName="auto_login" type="checkbox" ... checked="{{auto_login}}" (click)="toggle_auto_login()">
```
`checked="{{auto_login}}"` interpolates a `FormControl` **object**, not a boolean, and mixing
`formControlName` with `(click)` + manual `setValue` fights the form. Let the reactive form
own the value: drop the bogus `checked` attribute; if you keep the click toggle, make it
read/write the control value cleanly (see B5). Ensure the "progress bar" only shows for a
real boolean `auto_login?.value`.

### B5. `updateOn: 'submit'` vs instant toggle
The login form uses `{ updateOn: 'submit' }`, so `auto_login` only updates on submit, yet
`toggle_auto_login()` + the progress bar expect the value immediately. Make the auto-login
toggle reflect immediately (either control-level `updateOn: 'change'` for that control, or
keep the explicit `setValue` + `markAsTouched`) so the progress bar/checkbox state is
consistent. Keep `submit()` reading the correct value via `getRawValue()`.

### B6. Double Bulma import (already started in prompt 01 — confirm it is gone)
Verify `bulma.css` is loaded exactly once via `angular.json`.

### B7. Inconsistent failure handling
`login.component.ts` has `showLoginFail()`/`redirectAndShowSuccess()` helpers, but
`register.component.ts` and `reset-request.component.ts` inline `setTimeout(...)` with
magic numbers (5000/10000). Centralize this behavior (a tiny shared helper or service in
prompt 03) so timeouts are named constants and cancel on destroy (ties into B3).

### B8. SSR safety
`app.service.ts` / components touch `localStorage`, `navigator.clipboard`, `document`. The
project uses SSR + prerender. Confirm all such access is browser-only. Use
`isPlatformBrowser(this.platformId)` guards (inject `PLATFORM_ID`) anywhere
`localStorage`/`navigator` is used during init (e.g. login constructor reads
`get_auto_login_localstorage()`). The `Location.stripTrailingSlash` monkey-patch in
`app.config.ts` runs during prerender — verify it does not throw under SSR.

## Low-risk optimizations
- **`err` typing**: introduce a small typed error shape
  (`interface ApiError { status: number; error?: { detail?: string } }`) instead of `any`.
- **`auto_login_progress()`**: replace the 0.1-step recursive `setTimeout` with a clearer
  tick using `timer`/`interval` from RxJS (cleaned via `takeUntilDestroyed`), keeping the
  same ~1s countdown UX.
- **Magic numbers** for timeouts → named constants (e.g. `FAIL_NOTICE_MS`,
  `AUTO_LOGIN_COUNTDOWN_MS`).
- **Unused dependency**: `javascript-obfuscator` is in `dependencies` but not referenced
  anywhere. Either wire it into a production build step or (default) MOVE it to
  `devDependencies` / remove it and note why. Do not leave unused prod deps.

## What NOT to do here
- Do not restyle, do not change routing semantics, do not restructure inheritance
  (that's prompt 03). Keep this prompt's changes small and verifiable.

## Definition of Done
- All B1–B8 fixed; build green; `npm run test` green (update specs if they assert old
  behavior). No timer leaks (verify by leaving the login page and confirming no delayed
  state writes). Error toasts render instead of crashing for malformed server responses.
