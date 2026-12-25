# Azura theme (`src/themes/`)

A **token-driven, copy-pasteable design theme**. All brand decisions live in
`_tokens.css` as `--az-*` custom properties; the other files consume them.
The theme is fully standalone — it references nothing under `src/app/**` and
can be copied verbatim into any Angular app (e.g. `frontend` — wired in prompt 07;
see "Wired consumers" below).

## Framework decision (recorded per prompt 04)

**Option A — keep Bulma, driven from CSS custom properties** was chosen over
dropping Bulma for a bespoke layer, because:

- `portal` already ships **Bulma 1.0**, which is variable-first: every color
  is derived from `--bulma-<name>-h/-s/-l` triplets, so remapping the
  triplets re-skins whole component families (`is-link`, `is-primary`,
  `is-success`, buttons, navbar, cards, …) from a single file.
- Lower risk / less churn: no component rewrites, templates keep working
  while the restyle (prompt 05) migrates them onto the token utilities.
- Portability is still framework-agnostic for consumers: the semantic
  `--az-*` tokens are the contract; Bulma is an implementation detail that
  maps onto them. A consumer without Bulma can still use `_tokens.css`,
  `base.css` and `utilities.css` as-is (only `azura-theme.css` is Bulma-specific).

## Files

| File | Role |
|------|------|
| `_tokens.css` | **Single source of truth.** Brand, semantic and scale tokens (`--az-*`). |
| `azura-theme.css` | Maps Bulma 1.0 variables onto the tokens. Loads right after `bulma.css`. Forces the dark scheme deterministically (independent of OS `prefers-color-scheme`). |
| `base.css` | App-agnostic element styles: `html`/`body`, focus ring, selection, links, scrollbars, reduced-motion, `color-scheme: dark`. |
| `utilities.css` | Portable helpers: `.az-surface`, `.az-card`, `.az-muted`, `.az-brand`, `.az-hero`, `.az-field-label`, plus the prompt-05 component vocabulary: `.az-card-title`, `.az-btn-primary` (+`-sm`), `.az-notice` (+`-sm`, `-danger`, `-success`), the `.az-switch` family, `.az-input-toggle` / `.az-input--toggle`, `.az-dialog`, `.az-divider`, `.az-links`, `.az-checklist`, `.az-field-hint`, and `.az-table` (token-driven data-table skin; upstreamed from `frontend` prompt 05). |

## How to copy into another app (the 3-step contract)

1. **Copy** the `src/themes/` folder into the consuming app.
2. **Add the files to the app's `styles` array** (in this order; Bulma is
   optional — see above — but required if the app uses Bulma components):
   ```json
   "styles": [
     "node_modules/bulma/css/bulma.css",
     "src/themes/_tokens.css",
     "src/themes/azura-theme.css",
     "src/themes/base.css",
     "src/themes/utilities.css",
     "src/…/styles.css"
   ]
   ```
3. **Optionally override tokens** in your own global stylesheet to re-skin:
   ```css
   :root {
     --az-primary: #7c3aed;
     --az-radius: 0.5rem;
   }
   ```

## Wired consumers

| App | Angular | Bulma | Notes |
| --- | --- | --- | --- |
| `portal` | 22.3 | 1.0 via the `styles` array | Prompts 04/05; `bulma-switch` removed (login toggle uses `.az-switch`). |
| `frontend` | 22.3 | 1.0 via the `styles` array | Bulma lifted out of `styles.css` `@import`s into the array; prompt 05 theme adoption (token utilities, `.az-table`, `bulma-switch` removed); consumer-side `src/themes/overrides.css` layer (currently zero divergence). |

The theme is plain CSS (no Sass): it works unchanged on Angular 18 **and** 22 —
both use the `application` builder's CSS pipeline, so no file-extension
adaptation is needed when porting. Only the `styles`-array wiring differs per app.

## Per-app wiring (order matters)

```json
"styles": [
  "node_modules/bulma/css/bulma.css",
  "src/themes/_tokens.css",
  "src/themes/azura-theme.css",
  "src/themes/base.css",
  "src/themes/utilities.css",
  "src/themes/overrides.css",
  "src/.../styles.css"
]
```

- Both apps dropped `bulma-switch` in prompt 05 (portal's login toggle and
  frontend's settings switches use the theme's `.az-switch` family); re-add
  the package + `styles` entry only if an app ever needs it again.
- `azura-theme.css` **must** follow `bulma.css` (it overrides Bulma's `:root`).
- Apps that load Bulma via `@import` inside `styles.css` must lift it into the
  array: an `@import` in a later stylesheet loads Bulma *after* the theme bridge
  and undoes the token mapping.

## Override layer (`overrides.css`)

A consumer-side file — not part of the portable theme, never overwritten by the
copy script. Load it after the theme; redefine only the `--az-*` values the app
wants to differ (change a brand hex **and** its HSL triplet together — see the
token map below). `frontend/src/themes/overrides.css` is the reference example:
it documents the pattern and currently keeps the shared identity 1:1.

## Repeatable copy

`scripts/copy-theme.sh` (run from the `portal` root):

```bash
./scripts/copy-theme.sh /path/to/target-app
```

It copies `src/themes/` (including this README) into `<target>/src/themes/` and
prints the remaining wiring steps.

`.az-table` is the one utility that originated downstream: it was implemented
for `frontend`'s table-heavy screens in prompt 05, then upstreamed into this
file (direction: frontend → portal theme → copied back). Both apps consume it
from `utilities.css`; `frontend/src/styles.css` deliberately does not duplicate
it.

## Future: internal npm package (`@azura/theme`)

Not implemented — the copy path above works today. Once the theme stabilises,
`src/themes/` can be promoted to an internal package with a `package.json` +
`exports` map (`./tokens`, `./bulma`, `./base`, `./utilities`) so apps depend on
it instead of copying; the 3-step contract above maps 1:1 onto that layout.

## Token map (quick reference)

| Token | Meaning |
|-------|---------|
| `--az-bg` / `--az-surface` / `--az-surface-alt` | app background, card surface, lifted surface |
| `--az-text` / `--az-text-strong` / `--az-text-muted` | text ramp |
| `--az-border` | hairline border (translucent white) |
| `--az-primary` (+`-hover`) / `--az-on-primary` | brand action color and its text |
| `--az-success` / `--az-danger` / `--az-info` / `--az-warning` | semantic accents |
| `--az-focus` | focus-ring color (defaults to primary) |
| `--az-radius-sm` / `--az-radius` / `--az-radius-lg` | corner radii |
| `--az-shadow` | elevated shadow |
| `--az-space` | spacing unit (use `calc(var(--az-space) * n)`) |
| `--az-font-sans` / `--az-font-mono` | type families |
| `--az-font-scale` | global type scale multiplier (bump to `1.1` for comfortable reading) |

Each accent also exposes an HSL triplet (`--az-primary-h/-s/-l`, …) that
`azura-theme.css` feeds to Bulma. **If you change a brand hex, change its
triplet too** — they are the same color in two forms (see comments in
`_tokens.css`). The neutral ramp keeps its own hue triplet
(`--az-neutral-h/-s` + `--az-*-l` steps) so Bulma-derived hover/active
states stay on-brand.

## Notes & limitations

- The theme is **dark-first and deterministic**: `azura-theme.css` overrides
  Bulma's `:root` after Bulma loads, so the OS light/dark preference does
  not change the look. A light variant = override the `--az-*` tokens.
- `index.html` carries `class="has-background-dark"`; `--bulma-dark` is
  mapped to `--az-bg`, so the shell background matches exactly.
- `bulma-switch` was removed in prompt 05 (both apps): portal's login auto-login
  toggle and frontend's settings switches use the theme's own `.az-switch`
  component (utilities.css); the package dependency and the `styles` entry were
  removed with it.
- `base.css` deliberately contains **no component selectors**; component
  look-and-feel lives in `azura-theme.css` (Bulma mapping) or prompt 05.