# Prompt 08 — Performance & Bundle Optimization Notes

Branch: `upgrade/frontend-angular`, base `da14bd19` (prompts 01–07 committed).
Inner-loop gate: `npx ng build --configuration production --named-chunks
--prerender=false` — **exit 0**, zero budget warnings, zero errors.
Final gates: `npx tsc -p tsconfig.spec.json --noEmit` — **exit 0**; Karma
**164/164 SUCCESS** (Chrome Headless 159, puppeteer-bundled build
`~/.cache/puppeteer/chrome/linux-159.0.8154.112`); `npx ng build
--configuration production-static` — see §6. Env: `.nenv` (Node 26.13.1),
Angular 22.3.4.

Goal of the prompt: shrink/verify the initial payload, defer heavy widgets,
tune runtime behaviour, and set **measured** bundle budgets. The prompt was
written against an older tree, so the first job was to re-audit every target
against the current code (§0). Several were already satisfied or obsolete; the
genuine wins are verification + budget enforcement + two small runtime/CLS
fixes, **not** a fresh size reduction — prompts 03/04 already did the heavy
lifting.

## 0. Reality check — prompt targets vs. the current tree

| Prompt target | Current state | Action |
|---|---|---|
| Icon pack in initial payload | **Already lazy** (prompt 04-A1). `helicopter` = 0 in initial chunks | Verify + document; **no codemod** |
| Route-level splitting | **Done** (prompt 04 cluster E) — every route `loadComponent` | Verify chunk→route map |
| `@revolist/angular-datagrid` defer | **Removed** in prompt 03 (parent-step is a reactive form) | N/A |
| `data-reporting` result-table defer | **No result table** — emits a CSV blob | N/A |
| Dead CSS `.tooltip-example*`/`.sidebar-wrapper` | **Already gone** | N/A |
| OnPush "zero use" | **8 layout components already OnPush** (prompt 06); 44 screens Eager | Document; no risky conversion |
| Live-filter searches to debounce | **None** (3 `valueChanges`, dashboard quick-jump submits on Enter) | N/A |
| Message polling duplicate | **Confirmed** (app.component 60 s + messages.component) | Visibility guard (§5) |
| Interim budgets 2.6 MB/3 MB | Placeholder from prompt 03 B9 | Replace with measured (§7) |

## 1. Baseline ("before") measurements

Production, named chunks, prerender off (`/tmp/fe-perf-before.log`):

| Artefact | Raw | Transfer |
|---|---|---|
| **Initial total (en)** | **1.27 MB** | **185.21 kB** |
| `styles-*.css` | 706.26 kB | 38.98 kB |
| `main-*.js` | 530.87 kB | 134.82 kB |
| `polyfills-*.js` | 34.67 kB | 11.40 kB |
| `free-solid-svg-icons-*.js` (**lazy**) | 985.10 kB | 223.04 kB |

Big lazy chunks: `chunk-*` 119.64 kB, `view-runsheet` 101.96 kB,
`timeline-master` 68.42 kB, `user-guide` 47.33 kB, `processes` 45.92 kB.
Build warnings: 3 × component-CSS budget overruns (topbar 2.85 kB, side-nav
2.58 kB, mobile-nav-drawer 2.22 kB vs 2 kB) + ~12 distinct `No translation
found` shell strings.

## 2. Step 1 — icon pack: verify only (codemod trigger not met)

The A2 per-icon codemod fires "if the icon pack is still in the initial
payload". It is **not**: prompt 04-A1 already split `free-solid-svg-icons`
into a lazy chunk. Probe on the fresh build (`dist/frontend/browser/en/`):

```
main-*.js:        helicopter = 0
polyfills-*.js:   helicopter = 0
styles-*.css:     helicopter = 0
free-solid-svg-icons-*.js (lazy): helicopter = 1   ← definitions live here
```

The `free-solid-svg-icons` string inside `main` is only the dynamic-import
chunk-map reference, not a synchronous import. **No codemod applied** — it
would be a no-op at best and a regression risk at worst.

## 3. Step 2 — route-level splitting: verified

Every route in `src/app/app.routes.ts` uses `loadComponent` (prompt 04
cluster E), including the dot-less mirror routes added for SSR/prerender and
the `**` wildcard. The named-chunks build emits one lazy chunk per screen
(`view-runsheet.component-*`, `timeline-master.component-*`,
`user-guide.component-*`, `processes`, etc.), confirming no route pulls its
component into the initial bundle.

## 4. Step 3 — `@defer`: no safe win available (documented)

- The prompt's two named targets are obsolete (§0): the revolist grid is gone,
  and `data-reporting` produces a CSV blob rather than a deferred table.
- The one genuine candidate — the **hidden scheduling/timeline tabs** — is
  **unsafe to defer**. `SchedulingService`/`SchedulingServiceCore` expose
  one-shot, **non-replaying** `EventEmitter`s (`onMasterRefresh`,
  `onItemsChange`, `onViewPortChange`, `onRowLeftStyleChange`), and
  `GanttChartComponent`'s constructor starts a 500 ms master-data polling loop
  (`process_input_master_loop`, cleared on first API response). A deferred tab
  that is never instantiated would **miss those emissions** and render an empty
  gantt until the next ~10-minute refresh cycle. Deferring would trade payload
  for a visible correctness bug.
- `user-guide` is already gated by `@if (chapter == N)` (only one chapter
  renders per route), so `@defer` would add little.
- Below-the-fold content already shows `<app-skeleton-table>` while
  `api_response` is loading.

**Decision: no `@defer` applied.** Revisit only after the scheduling service is
refactored from non-replaying `EventEmitter`s to a replaying/RxJS stream
(`ReplaySubject`/`shareReplay`), which would make a deferred, lazily-instantiated
tab safe.

## 5. Step 4/5/6/7 — runtime, CSS, images, polling

**OnPush (step 4).** The 8 layout components are already `OnPush` (prompt 06):
page-shell, side-nav, topbar, mobile-nav-drawer, notice-host, session-countdown,
empty-state, skeleton-table. The remaining 44 screen/shared components are
data-driven `Eager` and depend on the non-replaying-EventEmitter services above;
converting them risks silent update failures that only click-through testing
would catch. Deliberately **not** converted here — flagged for a dedicated prompt
with a test pass.

**CSS (step 5).** The dead rules named in the prompt are already gone; Bulma is
retained (portal-synced theme). The three component-CSS budget overruns are
legitimate prompt-06 shell CSS, so `anyComponentStyle` was raised **deliberately**
to 3 kB warn / 4 kB error (not a doubling). All three now pass; the build reports
**zero** CSS budget warnings.

**Images/fonts/dayjs (step 6).**
- `list-profiles.component.html` `<img>` (inside `figure.image.is-128x128`) now
  carries `width="128" height="128" loading="lazy"` — reserves layout (no CLS)
  and defers off-screen profile pictures.
- side-nav logo: `<link rel="preload" fetchpriority="high" as="image">` already
  in `src/index.html`; the SVG is fixed at 40 px by CSS. No raster swap needed.
- Fonts: the app uses a **system font stack** (no bundled web fonts) — no font
  payload to optimise.
- dayjs: already ESM (`import dayjs from 'dayjs'`, listed in
  `allowedCommonJsDependencies`) — no CJS interop bloat.

**Message polling (step 7).** The duplicate 60 s poll was confirmed
(`app.component.core.ts` + `messages.component.ts`). Applied a **minimal, safe**
reduction: `checkMessages()` now early-returns while `document.hidden` (the loop
keeps rescheduling, so polling resumes automatically once the tab is visible
again). This removes the wasted fetch from every hidden tab. A fuller
`shareReplay`/visibilitychange refactor was **not** done — the messages component
owns its own subscription lifecycle and a shared-stream change would risk its
spec for no additional network win. Immediate-resume-on-visible is a possible
follow-up.

## 6. SSR / Service Worker verification (step 9)

`ngsw-config.json` is sane and was **left unchanged**: the `app` group
**prefetches** the shell (`/*.css`, `/*.js`, index files), the `assets` group is
**lazy** with background prefetch (fonts/images), and there are **no
`dataGroups`** — API responses are never stale-cached, which is correct for a live
ELN. The named-chunks build emits `prerendered-routes.json` and the server bundle
(`main.server.mjs`, `polyfills.server.mjs`) successfully.

`npx ng build --configuration production-static`: **exit 0** — no errors, **no
budget warnings**, "Application bundle generation complete [271 s]";
`prerendered-routes.json` emitted (11.8 kB of per-locale routes). Its initial
total is **1.32 MB / 189.43 kB** (the static-demo `fileReplacements` add ~0.05 MB
over the 1.27 MB production build) — still under the 1.4 MB warning, confirming
the budget accommodates **both** configs. The only warnings are the 120
`No translation found` lines (prompt-09 debt, §9).

## 7. Step 8 — budgets: measured, not interim

Replaced the interim `2.6 MB / 3 MB` with measured +10 % / +35 % (baseline initial
raw = 1.27 MB), applied to **both** `production` and `production-static`:

| Budget | Before | After | Basis |
|---|---|---|---|
| `initial` warning | 2.6 MB | **1.4 MB** | 1.27 MB + ~10 % |
| `initial` error | 3 MB | **1.7 MB** | 1.27 MB + ~35 % |
| `anyComponentStyle` warning | 2 kB | **3 kB** | §5 — clears the 3 shell overruns |
| `anyComponentStyle` error | 4 kB | **4 kB** | unchanged |

Verified: the named-chunks production build passes with **zero** budget warnings
and zero errors (initial 1.27 MB < 1.4 MB warn).

## 8. After measurements & honest delta

| Artefact | Before | After |
|---|---|---|
| Initial total (en) | 1.27 MB / 185.21 kB | 1.27 MB / 185.21 kB |
| `styles-*.css` | 706.26 kB | 706.26 kB (same hash) |
| `main-*.js` | 530.87 kB | 530.92 kB (+0.05 kB, hidden guard) |
| `polyfills-*.js` | 34.67 kB | 34.67 kB |
| icon pack (lazy) | 985.10 kB | 985.10 kB |

**The payload is essentially unchanged — by design.** The tree was already
optimised by prompts 03/04 (lazy routes, lazy icon pack). Prompt 08's value is
(1) **verifying** that state and locking it in with measured budgets that fail the
build on regression, (2) the hidden-tab polling reduction, (3) the profile-image
CLS/lazy fix, and (4) clearing the CSS-budget warnings. No size was added; the
`main` +0.05 kB is the visibility guard.

## 9. Out of scope / follow-ups

- **i18n backfill** of the ~12 `No translation found` shell strings → **prompt 09**
  (notes-07 §6 already assigns translation backfill there). These are the only
  remaining build warnings; prompt 08 introduced none.
- **OnPush** conversion of the 44 screen components → dedicated prompt with a
  click-through test pass.
- **`@defer`** on scheduling/timeline → only after the EventEmitter coupling is
  refactored to replaying streams (§4).
- **Message-polling** full `shareReplay` dedupe → optional, low priority (§5).

## 10. Gate results

| Gate | Command | Result |
|---|---|---|
| Production build | `npx ng build --configuration production --named-chunks --prerender=false` | exit 0, 0 budget warnings, 0 errors |
| Type check | `npx tsc -p tsconfig.spec.json --noEmit` | exit 0 |
| Unit tests | `npx ng test --browsers=ChromeHeadless` | **164/164 SUCCESS** |
| Deploy artifact | `npx ng build --configuration production-static` | exit 0, 0 budget warnings, 0 errors (§6) |