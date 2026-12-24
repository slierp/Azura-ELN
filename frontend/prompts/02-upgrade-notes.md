# Prompt 02 — Angular Upgrade Alignment: EXECUTION NOTES

**Branch:** `upgrade/frontend-angular` · **Executed:** 2026-12-24 · **Result: DONE**
**Start:** Angular/CLI 18.2.x (TS 5.5.4, zone.js 0.14.10) · **End:** Angular 22.3.4 / CLI 22.3.2 (TS 6.0.3, zone.js 0.15.1)
**Node:** 26.13.1 — `ng version` prints `Node.js 26.13.1` with **no "(Unsupported)"** marker.
`@angular/core` engines: `^22.22.3 || ^24.15.0 || >=26.0.0`.

## 1. Majors applied (none skipped)

All four intervening majors were applied, one commit each, gates green before every commit:

| Commit | Angular | CLI | Also bumped |
|---|---|---|---|
| `440c7cff` | 19.2.25 | 19.2.27 | cdk 19.2.19, fontawesome 1.0.0, zone.js 0.15.1 |
| `6f9eb716` | 20.3.36 | 20.3.43 | cdk 20.2.14, fontawesome 3.0.0, TS 5.9.3 |
| `3196aa6c` | 21.2.28 | 21.2.34 | cdk 21.2.14, fontawesome 4.0.0 |
| `ef6b01dd` | 22.3.4 | 22.3.2 | cdk 22.3.5, fontawesome 5.1.0, TS 6.0.3 |

Prep commits (before the majors): `d0cc0bde` added the missing `extract-i18n` script
(`ng extract-i18n --output-path src/locale` — required by this prompt's gate but absent from
frontend; portal had it). `4580b261` committed the untracked `frontend/prompts/` series
(`ng update` refuses to run on a dirty tree).

## 2. Peer-dependency decisions

- **`ng update` silently skips `@angular/cdk` and `@fortawesome/angular-fontawesome`** at every
  major (it only touches the named packages; npm tolerates the peer mismatch during the update's
  own install). CDK was bumped manually in lockstep at each major so every commit is peer-valid.
- **FontAwesome** (`@fortawesome/angular-fontawesome` peers): 1.x→ng19, 2.x/3.x→ng20, 4.x→ng21,
  5.x→ng22. Portal left FA at 0.15 through v19 and jumped to 3.0.0 at v20; frontend went
  0.15 → 1.0.0 (v19) → 3.0.0 → 4.0.0 → 5.1.0 instead — **deliberate deviation** so the tree is
  peer-valid at every intermediate commit, not just at v22.
- `ngx-linky@4.0.0` (peer `@angular/core >=12`) and `@revolist/angular-datagrid@4.35.0` (no peers)
  pass unchanged at every major. `bulma`, `bulma-switch`, `dayjs` have no Angular peers.
- No `.npmrc` anywhere; `legacy-peer-deps=false` throughout.

## 3. Schematic / manual changes worth recording

Applied by schematics (all match portal's equivalent commits): `CommonEngine` from
`@angular/ssr/node`; `BootstrapContext` in `main.server.ts`; `provideServerRendering` from
`@angular/ssr`; `DOCUMENT` from `@angular/core`; top-level `schematics` block in `angular.json`;
`provideClientHydration(withNoIncrementalHydration())`; TS-6 diagnostic suppressions in tsconfigs
(v22 schematic sets `extendedDiagnostics: false`, same as portal); `$safeNavigationMigration`
wrapper in `header.component.html`; removal of redundant `standalone: true`; explicit
`ChangeDetectionStrategy.Eager` on ~48 components; v21 schematic removed the obsolete `lib`
entries from tsconfigs.

Manual (v22 commit):
- **`server.ts` rewritten** to portal's locale-aware pattern: `baseHrefFor(locale)`,
  `browserDistFolderFor` (walk-up from `server/<locale>` to `browser/`), `renderTargetsFor`,
  `CommonEngine({ allowedHosts })`, no-cache headers for `.html`. This fixed static-asset
  resolution under the per-locale `dist/frontend/{browser,server}/<locale>` layout.
- **`prerender` target** → object form `{ "discoverRoutes": true }` + `security.allowedHosts`.
- **`serve:ssr:frontend`** re-pointed to `node dist/frontend/server/en/server.mjs`.
- Removed the dead `// Original` comment block in `app.config.ts` (DoD hygiene).

## 4. Gate results (per major, all green before commit)

- `npx ng build --configuration production-static --prerender=false` → exit 0 at 19/20/21/22.
- `npx ng build` (full, prerender on) → **exit 1** at every major; failure is the pre-existing
  prompt-03 defect family, see §7. Not an upgrade regression.
- `npx ng extract-i18n` → 928 messages at every major.
- `npx ng version` → no "(Unsupported)" at v22.
- Peer checks (`npm ls`) clean at every commit.

## 5. i18n stability

- 928 messages (`src/locale/messages.xlf` + 6 more) at every major.
- **Trans-unit IDs: zero drift** at every step. Only `linenumber` context metadata changed
  (v19 multi-line string reflow). Translations unaffected.
- All 7 locale folders emitted in `dist/frontend/browser/`: `de en es fr it nl pt`.

## 6. Bundle delta and chunking

| Metric | v18 baseline | v22 | Δ |
|---|---|---|---|
| Initial raw | 2.36 MB | 2.47 MB | +3.9% |
| Initial transfer | 427.37 kB | 444.02 kB | +3.9% |
| `main` chunk | ~1.22 MB (+ separate FA chunk) | 1.64 MB | FA pack now folded into `main` |
| `styles` | 0.69 MB | 0.69 MB | unchanged |

The FontAwesome pack no longer emits as its own chunk — it folds into `main` (1.64 MB measured
in current dist). **Budgets in `angular.json` are still 4 MB warning == 4 MB error and the
chunking regression is prompt 08's job** — flagged, not fixed here.

`npm audit`: **76 vulnerabilities (prompt 01 baseline) → 3 (1 moderate, 2 high)** after the
upgrade. The remaining 3 are tracked for prompt 09/10.

## 7. Defect status for prompt 03 (honest classification — do not fix here)

- **v18's B1 (`document is not defined` prerender bootstrap crash) is GONE.** The v22 prerenderer
  bootstraps the app and discovers all 161 routes (including `/.`, proving the monkey-patched
  trailing-slash convention survives prerendering).
- **Prerender still fails, app-level, in the prerender worker** (verbatim from
  `/tmp/fe-up22-prerender.log`):
  - `161× Error: The content returned was empty.` (every route)
  - `14× ERROR Error: NotYetImplemented` (zone.js)
  - `7× Error reading from localStorage: TypeError: Cannot read properties of undefined (reading 'getItem')`
    (caught; originates at `app.component.core.ts:145` — `readExpirationDate`/`readAccountPrivileges`
    touch `defaultView.localStorage`, which the prerender worker lacks)
- **Runtime SSR works on v22:** `node dist/frontend/server/en/server.mjs` serves `/en/` → 200 with
  a ~243 KB fully-rendered document (`<app-main`, dashboard title present), `/` → 200,
  `/en/main-*.js` → 200 (validates the `browserDistFolderFor` walk-up fix).
- Dev-server NG0210 re-verification and the prerender root-cause remain **prompt 03's scope**.

## 8. Smoke-test evidence (headless Chrome 159 + SSR server)

- **SSR `/en/`:** 200, `ng-version="22.3.4"`, `<title>AZURA - Home</title>`, `<app-main` present,
  Demo-version banner present. Root `/` also renders the dashboard.
- **CSR `/en/`** (static server mapping directory → `index.csr.html`, prompt-01 method):
  209 KB DOM, `ng-version="22.3.4"`, `<app-root>`, `<app-page-header>`, `<app-main>` present,
  Demo banner present, sidebar shell (`<aside class="menu">`, navbar, 12 menu labels) present.
- **Client-side routing proven working:** requesting `/en/index.csr.html` makes the router treat
  `index.csr.html` as the path, miss all routes, and fall through to the `**` wildcard →
  `<app-error>` rendered. Correct v22 router behavior.
- **`/.` URL convention intact:**
  - `Location.stripTrailingSlash` still exists and is still called by v22 framework code
    (`@angular/common` `_location-chunk.mjs`: `PathLocationStrategy.prepareExternalUrl` and
    `@angular/router` navigation comparison) — the module-level monkey-patch in `app.config.ts`
    is alive on v22.
  - The `/.` suffixes are native template/data literals (`routerLink="/user-guide/facilities/."`,
    `app.shortcuts.ts`: `/schedules/schedule/.` etc.) — version-independent.
  - Sidebar menu *items* render only after the accordion toggle (`@if(toggle_runsheets)` in
    `app.component.html`) — collapsed by default; the missing menu anchors in a dump-dom capture
    are by design, not a regression.
- Portal's `TrailingSlashPathLocationStrategy` was deliberately **not** ported — frontend keeps
  its own `/.` convention + monkey-patch (backend/nginx URL contract). Centralization is
  prompt 04's job.

## 9. Handoffs to other prompts

- **03:** prerender empty-content root cause (localStorage in worker, zone.js NotYetImplemented);
  dev-server NG0210 re-verification.
- **04:** centralize the `stripTrailingSlash` monkey-patch; interaction of
  `withNoIncrementalHydration()` with hydration strategy.
- **08:** budget slack (4 MB == 4 MB), FA-folded-into-main chunking, per-locale duplication
  (16.62 MB total browser JS across 7 locales).
- **09/10:** remaining 3 npm-audit vulnerabilities; lockfile policy.

## 10. DoD checklist

- [x] Highest major reached: **22** (portal parity), one commit per major, no schematic leftovers
      (dead comment blocks removed; tree clean; history = prep + 4 major commits).
- [x] `ng version` has no "(Unsupported)" on Node 26.13.1.
- [x] Build gates exit 0 with `--prerender=false`; full prerender fails **only** on the
      pre-existing prompt-03 defect family, documented verbatim above (§7).
- [x] 7 locales emitted; `extract-i18n` clean; 928 messages, zero ID drift.
- [x] This notes file records majors applied/skipped, peer decisions, SSR-entry changes, size
      delta, and defect status changes.