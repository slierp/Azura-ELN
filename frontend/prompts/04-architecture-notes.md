# Prompt 04 — Architecture Notes (clusters A + B + H + E + D executed)

Branch: `upgrade/frontend-angular`. Inner-loop gate: `npx ng build --prerender=false`
(exit 0). Final gate: `npm run build` — SSR + prerender (329 routes, 7 locales) + i18n,
exit 0, zero `content returned was empty` / `ng-localhost` / `document is not defined`
hits (re-verified after E: 722 s, 329 routes). Static-demo gate: `npx ng build
--configuration production-static` — exit 0 (329 routes prerendered). Spec type-check:
`npx tsc -p tsconfig.spec.json --noEmit` — exit 0. Spec run:
`CHROME_BIN=… npx ng test --browsers=ChromeHeadless` — **TOTAL: 106 SUCCESS, 0 FAILED**
(65 before this prompt; +10 date-utils, +7 session.service, +16 trailing-slash, +8 nav.service).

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

## H. Trailing-slash patch extracted — DONE (commit `12ea2283`)

- `src/app/core/trailing-slash.ts`:
  - `azuraStripTrailingSlash(url: string): string` — the pure function that was an
    anonymous arrow inside `app.config.ts`'s `LocationConfiguration`; behaviour frozen
    byte-for-byte (including its quirks: only `/`-terminated URLs are rewritten, `//`
    survives, query strings are untouched, the result keeps no trailing slash).
  - `installTrailingSlashPatch(): () => void` — idempotent installer that swaps
    `Location.prototype.stripTrailingSlash` and returns a restore function.
    `app.config.ts` now calls it through `withLocationOptions`-adjacent bootstrap code
    (one line instead of an inline monkey-patch).
- `src/app/core/trailing-slash.spec.ts` — 16 specs pinning the behaviours/quirks above
  (empty string, no slash, multiple slashes, `/.` legacy suffix, URLs with query/hash,
  idempotence of install/restore).
- **Out of scope (documented in the file):** Angular 22 ships
  `TrailingSlashPathLocationStrategy`, and the sibling `portal/` app already replaced the
  patch with it (`portal/src/app/core/url.ts`). Migrating this app is a prompt-05+
  decision because it changes how `routerLink="/."`-style legacy URLs resolve.
- Public URLs unchanged: no route, link or redirect was touched.

## E. Lazy routes — DONE (commit `393ffd73`)

- `src/app/app.routes.ts`: the ten eager `shared/*` component imports (main,
  profile-settings, list-profiles, profile-administration, global-settings, user-guide ×2,
  data-reporting, shared backups, messages) plus the `**` wildcard converted to
  `loadComponent()`, matching the already-lazy facilities/experiments/schedules routes.
  Every path (incl. the legacy `/.` suffixes), title and route order unchanged;
  `dotlessMirror` logic untouched; verified no other module referenced those component
  classes (so no circular-import risk).
- **Bundle effect:** initial total **1.53 MB → 1.26 MB** raw (230.58 → **177.84 kB**
  estimated transfer); **33 lazy chunks** (page components + the icon pack chunk).
- Gates: `ng build --prerender=false` EXIT 0; full `npm run build` (SSR + prerender,
  **329 routes**, 722 s) EXIT 0 with zero prerender errors — the lazy-routes + prerender
  combination was the risk and it is clean; `tsc tsconfig.spec --noEmit` EXIT 0;
  `ng test --browsers=ChromeHeadless` 98/98.

## D. Typed nav model — DONE

- `src/app/core/nav.service.ts`:
  - `NavItem { key, path, icon, label, privilege? }` / `NavSection { key, icon, label, items }`.
  - `NAV_SECTIONS` — the five sidebar sections **derived** (not re-declared) from
    `app.sections.ts` + the five `*_shortcuts` maps, in menu order; `OTHER_NAV_ITEMS`
    from `other_shortcuts` (the 'other' bucket `page-header` uses but the sidebar omits).
  - `NavService` (`providedIn: 'root'`) with `sections`, `otherItems`, `navSection(key)`
    and `lookup(section, key)`.
- `page-header.component.ts` now injects `NavService` and calls `lookup()` — its private
  **third copy** of the section→shortcut mapping (`getShortcutsForSection` + six private
  fields + `any selected_shortcuts`) is gone. `selected_shortcuts: any` no longer exists.
- Source data typed (cluster-G head start, zero runtime change):
  `app.shortcuts.ts` exports `NavShortcut = [path, icon, label]` and every map is
  `Record<LiteralKeyUnion, NavShortcut>`; `app.sections.ts` exports
  `NavSectionFields = [icon, label]` and `Record<SectionKey, NavSectionFields>`.
  **Literal-key unions, not `Record<string, …>`**: `noPropertyAccessFromIndexSignature`
  is on in `tsconfig.json`, and templates dot-access `sections.experiments` /
  `other_shortcuts.messages[0]` (TS4111 otherwise — caught by the `production-static`
  gate; the default-configuration build does not surface it). Template consumers
  (`app.component.core.ts`, `main.component.ts`) get precise types for free.
- `src/app/core/nav.service.spec.ts` — 8 specs: section order/icon/label derivation,
  per-item derivation (keys, order, fields), `/.` suffix preservation, 'other' bucket,
  lookup hits, null for unknown section/key/empty strings, items are copies (source maps
  immutable), `navSection()` behaviour.
- **Deliberate non-changes (documented):**
  - *Sidebar markup untouched.* Desktop and mobile sidebars already consume the single
    source data (`sections` + maps); they diverge cosmetically (mobile hardcodes
    `calendar-day`/`toolbox`/`envelope` icons vs the model's `calendar-days`/`gears`/
    `message`). Unifying would be a **visual** change, which prompt 04 forbids; prompt 06
    builds `SideNavComponent`/`MobileNavDrawerComponent` on top of `NAV_SECTIONS` instead.
  - *Route titles NOT driven from the model.* The prompt's premise that route titles
    "re-declare the same strings" does not hold: route "Categories & recipes" ≠ nav
    "Categories", "New experiment sheet" ≠ "New sheet", "Schedule" ≠ "Live schedule",
    "Automation" ≠ "Updates", and `timeline` has no shortcut at all. Wiring titles to the
    model would change visible titles **and** `$localize` keys — left for an explicitly
    approved change. Rationale is recorded in `nav.service.ts`'s doc comment.
- Behaviour check: every `page_section`/`page_component` pair assigned in the 20+ pages
  was cross-referenced against the map keys — all resolve; unknown pairs now fall back to
  the `spinner`/empty defaults instead of throwing (`undefined[1]`) as the old code did.
- Gates: `tsc tsconfig.spec --noEmit` EXIT 0; `ng build --prerender=false` EXIT 0;
  `ng build --configuration production-static` EXIT 0 (329 routes, 269 s);
  `ng test --browsers=ChromeHeadless` **106/106**.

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

## Still open (clusters C, F, G, I)

C. `NotificationService` + refresh guard for the ~25 flag/timer sites. Scoped but not
   started: 31 components carry `read_success`/`save_success`/`save_fail`/`saving`/
   `enable_refresh`, ~30 templates use `appNotification`, 221 `setTimeout` sites, 21 files
   with `read_success`, 9 with `enable_refresh`. `ui/notification.directive.ts` has the
   AUTO_DISMISS_MS=5000 pattern to port. Largest remaining cluster.
F. Static-demo decision (A: `core/api-client.ts` + single replacement, vs B: keep
   inheritance + `fileReplacements`) — not started; `production-static` gate re-verified
   after clusters E + D.
G. Typing the API surface (`: any` inventory before/after). Head start taken by cluster D
   (nav data + `page-header` are now typed); the service/API layer is untouched.
I. `core/` + `layout/` structure, `page-header` move, dead-code cleanup.