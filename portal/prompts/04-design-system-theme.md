# Prompt 04 — Design System & Portable Theme

## Objective
Create a **token-driven, copy-pasteable design theme** so that:
1. `portal` looks modern and cohesive, and
2. the SAME theme can be copied verbatim into the separate **`frontend`** Angular app
   (see prompt 07) and activated with a single import.

Keep visual polish minimal in THIS prompt — the goal here is the theme *package*. Actual
screen-by-screen restyling happens in prompt 05.

## Decision: framework
Two viable options. Pick one and record the rationale in `themes/README.md`:
- **Option A (default): keep Bulma, but drive it from CSS custom properties.** Lower risk,
  reuses everything already there.
- **Option B: drop Bulma for a tiny bespoke layer.** More "modern", more churn.

Recommended: **Option A** — Bulma 1.0 already supports CSS variables
(`--bulma-*`). We layer our own semantic tokens on top so the theme is portable and
framework-agnostic to consumers.

## Create the theme package under `src/themes/`
```
src/themes/
├── README.md              # how to copy into another app; token map; how to switch
├── _tokens.css            # design tokens (CSS custom properties) — brand, semantic, scale
├── azura-theme.css        # imports Bulma var-override mapping onto _tokens.css
├── base.css               # global element/base styles that are app-agnostic (body, focus, scrollbar, links)
└── utilities.css          # a FEW app-agnostic helper classes (card, surface, muted, brand-text)
```
Rules:
- **All brand decisions live in `_tokens.css`** as `--az-*` custom properties, e.g.:
  ```css
  :root {
    --az-bg: #0b1220;            /* app background */
    --az-surface: #131c2e;       /* card / box surface */
    --az-surface-alt: #1b2740;
    --az-text: #e6ecf5;
    --az-text-muted: #9fb0c8;
    --az-primary: #2f6fed;       /* replaces scattered `is-link` */
    --az-primary-hover: #2a63d4;
    --az-on-primary: #ffffff;
    --az-success: #1f9d55;
    --az-danger:  #e5484d;
    --az-border:  rgba(255,255,255,.10);
    --az-radius-sm: .375rem; --az-radius: .75rem; --az-radius-lg: 1.25rem;
    --az-shadow: 0 10px 30px rgba(0,0,0,.35);
    --az-space: 1rem; /* scale: 0.5 * n */
    --az-font-sans: ui-sans-serif, system-ui, "Segoe UI", Roboto, Inter, Arial, sans-serif;
    --az-font-scale: 1;          /* bump to 1.1 for comfortable reading */
  }
  ```
- **Map Bulma to tokens** in `azura-theme.css`, e.g.
  `--bulma-body-background-color: var(--az-bg);
   --bulma-body-color: var(--az-text);
   --bulma-primary-hs/-s/-l: ...` so Bulma's `is-link`/`box`/`button` inherit the brand.
- **`base.css`** styles `html, body` background/text/font, a visible modern focus ring,
  selection color, and reduced-motion + dark-mode defaults. No component-specific selectors.
- **`utilities.css`** exposes generic, portable classes (used by prompt 05):
  `.az-surface`, `.az-card`, `.az-muted`, `.az-brand`, `.az-hero`, `.az-field-label`.
- The theme must not import the app's component styles. It is standalone.

## Wire the theme into `portal`
- In `angular.json` `build.options.styles`, order the global styles as:
  ```json
  "styles": [
    "node_modules/bulma/css/bulma.css",
    "src/themes/azura-theme.css",
    "src/themes/base.css",
    "src/themes/utilities.css",
    "src/styles.css"
  ]
  ```
  Remove the now-redundant `bulma-switch` import if its look is replaced by the theme,
  otherwise keep it after Bulma. Keep `src/styles.css` for app-specific globals only.
- Remove scattered hardcoded theme utilities from templates in prompt 05 — for now the
  tokens are wired and the build is green.

## Theming contract (so it's genuinely reusable)
- No theme file references anything under `src/app/**`.
- A consuming app needs only: (a) copy `src/themes/` , (b) add the four files to its
  `styles` array in that order, (c) optionally override `--az-*` in its own layer.
- Document this exact 3-step in `themes/README.md`.

## Definition of Done
- `src/themes/` exists with all files + README.
- `--az-*` tokens are the single source of truth; Bulma maps onto them.
- `source .nenv/bin/activate && npm run build` green. Theme is app-agnostic and copy-ready.
