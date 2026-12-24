# Prompt 04 — Architecture Refactor (dedupe, single sources of truth)

## Objective
Remove the duplication that makes this codebase expensive to change, without altering
behaviour, URLs or the backend contract. Prompt 03 fixed *what breaks*; this prompt fixes
*what is repeated*. Work in small commits per cluster (A, B, C, …) and keep both build
configurations green after each.

## A. One icon registry (architecture today, 1 MB payoff in prompt 08)
**30 components** each call `library.addIconPacks(fas)` (and **34** inject `FaIconLibrary`),
which is why the whole `free-solid-svg-icons` pack sits in the **initial** 1.22 MB chunk.
- Create `src/app/core/icons.ts` exporting `provideIcons(): EnvironmentProviders` that
  registers the icon set **once** in `app.config.ts` (`providers: […, provideIcons()]`).
- Two acceptable end-states, pick one and record it:
  - **A1 (recommended)**: keep the pack registration but move it to the shell bootstrap
    **and** lazy-load the pack (`import('@fortawesome/free-solid-svg-icons').then(...)`) so
    the initial chunk drops; verify every screen still renders its icons (a quick pass over
    the four feature areas + a `grep -rho 'icon="[a-z-]*"' | sort -u` inventory).
  - **A2**: switch to per-icon `faIcon` imports (`@fortawesome/angular-fontawesome` supports
    `[autoAddIconToLibrary]`/direct icon inputs) — bigger diff, smallest bundle.
- Then delete `FaIconLibrary` injection and `addIconPacks(fas)` from all 30 components
  (`grep -rl 'addIconPacks' src --include=*.ts` must return only the registry file).

## B. One session/globals source
`getGlobals()` exists in **four** services (`app.service.core.ts`,
`shared.service.core.ts:58`, `resources.service.core.ts:128`,
`runsheets.service.core.ts:126`, `scheduling.service.core.ts:59`) and **17 components**
unpack `[locale, timezone, type]` and re-derive privileges:
`this.type !== environment.COOKIE_VALUE_STAFF && this.type !== environment.COOKIE_VALUE_ADMIN`.
- Create `src/app/core/session.service.ts` with `readonly locale/timezone/type/fileserverPath`
  (signals are a good fit) plus `isStaff`, `isAdmin`, `canEdit` and a `refresh()` that reads
  cookies/localStorage **through `DOCUMENT` + `isPlatformBrowser`** (prompt 03 B1/B7).
- Delete the four `getGlobals()` copies; components read the service. Keep the
  `fileserver_path` behaviour used by `runsheets` exactly as-is.
- Same file (or `api-error.ts` from prompt 03) hosts the date helpers that are duplicated in
  four services: `convertAndFormatFromUTCDateTime`, `convertAndFormatFromUTCDateOnly`,
  `boolArrayToInt`, `intToBoolArray`. One implementation, unit-tested (the `week_days`
  bitmask ↔ boolean-array round trip is the risky one — test it).

## C. One CRUD feedback/refresh spine
23 files carry the same `read_success | save_success | save_fail | saving | enable_refresh`
flags with 3/5/10 s timers, and 9 files repeat the "disable the refresh button for 5 s"
logic. Prompt 03 introduced `NotificationService`; now finish the job:
- `NotificationService`: `success(key) | fail(err) | info(key)` + `state` observable;
  destroy-safe (no timers survive), notices rendered by **one** component placed in the
  shell (prompt 06 styles it) instead of per-page `<div class="notification …">` blocks.
- `RefreshGuardService`: `cooledDown` signal + `run<T>(obs$)` that suppresses re-entry.
- Convert components to use them and delete the local flags. Keep the same UX timing so
  nothing surprises users mid-migration.

## D. One navigation model (kills three copies of the menu tree)
`app.component.html` renders the whole sidebar **twice** (desktop 26–156, mobile 219–344)
from `app.shortcuts.ts` + `app.sections.ts`, and `page-header.component.ts` keeps a **third**
copy of the section→shortcut mapping (`getShortcutsForSection`, lines 64–75).
- Define the model once, typed:
  ```ts
  export interface NavItem { key: string; path: string; icon: string; label: string; privilege?: Privilege }
  export interface NavSection { key: string; icon: string; label: string; items: NavItem[] }
  ```
  built in `src/app/core/nav.service.ts` from `sections` + the five `*_shortcuts` maps, and
  expose `lookup(section, component)` for `page-header`.
- Prompt 06 builds the visual `SideNavComponent`/`MobileNavDrawerComponent` on top of it; in
  this prompt make the *data* single-sourced and have the existing markup consume it (so the
  restyle is a template swap, not a rewrite).
- Route titles currently duplicate the same strings again (`app.routes.ts` lines 18–34
  re-declare `facilities_overview`, `sheets`, …). Drive titles from the nav model so a label
  change is one edit.

## E. Lazy routes for the remaining eager imports
`app.routes.ts` eager-imports ten `shared/*` components (profile-settings, gallery,
administration, global-settings, user-guide, data-reporting, backups, messages, error,
main). Convert them to `loadComponent` exactly like the `facilities/*`, `experiments/*` and
`schedules/*` routes already do. Keep every `path` (including the `/.` suffix), every `title`
and the wildcard `**` last. Confirm new per-route chunks appear in the build log.


## F. The static-demo data path (decision-gated)
Today: `*.service.core.ts` (logic) → `*.service.ts` (live subclass, 4 files) →
`*.service.static.ts` (fixture subclass, 4 files, 580 lines of inline JSON) plus
`app.component.static.ts`, all swapped by seven `fileReplacements` in `angular.json`.
- **Option A (recommended)**: introduce `src/app/core/api-client.ts` — a thin wrapper over
  `HttpClient` (`get/post/put/delete` with `withCredentials`, base-URL logic from
  `AppService`, typed responses, error mapping through `describeApiError`). Services compose
  it instead of `HttpClient`. The static variant then becomes **one** replacement
  (`app.config.static.ts` providing a `StaticApi` that answers from fixtures stored as
  `src/assets/static/*.json`), removing four fixture subclasses and taking the fixture JSON
  out of the app chunks (assets are cacheable).
- **Option B**: keep the current inheritance + `fileReplacements` and only dedupe inside the
  `.core.ts` files.
- Whichever you pick: `npx ng build --configuration production-static` stays green, the demo
  banner (`environment.STATIC`) still shows, and `app.component.static.ts`'s "never expire"
  override is either kept or replaced by a `SessionService` flag — the demo must still not
  log itself out.

## G. Typing the API surface
There are **264 `: any`** occurrences and `(res: any)` inside almost every subscribe.
- Give every service method a real return type using the models already in
  `src/app/**/models/*.ts` (`Tool`, `Recipe`, `Category`, `Sampletype`, `Operator`,
  `Qualification`, `Header`, `Step`, `Globals`, `Profile`, `Message`, `Utilization`, …);
  `http.get<Tool[]>()` instead of casting later.
- Where no model exists, add one (no `any` in new code).
- Biggest offenders first: `resources.service.core.ts`, `shared.service.core.ts` (nearly
  every method is `formData: any`), `scheduling.service.core.ts`, `page-header.component.ts`
  (`selected_shortcuts: any`).
- `strictTemplates`, `noPropertyAccessFromIndexSignature` and `noImplicitOverride` are on —
  do not relax them in `tsconfig.json`.

## H. URL/trailing-slash convention in one documented place
`app.config.ts` patches `Location.stripTrailingSlash` at module scope (lines 25–44) with no
explanation, and the `/.` suffix repeats across `app.routes.ts` and templates.
- Move the patch to `src/app/core/trailing-slash.ts` with a comment explaining the nginx /
  portal contract, its quirks (query-string handling) and what breaks without it; import it
  for side effect from `app.config.ts`.
- Add unit tests for: `/schedules/schedule/`, `/schedules/schedule/.`, a path with a query
  string, and the root `/`.
- Do **not** change the public URLs.

## I. Small structural hygiene
- Create `src/app/core/` (services above) and `src/app/layout/` (shell pieces) so `shared/`
  stops being a catch-all; move `page-header` there. Keep moves in one commit per cluster so
  `git mv` history stays readable.
- Replace `NgClass` with `[class.x]` bindings where trivial; delete unused imports that the
  A–H work exposes.
- Pick one naming convention for new code (the enum field objects use `snake_case` keys;
  component fields mix) and note the choice — do not mass-rename.
- Delete the commented-out "Original" provider block and any other dead code.

## What NOT to do here
- No visual changes (05–07). No bundle tuning beyond what A/E produce naturally (08).
- No backend/URL contract changes. No new dependencies — CDK is already present.

## Definition of Done
- `grep -rc 'addIconPacks' src/app --include=*.ts` → only the registry file;
  `grep -rc 'getGlobals()' src/app --include=*.component.ts` → 0;
  `err\.error\.detail` → still 0 (prompt 03 holds).
- The nav tree exists once as data and `page-header` consumes it; routes are lazy; the
  trailing-slash patch is documented and tested.
- Option A or B chosen for the static demo, recorded with rationale, both builds green.
- Measurable reduction in `: any` (report before/after counts) with no `@ts-ignore`.
- `prompts/04-architecture-notes.md`: decisions (A1/A2, static A/B), file inventory, the
  greps above, sizes observed, components touched per cluster.
