# Prompt 07 — Modern UI Screens Notes

Branch: `upgrade/frontend-angular`. All work uncommitted at write time;
committed in eight commits (see §8). Inner-loop gate: `npx ng build
--prerender=false` — **exit 0**. Final gates: `npx tsc -p tsconfig.spec.json
--noEmit` — **exit 0**; Karma **164/164 SUCCESS** (Chrome Headless
159.0.8154.112; one spec fewer than prompt 06's 165 because the deleted
`page-header.component.spec.ts` went with it);
`npx ng build --configuration production-static` — **exit 0**.
Env: `.nenv` (Node 26.13.1), Angular 22.3.4.

Goal: move every remaining screen onto `app-page-shell` + the prompt-05
`--az-*` tokens, behaviour-preserving, with **zero i18n drift** (proof in §6).

## 1. Migration recipe applied per screen

- **Shell wrap**: every routed screen renders inside `<app-page-shell>` with
  its title/icon moved into the shell header; the old `app-page-header` band
  is gone everywhere (see §5).
- **Containers**: list/form bodies that were bare Bulma sections became
  `az-card` containers (data-reporting compose form, messages compose form,
  profile-administration delete confirm, …).
- **Busy buttons**: the legacy `<a class="button is-link is-loading">` pattern
  became `<button class="az-btn-primary" disabled aria-busy="true">` +
  `<fa-icon … animation="spin">`. Converted sites: data-reporting, messages
  (2), profile-settings (4), profile-administration (7), and the runsheets
  list/new forms. Several were anchors with no click semantics at all; the
  conversion to `<button>` is behaviour-preserving because the click handlers
  moved verbatim.
- **Skeleton gates**: tables render `<app-skeleton-table [rows]="4">` while
  `apiresponses.loading` is true (list-profiles, profile-administration,
  runsheets lists) instead of a blank region.
- **Status vocabulary**: ad-hoc `notification is-success/is-warning` pills
  collapsed onto the new `.az-pill` family (§2).
- **Delete/confirm flows**: destructive actions use `az-btn-danger` with
  `[tooltip]="extrafields.confirm"` reusing an already-localized enum key
  (`profile-administration.enums.ts`) rather than inventing strings.

## 2. New screen vocabulary in `src/styles.css` (+209 lines)

Lives in app-owned `styles.css`, **not** the portal-synced
`themes/utilities.css`, because it encodes frontend screen patterns:
`.az-pill` + `-success/-warning/-danger/-muted` variants and interactive
`.az-chip` (toggleable filter pills: runsheet filters, week-day pickers,
category flags), `.az-notice-sm`, plus the button trio already known
(`.az-btn-primary`, `.az-btn-sm`, `.az-btn-danger`). Variants are
`color-mix()` tints of `--az-success/--az-warning/--az-danger/--az-border`,
mirroring the `.az-notice` construction.

**Gotcha**: `.az-btn-dark` does **not** exist — the theme only defines
`.az-btn-primary/-sm/-danger`. `global-settings` therefore keeps its legacy
`button is-dark` markup; an edit introducing `.az-btn-dark` was reverted.

## 3. Deliberate deviations (behaviour-preserving wins)

- **`.az-filter-bar` not applied** anywhere: the list toolbars are Bulma
  `level` structures; forcing the filter-bar wrapper would break their
  alignment at narrow widths. Left as-is.
- **Hardcoded `No runsheets` `@empty` row** in the runsheets list left as-is:
  replacing it with `EmptyStateComponent` would need a new localized string
  (i18n drift); the row stays literal, as it was.
- **`view-runsheet` hardcodes `section="experiments" component="sheets"`**
  in its shell binding — the route serves experiment sheets only; no dynamic
  derivation added (behaviour-preserving).
- **`titleOverride` / `iconOverride` inputs added to
  `PageShellComponent`** for `timeline-master` and `view-runsheet`: those
  screens need a dynamic title/icon that the plain `title`/`icon` inputs
  cannot express without a second signal pipeline. Defaults unchanged, so
  every other shell consumer is untouched.
- **Reuse of unused localized enum keys** instead of new strings wherever a
  confirm/label already existed in `*.enums.ts` files.

## 4. Shared-cluster specifics

- `list-profiles`: skeleton gate `[rows]="4"`.
- `data-reporting`: `az-card` form container + busy button.
- `messages`: 2 busy buttons → `az-btn-primary` + `animation="spin"`;
  `az-card` compose form.
- `profile-administration`: 7 busy buttons; `az-chip` prefix selector;
  `az-btn-danger` + `[tooltip]="extrafields.confirm"` delete; two
  `has-text-danger` spans → `az-notice az-notice-sm az-notice-danger`;
  `az-btn-primary az-btn-sm` select/deselect-all; skeleton gate.
- `user-guide`: shell wrap; the tab tail was replaced via a Python regex
  because the trailing `}` block carried trailing whitespace the editor could
  not match (see §7 tooling note).

## 5. Phase 5 — `page-header` deletion

`src/app/layout/page-header/` (css/html/spec/ts) deleted; the directory is
gone. Sweep proof: no `is-loading`, `window-max-width` or `app-page-header`
references remain outside `page-shell` itself (only prose mentions in
`page-shell.component.ts` comments). The page-header `$localize` string
`Demo version with static content` moved to `page-shell.component.ts:61`
(`static_title_string`), which is why the static demo notice still renders
(verified in screenshots, §8).

## 6. i18n — zero drift proof

- Base for comparison: working-tree `messages.xlf` captured at prompt-07
  start (`/tmp/i18n-base/messages.xlf`). Sorted `<source>` sets and sorted
  `trans-unit id`s are **IDENTICAL** between base and final tree; only
  `<context>` line-number blocks differ (`/tmp/p07-i18n-proof.log`,
  re-verified post-hoc in `/tmp/p07-xlf-recon.log`).
- The base already contained the prompt-06 shell strings although the
  **committed** `a98c8587` xlf does not: prompt 06 regenerated the catalog
  but never committed it. The prompt-07 xlf commit therefore also pays down
  that extraction debt (shell-string trans-units, source-only) plus line
  refreshes. No new source strings were introduced by prompt 07.
- Consequence: the build's `No translation found for …` warnings
  (`Demo session`, `Quick jump`, `Skip to content`, …) are prompt-06 debt —
  source-only catalog entries awaiting `<target>` translations. Pre-existing,
  out of scope here (translation backfill belongs to prompt 09).

## 7. Build-warning triage & tooling notes

- The 123 `WARNING` lines in the passing build contain **zero NG codes**;
  the NG8113 "not used within the template" warnings seen in an earlier
  failing build (`TooltipDirective`, `NgClass`, `RouterLink`,
  `PageShellComponent` in `GlobalSettingsComponent`) are gone.
- 3 warnings are CSS budget overruns in prompt-06 layout components
  (`topbar.component.css` 2.85 kB, `side-nav.component.css` 2.58 kB,
  `mobile-nav-drawer.component.css` 2.22 kB vs the 2.00 kB budget) —
  untouched by prompt 07; left for prompt 08/10 budget review.
- The remaining warnings are the §6 "No translation found" lines.
- Editor note: `editor` fails to match lines with trailing whitespace —
  verify with `cat -A` first or fall back to a Python regex replacement
  (used for the `user-guide` tail). Shell integration frequently reports
  incomplete output; redirect everything to `/tmp/*.log` and read the file.
- Screenshot serving: `production-static` emits **per-locale**
  `index.csr.html` (no root `index.html`, `--prerender=false` naming), so the
  SPA-fallback server must map unknown paths to `<locale>/index.csr.html`;
  a leading-slash `os.path.exists()` check silently disabled the fallback
  once (fixed in `/tmp/p07-spa.py`).

## 8. Visual verification & commit map

Screenshots at 1440×900 and 390×844 for `/` and `/user-guide/general`
(`/tmp/p07-shot-{root,ug}-{1440,390}.png`): shell header, hero band, static
demo notice, quick-jump grid, card containers and user-guide tabs render
cleanly at both widths; the user-guide tab row stacks vertically at 390 px
(pre-existing responsive behaviour). No layout regressions found.

Commits (oldest → newest):

1. `refactor(frontend): prompt 07 - screen vocabulary utilities` — `styles.css`
2. `… - resources screens` — `src/app/resources/**`
3. `… - runsheets screens` — `src/app/runsheets/**`
4. `… - scheduling screens` — `src/app/scheduling/**`
5. `… - shared screens` — `src/app/shared/**`
6. `… - phase 5: remove page-header, page-shell overrides` — `src/app/layout/**`
7. `chore(frontend): prompt 07 - i18n catalog refresh` — `src/locale/messages.xlf`
8. `docs(frontend): prompt 07 - screens migration notes` — this file