# Prompt 05 — Modern UI Implementation — Execution Notes

> Produced while executing `05-modern-ui-implementation.md` on 2026-12-23.
> Build: `source .nenv/bin/activate && npm run build` → **exit 0**, SSR + prerender,
> **28 static routes prerendered** (~9.5 s). Tests: `npm run test -- --watch=false
> --browsers=ChromeHeadless` → **21/21 SUCCESS**. i18n: `npx ng extract-i18n` →
> **53 trans-units**, every locale file well-formed with **53/53 targets**; no
> "No translation found" warnings at build. Only remaining build warning is the
> pre-existing `ng-qrcode` CommonJS bailout (prompt 06 scope).

## Theme package extensions (prompt-05 vocabulary)

`src/themes/utilities.css` grew a second section (all token-driven, portable to
the `frontend` app): `.az-card-title`, `.az-btn-primary` (+ `.az-btn-sm`, with
hover/focus-visible/disabled states), `.az-notice` (+ `-sm`, `-danger`,
`-success`; translucent `color-mix` tints with a plain `--az-surface-alt`
fallback when `color-mix` is unsupported), the `.az-switch` family
(`.az-switch` / `-input` / `-track` / `-text` — visually-hidden focusable
checkbox + pill track + knob, checked state from `--az-primary`),
`.az-input-toggle` + `.az-input--toggle` (password show/hide button inside a
`.control`), `.az-dialog` (modal surface: `--az-surface` + border + radius-lg +
shadow), `.az-divider`, `.az-links`, `.az-checklist` (✓ via `li::before`,
decorative — not a translatable string), `.az-field-hint`.

`src/themes/azura-theme.css` gained one component-level override:
`.progress { --bulma-progress-value-background-color: var(--az-primary); }`
(Bulma declares that variable locally on `.progress`, so a `:root` override
would not take — same trap as `.box`/`.card`).

`src/themes/README.md` updated (utility table + bulma-switch note).

## Shell (`app.component.*`)

- `columns is-centered` (100vh) replaced by `.az-shell`: flex column,
  `min-height: 100vh`, subtle `linear-gradient(168deg, --az-surface-alt →
  --az-bg)`, centered `max-width: 27rem` main column — all styles in
  `app.component.css` (app-specific, token-driven).
- Brand: text `AZURA` `<h2>` replaced by `src/assets/azura_logo.svg`
  (`<img class="az-logo">`, `alt="AZURA"` — brand wordmark, consistent with the
  existing hardcoded "Copyright © AZURA APP"), wrapped in the existing
  `routerLink="/login"` anchor (`title="{{buttonfields.back}}"`). Intrinsic
  `width/height` attrs kept for CLS.
- Language bar: unchanged data source (`LanguageService.language_links()`,
  `@for` + `aria-current`); restyled as pill buttons (`.az-lang-pill`,
  current locale filled with `--az-primary`).
- Footer: `.az-muted` small text. Dead `topBarActivelang`/`toggleTopBarLang()`
  removed (no template reference). The `.noprint` spacer divs and their print
  rule were dropped — the flex shell replaces them.
- `app.component.spec.ts`: brand-header test now asserts the logo img
  (`.az-brand-link img`, alt contains AZURA, src contains azura_logo.svg).

## Screens (login, register, reset-request, reset, error)

- Hero `section` + `box has-text-light has-background-dark` pattern replaced by
  `.az-card` + `.az-card-title` `<h1>`; the theme owns all colors.
- Labels → `.az-field-label`; inputs keep Bulma `.input.is-medium` + left FA
  icon; every `is-link` removed (confirmed no-op: Bulma 1.0 has no
  `.input.is-*` color variants; focus ring derives from `--bulma-focus-*` →
  link triplet → `--az-primary`).
- Validation + success/failure banners → `.az-notice` family (was scattered
  `notification is-danger/is-success is-light`).
- Submit buttons → `.az-btn-primary` (FA icons kept); login-success "click
  here" → `.az-btn-primary.az-btn-sm`.
- Password fields: show/hide eye toggle (`faEye`/`faEyeSlash`, `type="button"`,
  `aria-label` from new `uifields.show_password`/`hide_password`,
  `aria-pressed`), `autocomplete="current-password"` (login) /
  `"new-password"` (register, reset ×2) added so browser autofill keeps
  working; reactive-form contracts untouched. Login uses `show_password`,
  reset uses `show_password1`/`show_password2`.
- Auto-login switch: `bulma-switch` classes replaced by the theme's own
  `.az-switch` markup (label wraps hidden checkbox + track + text). The
  `(click)="toggle_auto_login()"` handler is preserved — label activation
  dispatches a synthetic click on the input, so the prompt-02 B4/B5 behavior
  (setValue + markAsTouched + counter reset) is unchanged. Countdown
  `<progress>` now shows as a standalone field (was a 3-column row) and gets
  the brand fill from the `azura-theme.css` override.
- Register: password requirements presented as a `.az-surface.az-checklist`
  panel; hints → `.az-field-hint`. QR modal invocation unchanged.
- Error screen: themed `.az-card` + `.az-muted` copy + `.az-btn-primary` go
  back; stray `has-background-light` wrapper and trailing spacer removed.
- Secondary links (sign-up / reset / login-as-existing) → `.az-divider` +
  `.az-links` (base.css already colors `a` with `--az-primary`).

## QR / OTP modals

- Both modals keep their Bulma `.modal` mechanics (backdrop click, `modal-close`,
  ESC on the QR modal, focus handling from prompt 03) — only styling changed:
  `.modal-content az-dialog p-4`, notices → `.az-notice`, store/copy buttons →
  `.az-btn-primary` (disabled copy-confirm state styled by the button).
- `two-factor-qr-modal.component.css`: themed `pre/code` secret block
  (`--az-bg` well, wrap-anywhere) + `.az-qr-frame` (white padded frame so the
  dark QR modules keep full scan contrast on the dark dialog).

## bulma-switch removed

Only consumer was the login toggle. Removed from `angular.json` styles,
`package.json` dependencies (`npm install` synced the lockfile; `npm ls
bulma-switch` → empty), and the `src/styles.css` comment updated.

## i18n

Two new `$localize` strings (`uifields.show_password` = "Show password",
`uifields.hide_password` = "Hide password"; ids `5554528553553249088` /
`1446670643492611810`). Workflow per prompt 03: `npx ng extract-i18n` (writes
`./messages.xlf` at root) → copied to `src/locale/messages.xlf`, root artifact
deleted → `<target>` translations added to all six locale files
(nl/de/fr/it/es/pt) after the `qr_dialog` unit, matching existing indentation.
Validated with `xml.etree`: all 7 files well-formed, 53 units, 53 unique ids,
locale files 53/53 targets.

## Verification

- `npm run build` exit 0; prerendered `en/login`, `en/sign-up`,
  `en/reset-request`, `de/login`, `it/reset-request` checked: localized titles,
  `az-shell`/`az-brand-link`/`az-logo`/`az-lang-pill`/`az-card` markup present.
  (The error page is the wildcard route — rendered dynamically, never
  prerendered; same as before.)
- Class sweep: no `has-background-dark`, `has-text-light/dark/white`,
  `has-background-light/grey*`, `is-link`, `is-dark`, `notification`, `hero`,
  `switch`, `noprint`, `menu`, `content`, `is-size-7` left in any `src/app`
  template.
- Dynamic SSR smoke: `node dist/portal/server/en/server.mjs` + fetch
  `/some-bad-path/` → error screen renders themed (az-card, logo, langbar,
  az-btn-primary); `/en/login/` link points at `styles-*.css` which exists in
  `dist/portal/browser/en/`. (The server log's beasties "Unable to locate
  stylesheet" warning is the pre-existing server-bundle quirk noted after
  prompt 03 — cosmetic, browser CSS unaffected.)
- Tests 21/21 (app shell spec updated for the logo header).

## Follow-ups

- Prompt 06: re-check budgets — the theme added ~150 lines of utility CSS and
  the switch/dialog vocabulary; styles bundle grew slightly over prompt 04.
- Prompt 07: copy `src/themes/` verbatim; the new utilities travel with it
  (`_tokens.css` + `azura-theme.css` + `base.css` + `utilities.css` — no
  app-specific code).
