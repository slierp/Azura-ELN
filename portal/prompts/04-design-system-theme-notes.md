# Prompt 04 — Design System & Portable Theme — Execution Notes

> Produced while executing `04-design-system-theme.md` on 2026-12-23.
> Build: `source .nenv/bin/activate && npm run build` → **exit 0**, SSR + prerender,
> **28 static routes prerendered** (~9.8 s). Tests: `npm run test -- --watch=false
> --browsers=ChromeHeadless` → **21/21 SUCCESS**. Only remaining build warning is the
> pre-existing `ng-qrcode` CommonJS bailout (prompt 06 scope).

## Framework decision (Option A — recorded in `src/themes/README.md`)

Kept **Bulma 1.0, driven from CSS custom properties**. Bulma 1.0 derives every
shade/hover/active state from `--bulma-<name>-h/-s/-l` triplets, so remapping the
triplets re-skins whole component families from one file; lower churn than a bespoke
layer, and the semantic `--az-*` tokens stay the portable contract (a Bulma-less
consumer can still use `_tokens.css` + `base.css` + `utilities.css` verbatim).

## Theme package (DONE) — `src/themes/`

- `_tokens.css` — **single source of truth**: all brand decisions as `--az-*`
  custom properties (prompt's example palette: bg `#0b1220`, surface `#131c2e`,
  surface-alt `#1b2740`, text `#e6ecf5`, muted `#9fb0c8`, primary `#2f6fed`,
  success `#1f9d55`, danger `#e5484d`, radii `.375/.75/1.25rem`, shadow,
  `--az-space`, `--az-font-sans`, `--az-font-scale`). Added `--az-info`,
  `--az-warning`, `--az-text-strong`, `--az-focus`, `--az-font-mono` so Bulma's
  `is-info`/`is-warning`/strong-text paths are covered too.
  Each accent carries a synchronized HSL triplet (`--az-primary-h/-s/-l`, …) plus a
  neutral ramp triplet (`--az-neutral-h/-s`, `--az-*-l` steps) because Bulma
  consumes triplets for hover/active derivations — documented in-file and in the
  README ("change the hex, change the triplet").
- `azura-theme.css` — Bulma → token mapping, loaded right after `bulma.css`:
  - scheme/triplets (`--bulma-scheme-h/-s`, `-main-l`, text scale, border Ls) from
    the neutral tokens; **exact** derived surfaces overridden with tokens
    (`--bulma-scheme-main: var(--az-bg)`, `-bis: var(--az-surface)`, …).
  - dark-mode hover/active deltas forced (`+5%/+10%` signs) so the theme is
    deterministic regardless of OS `prefers-color-scheme` (our `:root` loads after
    Bulma's `:root` and its dark media block — same specificity, later wins).
  - accent triplets mapped (`--bulma-link/primary/info/success/warning/danger-h/-s/-l`),
    so `is-link`, `is-primary`, buttons, arrows, focus rings etc. all inherit brand.
  - body/font/radius/shadow/spacing mapped (`--bulma-body-background-color: var(--az-bg)`,
    `--bulma-family-*: var(--az-font-sans)`, `--bulma-radius*: var(--az-radius*)`,
    `--bulma-shadow: var(--az-shadow)`, `--bulma-size-*` × `--az-font-scale`).
  - `--bulma-dark` mapped to `--az-bg` so `index.html`'s `has-background-dark`
    shell class matches the body exactly.
  - `.box` / `.card` component-level overrides — Bulma re-declares those variables
    inside the component selector, so exact token colors are applied there
    (same specificity, later cascade position).
- `base.css` — element-level only, no component selectors: `html`/`body`
  background/text/font, `color-scheme: dark`, modern `:focus-visible` ring,
  `::selection`, link colors, thin themed scrollbars (WebKit + Firefox),
  `prefers-reduced-motion` reset.
- `utilities.css` — the portable helpers required by prompt 05: `.az-surface`,
  `.az-card`, `.az-muted`, `.az-brand`, `.az-hero`, `.az-field-label`, all built
  purely from tokens.
- `README.md` — Option A rationale, file map, the **3-step copy contract**, token
  table, triplet-sync note, limitations (dark-first, bulma-switch unthemed).

Theming contract verified: `grep` confirms **no theme file references `src/app/**`**;
the package is standalone and copy-ready.

## Wiring into `portal` (DONE)

- `angular.json` `architect.build.options.styles` reordered to:
  `bulma.css → bulma-switch.min.css → themes/_tokens.css → themes/azura-theme.css →
  themes/base.css → themes/utilities.css → src/styles.css`.
  `bulma-switch` kept (after Bulma) — its toggle look is not yet replaced by the
  theme; prompt 05 may revisit.
- `src/styles.css` comment updated: app-specific globals only; theme + Bulma are
  injected via `angular.json` (no `@import` — avoids double-loading, prompt 02/B6).
- `src/index.html` `theme-color` meta updated `#1976d2 → #2f6fed` (matches the new
  `--az-primary`). The `has-background-dark` class on `<html>` is intentionally kept
  (now maps to `--az-bg`); scattered template utilities (`has-text-white`, `is-dark`,
  `is-link`) are prompt 05 scope and were left untouched.

## Verification performed

1. `npm run build` → exit 0, 28 prerendered routes, only the pre-existing
   `ng-qrcode` warning; lazy chunks unchanged in size profile.
2. Built CSS (`dist/portal/browser/<locale>/styles-SELIP5VX.css`) contains the full
   theme: 48 `--az-*` definitions, 105 `var(--az-…)` references,
   `--bulma-body-background-color: var(--az-bg)`, `--bulma-link-h: var(--az-primary-h)`,
   `.az-card`, `prefers-reduced-motion`, bulma-switch still present.
3. Prerendered HTML carries the new `theme-color` meta (`#2f6fed`).
4. `npm run test -- --watch=false --browsers=ChromeHeadless` → **21/21 SUCCESS**
   (Chrome Headless 159), exit 0. Theme CSS is not part of the test builder's
   `styles` (unchanged), so no test impact — run anyway per ground rules.

## Hand-offs

- **Prompt 05**: restyle screens onto `.az-*` utilities and tokens; decide whether
  `bulma-switch` can be dropped once the toggle is themed; remove scattered
  `has-text-white` / `is-link` / `has-background-dark` utilities from templates.
- **Prompt 06**: budgets may need a re-check — the theme adds a small amount of CSS
  on top of Bulma (the `--az-*` indirection slightly grows the styles bundle).

## DoD checklist (prompt 04)

- [x] `src/themes/` exists with `_tokens.css`, `azura-theme.css`, `base.css`,
      `utilities.css` + `README.md` (rationale + 3-step copy contract documented)
- [x] `--az-*` tokens are the single source of truth; Bulma maps onto them
      (scheme, accents via HSL triplets, body, type, radii, shadow, spacing,
      `.box`/`.card` exact overrides)
- [x] Theme is app-agnostic (no `src/app/**` references) and copy-ready
- [x] `angular.json` styles ordered per the prompt; `src/styles.css` kept for
      app-specific globals only
- [x] `source .nenv/bin/activate && npm run build` green (exit 0, 28 routes);
      tests green (21/21)
