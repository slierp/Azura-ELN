# Prompt 08 — Performance & Bundle Optimization

## Objective
Take the initial payload from the verified baseline (**2.36 MB raw / 427 kB estimated
transfer**, largest initial chunk **1.22 MB**) to something proportionate, and leave budgets
that actually protect it. Measure before, measure after, same commands both times.

## Baseline to beat (from `prompts/01-node-compat-notes.md`)
| Artefact | Baseline |
|---|---|
| Initial total (en) | 2.36 MB raw / 427 kB transfer |
| Largest initial chunk | 1.22 MB (contains the whole `free-solid-svg-icons` pack) |
| `styles-*.css` | 720 kB raw / 39.7 kB transfer (Bulma + bulma-switch + theme) |
| `main-*.js` | 178 kB raw |
| `polyfills-*.js` | 45.65 kB raw / 14 kB transfer |
| Notable lazy chunks | `view-runsheet` 103 kB · `timeline-master` 67 kB · `processes` 47 kB |
| Server bundle | `server.mjs` 1.14 MB + chunk 1.02 MB + `polyfills.server` 280 kB |

## Steps

### 1. Font Awesome: stop shipping every solid icon (biggest single win)
Prompt 04-A moved registration out of 30 components; now verify the payoff:
- Build with named chunks (`npx ng build --configuration production --named-chunks`) and
  probe: the icon-pack marker `helicopter` must no longer appear in an **initial** chunk
  (`grep -c helicopter dist/frontend/browser/en/<initial chunk>`).
- If the pack is still initial (A1 lazy-import variant didn't tree-shake), go to A2:
  per-icon `faIcon`/`[faIcon]` inputs with typed imports and a codemod over the
  `icon="kebab-name"` strings (inventory them first:
  `grep -rho 'icon="[a-z0-9-]*"' src/app --include=*.html | sort -u` — the app uses a few
  dozen, not thousands). Keep `fa-layers`/`fa-layers-counter` working (message badge).
- Record the raw/transfer delta. Expect well over 1 MB raw saved.

### 2. Route-level splitting completeness
- All 10 previously eager `shared/*` routes became `loadComponent` in prompt 04-E: confirm
  each now emits its own chunk and that `/` (dashboard) stays small.
- Watch for shared-vendor pull-up: `user-guide`, `data-reporting`, `profile-administration`
  and the three backups screens share `PageShell`/`NoticeHost` — fine, but make sure the
  **largest** screens do not all land in one chunk (`--named-chunks` tells you).

### 3. `@defer` the heavy, not-immediately-visible widgets
Use Angular's built-in defer syntax (no new dependency) inside the routes that own them:
- the `@revolist` grid in `runsheets/view-runsheet/steps/step/parent-step.component.ts`
  (`@defer (on viewport; prefetch on idle)`),
- the gantt chart in `scheduling/gantt-chart/` and the timeline canvases,
- the `user-guide` article bodies below the fold,
- `data-reporting` result tables (defer until filters are used / viewport).
Each deferred block needs `@placeholder` (`.az-skeleton`) and `@loading` handling so the
restyle from prompts 06–07 stays intact. Verify the deferred chunk appears separately.

### 4. Change detection on the hot paths
Zero components use `OnPush` today. Apply `ChangeDetectionStrategy.OnPush` where input-driven
and cheap to prove: `page-shell`/`page-header`, the new layout components, list/table presentational
pieces, dialogs. For the components that mutate arrays in place (steps, bookings, gantt cells),
either switch to signals/immutable updates or leave them default — a half-migrated `OnPush`
component silently stops updating, so prove each with a click-through of the affected flow
(add/edit/delete a row, re-book a slot, drag in the gantt).
`provideZoneChangeDetection({ eventCoalescing: true })` is already on — keep it.

### 5. Styles
- After prompt 05 removed `bulma-switch`, re-measure `styles-*.css`. Bulma's full CSS is
  ~660 kB raw / ~36 kB gzipped: **acceptable** for this app — the decision to keep it (recorded
  in `src/themes/README.md`) stands; say so explicitly with the number rather than half-purging.
- Move what you can out of the global bundle: dead rules in `src/styles.css`
  (`.tooltip-example*` demo rules, unused `.sidebar-wrapper`) get deleted; component-scoped
  styles belong in components (they total only 601 lines today).
- Confirm the theme still wins the cascade (prompt 05 offsets) after any reordering.

### 6. Third-party & misc
- `dayjs` is listed in `allowedCommonJsDependencies`: check whether the ESM entry resolves
  cleanly now (`grep -r "from 'dayjs" src | head`) and whether only the plugins actually used
  are imported; remove the allow-list entry if the warning is gone, keep it (with the reason)
  otherwise.
- Static-demo fixtures: if prompt 04-F Option A landed, re-measure the
  `production-static` bundle separately — the inline JSON left the JS chunks.
- Images: add `width`/`height` (or CSS aspect boxes) to `<img>`/`<figure>` (logo) so the
  sidebar does not shift; keep the `<link rel="preload">` for the logo in `index.html`;
  `loading="lazy"` for anything below the fold (profile pictures, guide images).
- Fonts: the theme uses a system stack (`--az-font-sans`) — do not add webfonts; that is a
  deliberate win (no CLS, no extra requests). Record it.


### 7. Runtime data behaviour
- Every `subscribe` in a component must unsubscribe (prompt 03 wired `DestroyRef`); while
  checking, add cancellation on route change so a slow `/get-*` response cannot write into a
  destroyed screen.
- De-duplicate the obvious repeats: the shell polls `getMessages` every 60 s while screens may
  fetch it too; route it through one service (`shareReplay({ refCount: true })` or an explicit
  refresh) and stop polling while the tab is hidden.
- Debounce the search inputs (`main.component`, `list-resources`) instead of firing on every
  keystroke.

### 8. Budgets that protect the result
Replace the current `initial` `4MB == 4MB` with measured numbers — warning ≈ current +10 %,
error ≈ current +35 % (state both per configuration in the notes) — and keep
`anyComponentStyle` tight (`2kB/4kB` today; verify that still holds after the restyle and
adjust deliberately, never by doubling). The build must pass the budgets with no warning.

### 9. SSR, service worker, and what users actually download
- With prerender green (prompt 03), check a built route's HTML: it must contain shell markup
  (not an empty `<app-root>`), and hydration must not visibly re-render (no flash, no jump).
- `ngsw.json` (after prompt 03 B8) must precache the initial chunks + styles + theme CSS; the
  assets group lazy-caches images. There must be **no** data group caching `/backend/api` —
  the app is session-bound; caching API responses would leak data between users.
- Preview the production output and confirm the SW activates and offline navigation to a
  precached route still renders the shell:
  ```bash
  npm run build && node dist/frontend/server/server.mjs > /tmp/fe-ssr.log 2>&1 &
  curl -sS -o /dev/null -w '%{http_code}\n' http://localhost:4000/
  ```
  (adjust the entry path to wherever prompt 02's migration moved the server).
- 7 locales are built: measure **per locale** (one visit downloads one locale) and note the
  total `dist/` size for the deploy artefact.

### 10. Measurement method (so the numbers are honest)
```bash
source .nenv/bin/activate
npx ng build --configuration production --named-chunks > /tmp/fe-perf-after.log 2>&1; echo EXIT=$?
# initial total + top chunks come from the log; probe a specific bundle's contents with:
grep -c helicopter dist/frontend/browser/en/<chunk>.js
ls -S dist/frontend/browser/en/*.js | head -10
# optional, only if the tool is already available offline:
npx --no-install source-map-explorer dist/frontend/browser/en/<largest>.js 2>/dev/null || true
```
Compare against the prompt-01 log, not against memory.

## What NOT to do here
- No feature or visual changes; a perf-driven template change is a `@defer`/binding change only.
- No new dependencies (no bundle-analyzer install, no library swaps beyond what is stated).
- Never cache API responses in the service worker.

## Definition of Done
- `prompts/08-performance-notes.md` holds a before/after table (initial raw + transfer, the ten
  largest chunks, styles bundle, server bundle, per-locale note) with the exact commands used.
- The icon pack is provably out of the initial payload; every lazy route emits its own chunk;
  deferred widgets load separately with skeleton placeholders.
- Budgets warn before they fail, and the build passes them clean.
- `npm run build` (prerender ON) and `npx ng build --configuration production-static` exit 0;
  the SW precache manifest lists JS + CSS; API responses remain uncached.
- A sanity pass per area (no `NG0…` warnings, no missing-icon errors, deferred content appears
  on scroll) recorded in the notes.
