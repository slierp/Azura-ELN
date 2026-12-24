# Prompt 05 — Adopt the Azura Theme (tokens in, ad-hoc colours out)

## Objective
Make `frontend` *live on* the theme that was copied into `src/themes/` (see
`src/themes/README.md`, "Wired consumers": frontend is listed with Bulma 1.0 +
bulma-switch and a zero-divergence `overrides.css`). After this prompt every colour, radius,
shadow and spacing decision comes from a `--az-*` token or an `.az-*` utility — and the app
can be re-skinned by overriding tokens alone.

Prompts 06 (shell) and 07 (screens) consume what this prompt establishes; **do not redesign
layouts here**, only remove theme-fighting markup and give the theme room to work.

## The theme you are adopting (read `src/themes/_tokens.css` first)
- Neutrals: `--az-bg #0b1220`, `--az-surface #131c2e`, `--az-surface-alt #1b2740`,
  `--az-text #e6ecf5`, `--az-text-strong`, `--az-text-muted #9fb0c8`, `--az-border`.
- Accents: `--az-primary #2f6fed` (+ `-hover`, `--az-on-primary`), `--az-success #1f9d55`,
  `--az-danger #e5484d`, `--az-info #0ea5e9`, `--az-warning #d97706`, `--az-focus`.
- Scale: `--az-radius-sm|radius|radius-lg`, `--az-shadow`, `--az-space`
  (`calc(var(--az-space) * n)`), `--az-font-sans`, `--az-font-mono`, `--az-font-scale`.
- Utilities available today (`src/themes/utilities.css`): `.az-surface`, `.az-card`,
  `.az-card-title`, `.az-muted`, `.az-brand`, `.az-hero`, `.az-field-label`,
  `.az-btn-primary` (+ `-sm`), `.az-notice` (+ `-sm`, `-danger`, `-success`), the `.az-switch`
  family, `.az-input-toggle` / `.az-input--toggle`, `.az-dialog`, `.az-divider`, `.az-links`,
  `.az-checklist`, `.az-field-hint`.
- The theme is **dark-first and deterministic**; `index.html` carries
  `class="has-background-dark"` and `--bulma-dark` maps to `--az-bg`.

## Steps

### 1. Verify the wiring (do not assume it)
- `angular.json` → `build.options.styles` must stay in this order: `bulma.css`,
  `bulma-switch.min.css`, `_tokens.css`, `azura-theme.css`, `base.css`, `utilities.css`,
  `overrides.css`, `src/styles.css`. (`azura-theme.css` **must** follow `bulma.css`; Bulma
  must never come back as an `@import` in a later stylesheet.)
- `src/styles.css` opens with a comment forbidding that `@import` — keep it.
- Confirm the tokens reach the browser: build, then check the styles bundle contains
  `--az-primary` and that the `azura-theme.css` bytes sit after Bulma's (portal verified this
  with `grep -ob` offsets — do the same and record the offsets in the notes).
- `src/index.html` advertises `<meta name="theme-color" content="#1976d2">`, which is neither
  `--az-bg` nor `--az-primary`: set it to `#0b1220` and make
  `public/manifest.webmanifest`'s `background_color`/`theme_color` consistent with the tokens.

### 2. Remove hard-coded theme modifiers from feature markup
Counts to drive this (re-run them at the end to prove the drop): `is-link` **471**,
`has-background-dark` **64**, `has-text-white` **16**, `notification is-danger` **22**,
inline `style="…"` **8** (incl. `style="background:Tomato"` on the message counters,
`app.component.html:145,333`).
- Buttons: pick **one** rule and apply it everywhere — keep Bulma `is-link` where Bulma's
  machinery is needed (`is-loading`, `is-small`) and use `.az-btn-primary` for the app's own
  primary actions. Mixing both randomly is worse than either.
- Delete `has-background-dark` / `has-text-light` / `has-text-white` on page containers: the
  theme owns body/surface colours. Whatever looks wrong right after the deletion is a page
  fighting the theme — fix the container (`.az-surface` / `.az-card`), not the text colour.
- Inline `style="…"` → a class (keep an inline style only when the value is genuinely
  dynamic).
- Notifications → `.az-notice .az-notice-danger` / `.az-notice-success`; the directive in
  `src/app/ui/notification.directive.ts` must emit those classes too (prompt 03 B5).

### 3. Switches: bulma-switch → the theme's `.az-switch`
**35** inputs use `class="switch is-rounded is-link"` (prompt 03 B15 fixed their bindings).
- Migrate them to `.az-switch` / `.az-switch-input` / `.az-switch-track` / `.az-switch-text`,
  exactly as portal did in its prompt 05.
- Then drop `bulma-switch` from `package.json` **and** from the `styles` array, and confirm
  `grep -rn 'switch is-' src/app --include=*.html` → 0. Record the styles-bundle size change
  (it trims part of the 720 kB).

### 4. Tables — the app's core UI has no theme support yet
22 templates render `<table>` (28 `table is-*` uses); the only table styling today is the
inert `.table` block in `src/styles.css` (prompt 03 B10). The theme ships **no** table
utility, so add one:
- Implement `.az-table` (header on `--az-surface-alt`, zebra rows from translucent
  `--az-border`, `--az-radius` corners, sticky header, muted secondary text, hover row) in
  **`src/styles.css`**, driven purely by tokens (`color-mix()` is acceptable; verify with a
  computed-style probe on the built bundle, as portal did).
- If the rules are generic enough for other apps, ALSO upstream them into `utilities.css`
  and re-run `../portal/scripts/copy-theme.sh ..` so both apps stay in sync, noting the
  direction of the change in `src/themes/README.md`.
- Do not restyle the `@revolist` grid internals here (prompt 07 owns `parent-step`); only
  make its container token-driven.

### 5. Tooltips, dialogs, page header
- Tooltips: `.ng-tooltip*` in `src/styles.css` hardcodes `#282a36` / black arrows —
  re-tokenise it (`--az-surface-alt`, `--az-text`, `--az-radius-sm`, `--az-shadow`) or move to
  CDK tooltips (prompt 03 B4). Either way it must match the theme.
- Dialogs: the 16 hand-rolled modals (prompt 03 B16) adopt `.az-dialog` with
  `--az-radius-lg` + `--az-shadow`.
- `shared/page-header/page-header.component.html` is the header for **20** screens and
  hardcodes `hero is-link is-small` plus `has-background-success` for the demo band. Convert
  it (`.az-hero` or a token-driven band; demo banner → `.az-notice .az-notice-success`).
  One component, 20 pages restyled — do it first.
- Print styles live at the bottom of `src/styles.css` (`@media print` with `.noprint` and
  black `.fa-icon`). Keep printing functional: add `color-scheme: light` + explicit dark text
  on white inside the print block, since the whole app is now dark-by-default.

### 6. The override layer stays honest
`src/themes/overrides.css` currently has **zero divergence** (shared identity 1:1).
- If `frontend` genuinely needs to differ, change the brand hex **and** its HSL triplet
  together (the file documents the pattern) and record why in the notes.
- Never edit `_tokens.css` / `azura-theme.css` / `base.css` / `utilities.css` in this repo —
  they are copies owned by `portal`; change them there and re-run the copy script.

### 7. Contrast & token discipline check
- With the dark palette, check the pairs that commonly fail: `--az-text-muted` on
  `--az-surface`/`--az-surface-alt`, `--az-on-primary` on `--az-primary`, `--az-danger` text
  on surfaces, disabled buttons, table zebra rows. Target ≥ 4.5:1 body, ≥ 3:1 large text and
  UI borders; adjust by using `--az-text` instead of muted rather than by inventing colours.
- End state greps (record the numbers):
  ```bash
  grep -ro 'has-background-dark' src/app --include=*.html | wc -l   # → 0
  grep -ro 'has-text-white'      src/app --include=*.html | wc -l   # → 0
  grep -rn 'style="'             src/app --include=*.html           # → only dynamic values
  grep -rn '#[0-9a-fA-F]\{3,8\}' src/app --include=*.css            # → 0 (tokens only)
  ```

## What NOT to do here
- No layout/UX redesign (prompts 06–07), no bundle-size tuning (08) beyond the incidental
  bulma-switch removal.
- No fork of the shared theme files; no new colour literal anywhere in `src/app`.

## Definition of Done
- Wiring verified by offsets in the built bundle; `theme-color`/manifest match the tokens.
- The greps in step 7 are at their targets; 35 switches use `.az-switch`; `bulma-switch` is
  gone from `package.json` and the `styles` array.
- `.az-table` implemented from tokens and used by the table-heavy screens, with a
  computed-style probe recorded in the notes.
- `npm run build` and `npx ng build --configuration production-static` exit 0; printing a
  page still produces readable output.
- `prompts/05-theme-notes.md`: the grep numbers before/after, styles bundle before/after,
  the offsets evidence, contrast findings, and any theme change upstreamed to portal.

