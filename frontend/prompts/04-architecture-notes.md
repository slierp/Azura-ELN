# Prompt 04 — Architecture Notes (clusters A + B executed)

Branch: `upgrade/frontend-angular`. Inner-loop gate: `npx ng build --prerender=false`
(exit 0). Final gate: `npm run build` — SSR + prerender (329 routes, 7 locales) + i18n,
exit 0, zero `content returned was empty` / `ng-localhost` / `document is not defined`
hits. Static-demo gate: `npx ng build --configuration production-static` — exit 0
(329 routes prerendered, 271 s). Spec type-check: `npx tsc -p tsconfig.spec.json --noEmit` — exit 0. Spec run:
`CHROME_BIN=… npx ng test --browsers=ChromeHeadless` — **TOTAL: 82 SUCCESS, 0 FAILED**
(65 before this prompt; +10 date-utils specs, +session.service specs).

> **Commit note.** Clusters A and B landed as **one** commit, not two: ~40 files were
> touched by both clusters (every service lost its icon-pack injection *and* its
> `getGlobals()`/helpers; several components both), so a clean A-then-B split would have
> produced an unverifiable intermediate state. Each cluster was gated separately before
> B started; the combined tree was re-gated end-to-end afterwards.

## A. One icon registry — DONE (option A1)

**Decision: A1** (keep the pack registration, move it to shell bootstrap, lazy-load it).
A2 (per-icon `faIcon` imports) was rejected for this prompt: bigger diff, and prompt 08
owns bundle tuning.

- New `src/app/core/icons.ts`:
  - `provideIcons(): EnvironmentProviders` — registers the solid pack **once** via an
    `APP_INITIALIZER` that lazily `import()`s `@fortawesome/free-solid-svg-icons`.
    Because the import is dynamic, the ~1 MB pack leaves the initial chunk entirely and
    ships as its own lazy chunk (see sizes below); Angular waits for the initializer
    before first render, so no screen can flash missing icons.
  - `registerSolidIconPack(library)` — the only `addIconPacks` call site left in the repo
    (DoD grep: `grep -rl 'addIconPacks' src/app --include=*.ts` → `src/app/core/icons.ts`).
    Used by both `provideIcons()` and the test setup.
- `app.config.ts` calls `provideIcons()` first in `providers`.
- Removed `FaIconLibrary` injection + `addIconPacks(fas)` from **37 files**
  (components, `page-header`, `app.component.{core,static,ts}`, and the runsheet
  inheritance chains that passed `library` through `super()` / `new StepComponent(…)`).
  Two one-liner constructors lost *only* the icon call; `profile-settings.component.ts`
  additionally kept its real body (`this.profile = new UserProfile(); this.OnInitSubscription = new Subscription();`) — restored manually.
- `testing/spec-setup.ts`: `registerSolidIconPacks()` became `async` and delegates to
  `registerSolidIconPack`; **39 spec files** switched to `await` (26 pre-existing + 13
  patched later: eventlog, page-header, groups, header, step, steps, global-settings,
  profile-administration, profile-settings, list-profiles, new-runsheet, error,
  create-schedule). `_doc: Document` params stayed in services (static subclasses pass
  them via `super()`).

**Bundle effect** (production build): initial total **2.53 MB → 1.53 MB** raw
(230.58 kB estimated transfer); the pack now lives in lazy `chunk index`
**985.10 kB raw / 223.04 kB transfer**, fetched on demand.

## B. One session/globals source — DONE

### New files

- `src/app/core/date-utils.ts` — the four helpers duplicated across the services,
  moved verbatim: `convertAndFormatFromUTCDateTime`, `convertAndFormatFromUTCDateOnly`,
  `boolArrayToInt`, `intToBoolArray`. Unit-tested (`date-utils.spec.ts`, 10 specs)
  including the risky `week_days` bitmask ↔ boolean-array round trip.
  Note: `convertAndFormatFromUTCTime` (resources/scheduling) and
  `convertAndShortFormatFromUTCDateTime` (runsheets) are *different* functions and were
  left where they are; `getGlobalsBackend()` also stays in `shared.service` (distinct
  concern: backend globals DTO, not session state).
- `src/app/core/session.service.ts` — `SessionService` (`providedIn: 'root'`):
  - signals `locale` / `timezone` / `type` / `fileserverPath`;
    computed `isStaff` / `isAdmin` / `canEdit` (replace the scattered
    `type === environment.COOKIE_VALUE_*` comparisons; UX-only gating, never a security
    boundary — see app.environment.core.ts B12).
  - `refresh()` — reads cached globals from localStorage through `DOCUMENT`, guarded by
    `defaultView?.localStorage` (prompt 03 B1/B7: domino has a `defaultView` without
    `localStorage`, so prerender skips storage entirely). Under `environment.STATIC` it
    reproduces the old static-demo `getGlobals()` exactly: `en-GB` /
    `Europe/Amsterdam` / admin type / `http://192.168.0.1/`.
  - `syncGlobalsFromBackend()` — reproduces old `AppServiceCore.getGlobals()`: when the
    localStorage cache is incomplete it fetches `/get-globals`, derives locale/timezone
    via a private `calc()` (moved verbatim), caches the result and updates the signals.
  - `fileserver_path` behaviour kept exactly as-is (runsheets accepted any string, empty
    string included — `refresh()` therefore uses `!== null`, not truthiness).
- `src/app/core/session.service.spec.ts` — 7 specs (defaults, privilege derivation,
  localStorage read, empty-cache defaults, empty-string fileserver, SSR no-op without
  `defaultView`, no-crash when `defaultView` lacks `localStorage`).

### Removed

`getGlobals()` copies + the four helper methods + the `locale/timezone/type/
fileserverPath` fields from **all 10** core+static service variants
(`app`, `shared`, `resources`, `runsheets`, `scheduling` × core/static), and the
now-unused `environment`/`timezones` imports from 5 core services. DoD greps:
`grep -rc 'getGlobals()' src/app --include=*.component.ts` → **0**;
`err\.error\.detail` → **0** (prompt 03 holds).
### Migrated components (19 + shell)

Standard pattern — `inject(SessionService)`, `get locale()/get timezone()` accessors,
`this.session.refresh()` in `ngOnInit`, `session.canEdit()/isAdmin()` gating, bare
date-utils imports (14): `view-runsheet`, `new-runsheet`, `edit-runsheet`, `process`,
`process-details`, `processes`, `resources`, `resources-details`, `runsheets`,
`scheduling`, `message-center`, `messages`, `shared/backups`, `profile-settings`.

Special cases (5):
- `automatic-update` — wrapper kept its real logic: GMT offset computation
  (`Intl.DateTimeFormat … timeZoneName: 'shortOffset'`) after `refresh()`.
- `eventlog` — wrapper kept its `day_names` generation (7 short weekday names from the
  session locale).
- `profile-administration` / `data-reporting` — inline `[locale, timezone, type] =
  …getGlobals()` blocks → `refresh()` + `isAdmin()` gate.
- `list-profiles` — inline two-value unpack → `refresh()`.
- `global-settings` — **form-driven preview page**: the locale/timezone *fields stay*
  (they are editable form values, not session state); only the initial snapshot comes
  from the session (`locale = session.locale(); timezone = session.timezone();`), the
  admin gate uses `isAdmin()`, and the backend subscription moved to a clearly named
  `loadBackendGlobals()` called from `ngOnInit`. `submit()` still writes the *form*
  values to localStorage, and the next `refresh()` picks them up — same UX as before.

`app.component.core.ts` (shell): dropped its `locale/timezone/fileserver_path` fields;
`ngOnInit` now does `session.refresh()` + `session.syncGlobalsFromBackend()` where
`appService.getGlobals()` used to be (after `readAccountPrivileges()` so the freshly
seeded `type` cookie value wins). `app.component.static.ts` needed no change (inherits;
its "never expire" override untouched — prompt 04 F will revisit).

Helper-only fixes (files that never called `getGlobals()` but did call service helpers):
`categories`, `step`, `child-edit-step`, `parent-step`, `view-runsheet/header`
(`@Input() locale/timezone` kept — component API, parent binds session values),
`shared/backups` (`this.service.` variant missed by the first regex — fixed manually).
`new-runsheet`'s **local** `intToBoolArray` copy deleted in favour of the shared util.

## Environment caveats discovered while gating

- **Headless Chrome required.** The machine's Wayland/XWayland display stopped accepting
  new headful Chrome windows mid-session (headful `chrome --dump-dom` hangs; headless
  works). Tests therefore run with `--browsers=ChromeHeadless`. Not a project change —
  `angular.json` is untouched; just pass the flag (or fix the display session).
- **Zombie karma servers.** Interrupted `ng test` runs left karma servers holding ports
  9876-9878 and ~1 GB RAM; Chrome then fails to launch with
  "Chrome has not captured in 60000 ms". Kill leftover `ng test` processes first
  (`ss -tlnp | grep 987`).
- `run_commands` heredocs to `/tmp` do not persist reliably here — migration scripts were
  written with the editor tool instead (`/tmp/strip_icons.py`, `/tmp/fix_specs.py`,
  `/tmp/strip_globals.py`, `/tmp/migrate_session.py`, `/tmp/migrate_session2.py`,
  `/tmp/fix_helper_calls.py`).

## Still open (clusters C–I)

C. `NotificationService` + refresh guard for the ~25 flag/timer sites.
D. Typed nav model (`NavItem`/`NavSection`, `nav.service.ts`, `page-header` lookup,
   route titles driven from the model).
E. Lazy `loadComponent` routes for the ten eager `shared/*` imports.
F. Static-demo decision (A: `core/api-client.ts` + single replacement, vs B: keep
   inheritance + `fileReplacements`) — not started; `production-static` gate re-verified
   after cluster B.
G. Typing the API surface (`: any` inventory before/after).
H. `core/trailing-slash.ts` extraction + tests.
I. `core/` + `layout/` structure, `page-header` move, dead-code cleanup.