# Prompt 05 — Modern UI Implementation (restyle every screen)

## Objective
Using the theme from prompt 04, make all five screens (`login`, `register`,
`reset-request`, `reset`, `error`) + the app shell (`app.component`) look modern and
polished. No new features; behavior identical. Always `source .nenv/bin/activate`; keep
build green and i18n intact.

## Global shell (`app.component.html/.css`)
- Replace the full-height Bulma `columns is-centered` layout with a modern centered
  card layout driven by theme tokens: subtle background (gradient using `--az-bg` →
  `--az-surface-alt`), a centered "auth card" (`.az-card`) with soft shadow + radius.
- Top brand: use the existing `src/assets/azura_logo.svg` in the header instead of a plain
  text `AZURA`; make it a real link to the login/home route.
- Language bar: render with `@for (loc of locales)` (from `LanguageService`, prompt 03),
  pill-style buttons, current locale marked (`aria-current`). Remove hardcoded
  `href="/portal/en/"`-style anchors.
- Footer copyright: small muted text (`.az-muted`).

## Card / hero pattern (login, register, reset-request, reset)
Replace the pattern
```html
<section class="hero is-link is-small">... </section>
<div class="box has-text-light has-background-dark p-4"> ... </div>
```
with a themed card: a `.az-card` with a title area and a body, colors from tokens. Remove
hardcoded `has-background-dark` / `has-text-light` / `is-link` from content and let the
theme own it.

## Forms (login, register, reset-request, reset)
- Consistent field component look: labels (`.az-field-label`), inputs with left icon,
  comfortable sizing, clear focus state from the theme's focus ring.
- Inline validation messages styled as `.az-*` notice (danger) instead of raw
  `notification is-danger is-light` scattered classes.
- Primary buttons: single themed primary style (`.az-btn-primary` from prompt 04 utilities,
  or a themed `button`); keep the Font Awesome icons already in use.
- Password fields: keep browser autofill (`autocomplete`) working; add a show/hide toggle
  (eye icon) — pure UI improvement, no contract change.
- Auto-login switch: restyle to a modern toggle using theme tokens (drop reliance on the
  `bulma-switch` utility classes if the theme provides its own toggle); keep the reactive-
  form behavior fixed in prompt 02 (B4/B5).
- Register: keep the password-requirements list and 2FA QR modal, but present requirements
  as a clean checklist panel.
- QR / OTP modals: use themed dialog styling (surface, radius, shadow), keep behavior from
  prompts 02–03.

## Error screen
- Make it a friendly themed card with the "go back" primary button; no stray
  `has-background-light` (which clashes with the dark theme).

## Responsiveness & polish
- Card is fluid up to a max width; stacks well on mobile (match the existing
  `is-mobile`/`is-centered` intent with the new layout).
- Respect reduced-motion (prompt 04 `base.css`); no jarring animations.
- Verify contrast in the dark theme for text/muted/primary using the token palette.

## i18n guardrail
Every string continues to come from `routefields/formfields/buttonfields/apiresponses/
extrafields` (or `$localize`). After restyling, run `npm run extract-i18n` and confirm no
new untranslated strings slipped in.

## Definition of Done
- All five screens + shell use the theme tokens (no leftover `has-background-dark`,
  `is-link`, etc. in content markup).
- Consistent, modern, responsive look in all 7 locales; QR/OTP modals still work.
- `source .nenv/bin/activate && npm run build` green; `npm run extract-i18n` clean.
