# Prompt 07 — Port the Theme to `frontend`: Notes

Date: 2026-12-23. Scope: copy + config + light adaptation; **no frontend business
logic touched**.

## What was done

1. **`scripts/copy-theme.sh`** (portal) created per the prompt spec, `chmod +x`.
   Dry-tested into `/tmp/theme-dry` (`diff -r` identical), then run for real
   against `../frontend` (`diff -r` identical). `frontend/src/themes/` now holds
   README.md, `_tokens.css`, `azura-theme.css`, `base.css`, `utilities.css`.
2. **Portal `src/themes/README.md` extended** (then copied via the script):
   "Wired consumers" table (portal 22.3 / frontend 18.2), plain-CSS-on-both-major
   note, per-app wiring order, override-layer section, copy-script usage, and the
   future `@azura/theme` npm-package path (documented, not implemented).
3. **`frontend` wiring**:
   - `angular.json` build `styles`: `bulma.css` → `bulma-switch.min.css` →
     `_tokens.css` → `azura-theme.css` → `base.css` → `utilities.css` →
     `overrides.css` → `src/styles.css`. Test config left theme-free
     (`src/styles.css` only — same pattern as portal).
   - `src/styles.css`: the two `node_modules` `@import`s removed (replaced by a
     warning comment). Bulma **must** precede `azura-theme.css`; an `@import` in
     the later `styles.css` would load Bulma after the bridge and undo the token
     mapping. All app-specific rules (`.table`, `.window-max-width`,
     `.ng-tooltip*`, print) untouched.
   - `src/themes/overrides.css` — consumer-side layer (not part of the portable
     theme; the copy script never overwrites it). Currently **zero divergence**
     (shared identity 1:1) with the re-skin pattern documented inline (change a
     brand hex AND its HSL triplet together).
4. **`frontend/.gitignore` created** (`node_modules/`) — it did not exist; the
   root `.gitignore` does not cover node_modules. Mirrors portal's convention.
5. **Dependencies**: frontend had no `node_modules`/lockfile → installed with
   `npm install --no-package-lock` (no lockfile created; lock policy left to the
   repo owner). npm 12's install-scripts gate blocked esbuild/lmdb postinstall
   scripts (portal approves them via its package.json `allowScripts` block); the
   build worked anyway via esbuild's platform optional packages, so no
   package.json change was needed.

## Verification

- **Build**: full `npm run build` fails during **prerender** — pre-existing
  frontend bug: `ReferenceError: document is not defined` in a DI `useFactory`
  during server rendering (unguarded browser API; same class as portal's prompt
  02 B8). Not fixed — out of scope (no frontend logic changes).
  `npx ng build --prerender=false` → **exit 0, 0 errors**; styles bundle
  `styles-LWWZEQ4Y.css` 720.39 kB raw / 39.73 kB transfer — inside the 4MB
  budget.
- **Bundle order verified by byte offset**: bulma(23) → switch(690190) →
  tokens(708724) → theme bridge(709923 — forces `--bulma-scheme-brightness:
  dark` *after* Bulma's own light defaults and Bulma's dark media-query blocks)
  → base(713300) → utilities(714487) → app styles(719273). 204 `--az-` refs,
  zero leftover `@import`s. (`overrides.css` leaves no trace after minification
  — comments + empty `:root` are stripped; expected for a zero-divergence layer.)
- **Computed-style probe** (Chrome Headless 159 against the *actual built
  bundle*): body bg `rgb(11,18,32)` = `--az-bg`; `.az-card` bg `rgb(19,28,46)`
  = `--az-surface`, border `rgba(255,255,255,0.1)` = `--az-border`, radius
  `20px` = `--az-radius-lg`; `.az-btn-primary` bg `rgb(47,111,237)` =
  `--az-primary`; `color-scheme: dark`. → tokens resolve; shared identity
  confirmed.
- **App bootstrap** on a static preview: scripts load with no module errors;
  `bootstrapApplication` rejects with an opaque object error (`main.ts` catch
  logs `ERROR [object Object]`) — frontend needs its backend/environment config
  to render beyond the shell. Not caused by the theme/CSS.

## Known issues flagged (NOT fixed — frontend is outside prompt 07 scope)

1. **Prerender/SSR**: unguarded `document` in a `useFactory` → `npm run build`
   (with prerender) fails on a bare machine. Fix = `isPlatformBrowser` guards
   (the frontend analogue of portal's prompt 02 B8).
2. **`frontend/ngsw-config.json`** carries the same `/*.js.gz` pattern bug fixed
   in portal (prompt 06): the SW precaches **no JS** → offline broken. One-line
   fix (`/*.js`) pending a frontend maintenance pass.
3. `app.config.ts` still carries the legacy `Location.stripTrailingSlash`
   monkey-patch and `/.` route suffixes (portal removed both in prompt 03).
4. `styles.css` `.table` block: `--bulma-table-background-color: color #2e333d;`
   — invalid value (stray `color` keyword), declaration inert. Harmless under
   the dark theme; cleanup candidate.
5. Frontend budgets are still `4MB/4MB` (warning == error) — the anti-pattern
   fixed in portal; set realistic budgets in a frontend maintenance pass.
6. If a clean-machine rebuild ever fails on esbuild's missing binary, add an
   `allowScripts` block to frontend's package.json like portal's.

## Next

Commit the working tree (portal prompts 04–07 changes + this frontend port).

## Addendum (post-prompt-07, user-requested)

Replaced the copyright footer text on **all pages** of both apps with a link to
the GitHub repository (`https://github.com/slierp/Azura-ELN`,
`target="_blank" rel="noopener noreferrer"`, text "Azura ELN on GitHub"):
`portal/src/app/app.component.html` shell footer and
`frontend/src/app/app.component.html` `#watermark` div. No CSS needed —
theme `base.css` already styles all anchors (`a { color: var(--az-primary) }`
+ hover) and both apps load it. The "no frontend logic changes" scope above is
unaffected (template text only). Verified: portal build + 21/21 tests, link
present in prerendered HTML, zero residual "Copyright" in either dist;
frontend build exit 0. LICENSE and prompt docs intentionally keep their
copyright mentions.
