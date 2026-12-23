# Prompt 07 — Port the Theme to the `frontend` Angular App

## Objective
Reuse the `portal` theme (from prompt 04) in the separate **`frontend`** Angular app so
both apps share one visual identity, and make the process repeatable. This is mostly
copy + config + light adaptation — NOT a redesign of `frontend`.

> `frontend` is a different repository/folder in the Azura-ELN workspace. Locate it
> (e.g. `../frontend`) before starting. If it is not present, still write the exact steps
> into a `prompts/07-port-to-frontend.md` checklist for whoever has it.

## Reusability contract (from prompt 04, restated)
The theme in `src/themes/` must be:
- Self-contained (no `src/app/**` references).
- Token-first (`--az-*` custom properties in `_tokens.css`).
- Framework-friendly (maps onto Bulma if present, degrades gracefully if not).
- Activated in a consumer by a 3-step process, documented in `themes/README.md`.

## Steps
1. **Copy the theme** from `portal/src/themes/` into `frontend/src/themes/` (whole folder,
   including `README.md`).

2. **Match the build tooling.** Check `frontend/angular.json`:
   - If it also uses Bulma: append `src/themes/azura-theme.css`, `base.css`, `utilities.css`
     to its global `styles` in the same order used in portal.
   - If it does NOT use Bulma: skip `azura-theme.css` (the Bulma bridge); still load
     `base.css` + `utilities.css` and rely directly on the `--az-*` tokens for bespoke styles.
   - If the `frontend` Angular major version differs, note any CSS pipeline differences
     (Sass vs plain CSS) and adapt file extensions accordingly.

3. **Apply an optional brand layer.** In `frontend`, add a `themes/overrides.css` (or its
   own layer) that redefines only the `--az-*` values it wants to differ on — proving the
   theme is token-driven. Load it after the copied theme.

4. **Sanity-check shared components.** If `frontend` reuses components styled by the theme
   (buttons, cards, forms, language bar, modals), confirm the `.az-*` utilities render.
   Do not change `frontend` business logic.

5. **Make it repeatable** — turn this into a small copy script that any other Angular app
   can run. Create `scripts/copy-theme.sh` in `portal`:
   ```bash
   #!/usr/bin/env bash
   # Usage: ./scripts/copy-theme.sh /path/to/target-app
   set -euo pipefail
   TARGET="${1:?target angular app path required}"
   mkdir -p "$TARGET/src/themes"
   cp -r src/themes/. "$TARGET/src/themes/"
   echo "Copied theme to $TARGET/src/themes/"
   echo "Next: add src/themes/*.css to $TARGET/angular.json styles array (see themes/README.md)."
   ```

## Optional (nice-to-have, only if the user has time)
- Promote `src/themes/` into a real internal npm package (e.g. `@azura/theme`) with a
  `package.json` + `exports`, so apps install it instead of copying. Document both the
  copy-path (works today) and the package-path (future) in `themes/README.md`.

## Definition of Done
- Theme files present in `frontend/src/themes/` and wired into its `angular.json` styles.
- Shared visual identity visible in `frontend` without touching its logic.
- `scripts/copy-theme.sh` works (dry test by copying into a scratch folder).
- `themes/README.md` documents: token map, per-app wiring, override layer, and the
  copy-script + future-package options.
