# Prompt 03 — Architecture Refactor (structure, reuse, a11y)

## Objective
Improve structure so the codebase is maintainable, reusable, and reusable for theming.
Behavior stays identical. Always `source .nenv/bin/activate`; keep build green.

## A. Replace bad inheritance: `ResetComponent extends RegisterComponent`
`reset.component.ts` extends `RegisterComponent` purely to reuse the QR/2FA-enrolment modal
and `copyText()`/`goToLink()`. This couples two unrelated forms and drags register state in.
Refactor with **composition**:
- Extract the QR enrolment UI (`qrcode_mode` block, copy button, store links) into a
  standalone `TwoFactorQrModalComponent` in `src/app/shared/`, with inputs
  (`qrcode`, `qrcodeCopyText`) and outputs (`closed`). Reuse it in both `register` and `reset`.
- Move `copyText()` and `goToLink()` into a `ClipboardService` (or `UiService`) in
  `src/app/shared/`, used by the modal. Keep the `navigator.clipboard` + fallback logic and
  add an `isPlatformBrowser` guard.
- After extraction, `ResetComponent` should NOT extend `RegisterComponent`.

## B. Shared "notice" behavior
Introduce a small `NoticeService` (or a `formErrors` helper) so login/register/reset/reset-
request share the same success/failure message state with named timeouts and auto-clear
(on-destroy safe). Each component subscribes with `takeUntilDestroyed`.

## C. Lazy-load routes
`app.routes.ts` currently eager-imports all five components. Convert to lazy standalone
routes:
```ts
{ path: 'login/.', title: azura + routefields.login,
  loadComponent: () => import('./login/login.component').then(m => m.LoginComponent) }
```
Keep the exact same `path`s (including the `/.` convention), `title`, and the
`:id/:token/.` reset route. Preserve the wildcard `**` → error route last.

## D. Centralize routing/URL logic
The trailing-slash workaround (`/.` suffix + `Location.stripTrailingSlash` patch in
`app.config.ts`) is fragile and spread across templates (`routerLink="/login/."`, hardcoded
`href="/portal/en/"` in `app.component.html`). Without changing the external URL convention:
- Move the patch into a dedicated, well-commented file
  (e.g. `src/app/core/url.ts`) and import it for side effect, or convert it to an
  `APP_INITIALIZER`/provider with clear docs on why it exists and the backend contract it
  satisfies.
- Replace hardcoded `/portal/<lang>/` links in `app.component.html` with data from the
  existing `languages` enum via a loop (`@for`) so adding/removing a locale is one edit.
- Provide a `LanguageService` that exposes the available locales + the current one and the
  correct switch URLs (use `Location`/`DOCUMENT`), so the language bar and any future
  component share one source of truth.

## E. Tidy services & config
- `app.service.ts`: keep API methods; type their responses with small interfaces instead of
  `any`/`object`. Add `isPlatformBrowser` guards for `localStorage`/`document` writes that
  run during SSR.
- `app.config.ts`: remove the commented-out "Original" block; ensure providers are the
  final, intentional set.
- Remove now-empty `.spec.ts` clutter or update to new structure — keep tests meaningful.

## F. Accessibility & semantics (structural only)
- Every input keeps its `<label for>`; ensure ids are unique across modals.
- QR `<qr-code>` gets `aria-label`/alt text describing purpose.
- Modals: add `role="dialog"` + `aria-modal="true"` and basic focus handling; ensure the
  `delete`/`modal-close` buttons have `aria-label`.
- Language switch links: mark current locale with `aria-current="true"`.

## G. Consistent naming / lint
Adopt one naming convention for fields already used (`snake_case` for the enum field
objects). Align any new code. Keep standalone `imports[]` arrays minimal and correct.

## Definition of Done
- `ResetComponent` no longer extends `RegisterComponent`; QR UI is a shared component.
- Routes lazy-load; URLs and language switching centralized with a single source of truth.
- `NoticeService`/`ClipboardService` in place and reused. Build green, tests green, no
  functional/visual regressions.
