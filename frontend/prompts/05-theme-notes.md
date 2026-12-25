# Prompt 05 — Azura Theme Adoption Notes

Branch: `upgrade/frontend-angular` (65 modified files at write time).
Inner-loop gate: `npx ng build --prerender=false` — exit 0 (~15 s).
Final gates: `npm run build` — **exit 0**, 373.6 s, 329 prerendered routes, 0 errors;
`npx ng build --configuration production-static` — **exit 0**, 272.7 s.
Node: bootstrapped **22.22.3** to `~/.local/node22` (Angular CLI 22 requires ≥ 22.22.3;
22.12.0 was rejected). Every build command needs `export PATH=$HOME/.local/node22/bin:$PATH`.

Goal: move the app off ad-hoc Bulma colour modifiers onto the `--az-*` token utilities so
re-skinning only ever means overriding tokens, never templates.

## 1. Wiring + tokenisation (Phase 1)

- `src/index.html` theme-color → `#0b1220`; `public/manifest.webmanifest` theme `#2f6fed`,
  background `#0b1220`.
- `src/styles.css`: dead `.tooltip-example` removed; `.ng-tooltip` + its 4 arrow rules
  tokenised; new helpers `.table-scroll-grid`, `.msg-counter`, `.accent-band`; print block
  added (see §7).
- ~13 component CSS files: raw hex → tokens (`#555555` → `--az-border`, `#485fc7`/`#4258ff`
  → `--az-primary` / `color-mix`, gantt `#AAA`/`#FFF` gradients → `--az-text-muted` /
  `--az-surface-alt`, `rgba(255,255,255,.5)` → `color-mix(--az-on-primary)`, box-shadows →
  `--az-shadow`). Dead rules removed in list-resources (`tr.is-hoverable:hover` never
  matched; `revo-grid` gone since prompt 03) and profile-administration (dead hover override).
- `page-header.component.html` → `.az-hero` + `.az-notice az-notice-sm az-notice-success`;
  `notification-feed.component.{html,ts}` → `.az-notice` family (info renders neutral;
  `notify.info` is never called); session-expiry overlay `hero is-dark` → `.az-dialog`;
  error page hero → `.az-hero`.

## 2. Markup sweep (Phase 2, scripted: `/tmp/theme-sweep.py`)

Before (git HEAD) → after (worktree), occurrences under `frontend/src`:

| pattern | before | after | note |
|---|---|---|---|
| `switch is-` | 35 | 0 | **35/35** switches → `.az-switch`/`.az-switch-input`/`.az-switch-track`; empty `<label class="label" for>` residue = 0 |
| `is-link` | 474 | 87 | intended retentions only: 76 `button is-link is-loading`, 5 `is-small is-link`, 6 `[ngClass]` toggles |
| `notification is-` | 19 | 0 | → `.az-notice` family |
| `hero is-` | 2 | 0 | → `.az-hero` |
| `has-background-grey-lighter` | 10 | 0 | removed |
| `has-text-white` / `has-text-light` / `has-text-dark` | 16 / 29 / 2 | 0 / 0 / 0 | removed |
| `has-background-dark` | 67 | 1 | the `<html class="has-background-dark">` shell class is deliberate (overscroll canvas; also the print-override target, §7) |
| `style="` | 9 | 0 | inline styles removed |
| `bulma-switch` refs in `src` | 9 | 0 | were docs-only (styles.css comment, themes README) |

Utility usage after the sweep (lines unless noted): `az-btn-primary` 235, `az-switch` 105,
`az-table` 28, `az-notice` 64 occurrences, `az-dialog` 16, `table-scroll-grid` 6,
`accent-band` 3, `az-brand` 2, `msg-counter` 2.

## 3. bulma-switch removal (Phase 3)

Dropped from the `angular.json` styles array, `package.json`, and `package-lock.json`
(0 lockfile refs; gone from `node_modules`). The login toggle and all 35 switches use
`.az-switch` from `src/themes/utilities.css`.

## 4. `.az-table` upstreamed to the portal (Phase 4)

`.az-table` was developed in `frontend/src/themes/utilities.css`, then upstreamed to
`portal/src/themes/utilities.css`: surface body, sticky **opaque** header, zebra via
`color-mix(--az-border 50%)`, hover via `color-mix(--az-primary 16%)`, per-corner radii so
the sticky header is not clipped; hover routed through
`--bulma-table-row-hover-background-color` to avoid a specificity fight with Bulma's 0,4,2
rule. `portal/src/themes/README.md` updated (utilities inventory; frontend row → Angular
22.3; bulma-switch dropped in both apps; note that `.az-table` flowed frontend → portal →
copied back). `portal/scripts/copy-theme.sh` re-run → `frontend/src/themes/` synced; the
only frontend-only file is `overrides.css` (expected, zero divergence).

## 5. Cascade-order evidence (offset probe)

`python3 /tmp/offset-probe.py dist/frontend/browser/en/styles-CV5WMRSJ.css` (702,617 bytes):

| layer | byte offset | marker |
|---|---|---|
| bulma.css | 23 | `--bulma-scheme-brightness: light` (first hit) |
| `_tokens.css` | 689,809 | `--az-bg:` |
| `azura-theme.css` (theme bridge) | 691,041 | `--bulma-scheme-h: var(--az`; forces `--bulma-scheme-brightness: dark` at 691,009 |
| `base.css` | 694,894 | `::selection` |
| `utilities.css` (original) | 698,075 | `.az-switch-track` |
| `utilities.css` (`.az-table`, new in 05) | 700,178 | `.az-table` |
| `overrides.css` | absent | stripped by the bundler — zero divergence, expected |
| app `styles.css` | 701,364 | `.msg-counter` (last) |

`--az-` references in the bundle: **233**; leftover `@import`: **0**.
Ordering is exactly bulma → tokens → theme bridge → base → utilities → app styles, so
tokens win over Bulma defaults and utilities win over everything upstream.

## 6. Computed-style + contrast probes

Chrome Headless Shell **159.0.8154.112** (`~/.local/chrome-headless-shell/`; note: zip
extraction drops the exec bit — `chmod +x` needed; correct download URL is
`.../{version}/linux64/chrome-headless-shell-linux64.zip`). `puppeteer-core` installed
`--no-save --no-package-lock` and pruned afterwards — package.json/lock/node_modules all
verified at 0 references. Probes served `dist/frontend/browser` via `python3 -m http.server`.

Computed values on the real built bundle (`/tmp/style-probe.mjs`):

- body `rgb(11, 18, 32)` = `--az-bg`; `color-scheme: dark`.
- `.az-table`: body `rgb(19, 28, 46)` = `--az-surface`; radius 12 px; header
  `rgb(27, 39, 64)` = `--az-surface-alt`, text `--az-text-strong`, `position: sticky`;
  zebra row `color(srgb 1 1 1 / 0.051)` = border-token 50 % mix; odd rows transparent;
  `.is-small` text `--az-text-muted`.
- `.az-btn-primary` `rgb(47, 111, 237)` = `--az-primary`, white text, 12 px radius.
- `.az-notice-danger`: bg `rgb(44, 33, 50)` (danger 12 % over surface), text
  `rgb(236, 123, 127)` (danger 72 % over white), border-left `--az-danger`.
- `.az-hero`: 20 px radius, border `rgba(255, 255, 255, 0.1)`; `.az-dialog`:
  `--az-surface` / `--az-text`; `.az-switch-track`: `--az-surface-alt`, 9999 px radius.
- All 13 `:root` tokens resolve (`--az-bg #0b1220` … `--az-radius-sm .375rem`).
- Matches the portal prompt-07 probe values (body `rgb(11,18,32)`, card
  `rgb(19,28,46)`, border `rgba(255,255,255,0.1)`, radius 20 px, button `rgb(47,111,237)`).

Contrast probe (`/tmp/contrast-probe.py`): **15/15 PASS** — white-on-primary 4.55 (AA),
notice-danger 5.62 (AA), muted-on-zebra 6.75 (AA), body text 15.76 (AAA).

Stale-hex check on the rebuilt list-runsheets chunk (`dist/.../browser/en/chunk-BZXJoleY.js`):
`dropdown-content-background-color: var(--%NS%az-surface-alt)` present; `2e333d`/`4258ff`/
`#555` count = **0**. (The two `2e333d` hits in the styles bundle are Bulma's own
`has-text-grey-darker` palette — out of scope; the gate is `src/app`.)

## 7. Print output

`src/styles.css` carries an `@media print` block forcing a light sheet:
`:root { color-scheme: light }`, `html, body { background: #fff; color: #000 }`,
`.fa-icon { color: #000 }`, `.noprint { display: none }`. Bulma's `.has-background-dark`
utility is `!important`, so the html shell class is beaten with
`html.has-background-dark { background-color: #fff !important }` (higher specificity among
`!important` author rules) — otherwise the dark canvas could show below body's box on the
last printed page. Verified in-browser with print media emulated (`/tmp/print-probe.mjs`):
`htmlBg rgb(255,255,255)`, `bodyBg rgb(255,255,255)`, `bodyColor rgb(0,0,0)`,
`colorScheme light`.

## 8. Styles bundle size, before/after

Measured with a stash experiment (`/tmp/before-experiment.sh`): all tracked changes stashed,
`bulma-switch@2.0.4` temporarily reinstalled `--no-save --no-package-lock` (the pre-05
`angular.json` still references it), inner build, stash popped, `npm prune`.

| | raw bytes | file |
|---|---|---|
| before (pre-05 tree) | **720,008** | `styles-KX2443OI.css` |
| after (prompt 05) | **702,617** | `styles-CV5WMRSJ.css` |
| delta | **−17,391 (−2.4 %)** | |

The bundle shrank even though `.az-table`, the print block and the new helpers were added:
removing the bulma-switch stylesheet and the dead rules more than paid for them. Consistent
with the prompt-07 record (720.39 kB raw / 39.73 kB transfer on the same tree).

## 9. Known pre-existing issue (out of scope for 05)

Unguarded `document` access in a `useFactory` breaks prerender on a bare machine, and
`bootstrapApplication` needs backend/env config to render beyond the shell. Neither is a
theme concern; both predate prompt 05 and are untouched.