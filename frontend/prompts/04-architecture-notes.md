# Prompt 04 — Architecture Notes (clusters A–I executed; NgClass conversion + G/F follow-ups open)

Branch: `upgrade/frontend-angular`. Inner-loop gate: `npx ng build --prerender=false`
(exit 0). Final gate: `npm run build` — SSR + prerender (329 routes, 7 locales) + i18n,
exit 0, zero `content returned was empty` / `ng-localhost` / `document is not defined`
hits (re-verified after E: 722 s, 329 routes; re-verified after C: 372 s, 329 routes).
Static-demo gate: `npx ng build --configuration production-static` — exit 0 (329 routes
prerendered; re-verified after C: 271 s). Spec type-check:
`npx tsc -p tsconfig.spec.json --noEmit` — exit 0. Spec run:
`CHROME_BIN=… npx ng test --browsers=ChromeHeadless` — **TOTAL: 117 SUCCESS, 0 FAILED**
(65 before this prompt; +10 date-utils, +7 session.service, +16 trailing-slash, +8 nav.service,
+11 net from cluster C's spec changes incl. the removed directive spec).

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

## F. Static demo — IMPLEMENTED: Option A (`ApiClient` + `StaticApi`, 2026-12-24)

**Supersedes the Option B decision below** (user decision 2026-12-24): the static demo now
composes an `ApiClient` abstraction instead of swapping fixture subclasses via
`fileReplacements`. What was built:

- **`src/app/core/api-client.ts`** — `ApiClient` interface (`baseUrl` + typed
  `get/post/put/delete`, `T = Object` defaults so un-annotated calls keep inferring
  `Observable<Object>`), `HttpApiClient` (the one and only `HttpClient` user;
  `withCredentials`, base URL via the shared `computeBackendUrl(doc)` rule), and the
  `API_CLIENT` injection token whose root factory defaults to `HttpApiClient` (bare
  TestBeds keep working without app config). `AppServiceCore.logout()` composes the
  client too — no cycle, because `HttpApiClient` injects neither `AppService` nor any
  service.
- **All five service cores + `SessionService` compose `ApiClient`** (83 call
  sites): `this.http.X(url, body, requestOptions)` → `this.api.X(path, body)`. The
  per-service `djangoURL`/`django_url`/`requestOptions` fields are gone; no component
  injected `HttpClient`, and nothing outside the cores used the URL fields, so the
  conversion is confined to the service layer.
- **`src/app/core/static/static-api.ts` + `static-fixtures.ts`** — `StaticApi` serves the
  canned fixtures (same 300 ms `setTimeout` delay as the old `staticResponse`), routed by
  `(method, path)`; unmatched routes **throw** instead of silently answering. The fixture
  data was moved **verbatim** out of the deleted subclasses, quirks and all: the
  `generateProcessRrcipes` category switch, `formData[-1]` being `undefined` in JS (so
  `edit-processrecipes` always answered `{}`), `addItem`/`addNote` echoing form fields,
  `editHeader`/`editStep` mutating shared fixture state, `/get-schedule-data` rebuilding
  today's dates per call, templated backup URLs (`/get-${type}-backup-status`), and
  `get-utilization-data` emitting a 1-element array containing the CSV string.
- **`app.config.static.ts`** replaces `app.config.ts` via one `fileReplacements` entry and
  provides `{ provide: API_CLIENT, useClass: StaticApi }`. The `app.environment`
  replacement stays (the `STATIC` flag). Seven replacements → two.
- **Deleted:** `app.service.static.ts`, `app.component.static.ts` (its no-op
  `readExpirationDate()` became an `environment.STATIC` guard in the core), and the four
  `*.service.static.ts` fixture subclasses (~580 lines). `downloadExternalBackup` got the
  matching `STATIC` guard (the old subclass never opened a tab).
- **Drive-by fix (surfaced by verification):** `NavService.lookup()` handed out shared
  `NAV_SECTIONS` items, so `nav.service.spec`'s mutation test corrupted the module
  singleton whenever karma's randomized order ran it first. `lookup()` now returns a
  shallow copy — the spec's stated invariant ("items are copies") is now actually true.

Verification: `tsc` app + spec EXIT 0; 106/106 tests green (two consecutive runs);
`development-static` and `development` builds clean (see commit).

### Original Option B decision (kept for history)

**Decision: B**, for this prompt. Rationale recorded per the DoD:

- **Option A's real cost is the `StaticApi` fidelity work, not the plumbing.** The four
  `*.service.static.ts` subclasses (~580 lines) do not just return fixtures: they carry
  per-endpoint logic — recipe fixtures keyed by category UUID
  (`generateProcessRrcipes` switch), a `staticResponse200` for `delete-processrecipe`,
  `Object.values`-shaped group responses. A `StaticApi` must reproduce every one of those
  behaviours endpoint-by-endpoint, or the demo silently changes.
- **Prerender safety is the hard constraint.** `production-static` prerenders 329 routes;
  every page's `ngOnInit` fires service calls during prerender. The current fixtures answer
  synchronously (300 ms `setTimeout` observable) — no HTTP. A `StaticApi` that fetches
  `src/assets/static/*.json` over HTTP would hit the `ng-localhost`/empty-content class of
  prerender failures prompt 03 had to guard against; dynamic-`import()` fixtures work in
  Node but are chunks, not cacheable assets, deviating from the prompt's stated mechanism.
  Either variant needs a dedicated prerender-verification pass — too risky to bundle into
  this prompt alongside C/G/I.
- **B unblocks G's typing at zero runtime risk** (see G below) — but only after a
  correction G surfaced: parameter bivariance alone is not enough. Return types are
  covariant, so the fixture subclasses' inferred `Observable<Object>` overrides are
  *not* assignable to the typed bases' `Observable<Model[]>` signatures — the first
  post-G `production-static` run failed with 91 errors (`tsc` app/spec never see the
  static files; `fileReplacements` only swaps them in during the static build). Fixed
  inside G (generic `staticResponse<T = Object>` + typed overrides, see G section);
  the fixtures still emit identical payloads at runtime.

**Option A design sketch (for the follow-up prompt that should own it):**
`src/app/core/api-client.ts` (`ApiClient` interface + `HttpApiClient`: `withCredentials`,
base URL from `AppService`, typed `get/post/put/delete`); services compose `ApiClient`
instead of `HttpClient` (82 call sites); `app.config.static.ts` provides a `StaticApi`
backed by **dynamically imported** fixture modules (prerender-safe, hashed chunks) moved
out of the service classes into `src/assets/static/*.json`; seven `fileReplacements`
collapse to `app.config.ts → app.config.static.ts` (+ the `app.environment` replacement
for the `STATIC` flag, and `app.component.static.ts`'s empty `readExpirationDate()`
override replaced by a `SessionService` flag). Acceptance: `production-static` prerender
clean **and** a manual click-through of the demo (fixture fidelity is not type-checkable).

`production-static` gate re-verified after E + D (329 routes, 269 s). The post-G run
initially **failed** (91 errors — untyped fixture overrides vs the typed bases, see G);
after the static-subclass typing fix it is green again (329 routes, 269 s).

## G. Typing the API surface — DONE (this commit)

**Counts (same metric before/after: `grep -rc ': any' src/app --include=*.ts`, summed):**
**277 → 183 (−94, −33.9 %)**. The diff removes 96 `: any` lines and re-adds 4 (the
emitter params noted below). `@ts-ignore`/`@ts-expect-error`/`@ts-nocheck` in `src/app`:
**0** (DoD). `tsc tsconfig.app --noEmit` EXIT 0, `tsc tsconfig.spec --noEmit` EXIT 0.

### Typed (the API surface, per the prompt's scope)

- **New `src/app/core/api-types.ts`** — `FormPayload = Record<string, unknown>`: the
  honest type for reactive-form `getRawValue()` dicts, replacing ~40 `formData: any`
  parameters across the four service cores.
- **`resources.service.core.ts` — fully typed (16 → 0):** every method has a real return
  type verified against the Django views (`backend/resources/views.py`): all CRUD endpoints
  return the refreshed full list (`CreateToolView` re-serialises `Tool.objects…many=True`
  after save; same pattern for sampletypes/categories/recipes/operators/qualifications);
  `delete-processrecipe` returns an empty 200 → `Observable<void>`;
  `get-active-resources` → new **`ActiveResources`** model
  (`resources/models/active-resources.model.ts`). `edit*` methods take `FormPayload[]`
  (callers push per-form `getRawValue()` dicts).
- **`shared.service.core.ts` (11 → 0):** `getUserProfile`/`editUserProfile`/
  `editProfilePicture`/`deleteProfilePicture` → `UserProfile`; `getAllProfiles`/
  `getAllActiveProfiles`/`editProfile`/`deleteProfile` → `Profile[]`; `getMessages`/
  `deleteMessage` → `Message[]`; `editGlobals` → `Globals`; `getUtilizationReport` →
  `string` (the backend answers CSV — data-reporting wraps it in a Blob); backup methods →
  new **`BackupState`/`BackupStatus`** models (`shared/models/backup.model.ts`);
  `uploadExternalBackup` takes `FormData`; unverified-response methods → `Observable<unknown>`
  (never `any`).
- **`scheduling.service.core.ts` (11 → 2):** nine form-dict params → `FormPayload`;
  `getRecurringUpdate` → `Observable<RecurringAutomaticUpdate>` (the automatic-update
  component reads exactly the model's five fields). The two remaining `any` are the
  `itemsChange`/`viewportChange` emitter parameters — their `EventEmitter<string>` types
  are pre-existing lies; retyping them is a view-model change, out of G's scope.
- **`runsheets.service.core.ts` (15 → 3):** thirteen form-dict params → `FormPayload`;
  `deleteGroup` takes the group **id** (`number`) — callers pass `groups[index].id`;
  `moveStep` takes `[stepId, moveBy]` (a positional tuple, not a dict);
  `getUserProfile` → `Observable<UserProfile>`. Remaining: the two emitter params
  (`groupsChange`/`stepsChange`), same situation as scheduling.
- **Component sweep:** **37 `(res: any)` annotations removed** wherever the typed service
  response flows into a matching field (all resources components; messages,
  profile-settings, profile-administration, list-profiles, data-reporting, backups,
  automatic-update, new-runsheet); **51 form-dict parameters typed** across cores +
  component method signatures (`addToolFormSubmitExec(FormPayload)`,
  `editToolFormsSubmitExec(FormPayload[])`); qualifications' five
  `get-active-resources` fields `_categories/_recipes/_tools/_operators/_qualifications`
  typed `Category[]/Recipe[]/Tool[]/Operator[]/Qualification[]`; `profile-settings`'
  `handleSave` widened `Observable<Object>` → `Observable<unknown>`.

### Latent bugs the typing surfaced (behaviour preserved, documented in code)

- `sharedService.deleteProfile(...)` callers pass the **whole profile object**, not the
  `index: number` its signature claimed — the old parameter only compiled because
  `profiles` was `any[]`. Parameter renamed `profile: Profile` with a comment; runtime
  body unchanged.
- `restoreBackup(backup_type, internal)` callers pass a **boolean**, not a form dict —
  parameter renamed `restore_internal: boolean`.
- `Message` model lacked `new_message` (accessed by the shell's unread-flag poll) and the
  received-row fields `id/from_user/date` (messages.component kept a private duplicate
  interface) — model extended; the local interface is now redundant but untouched.
- **Known contract drift (not fixed here):** backend ids are UUID strings while the
  frontend models declare `id: number` (fixtures confirm: `"id":"45c884f8-…"`). Models are
  the prompt-mandated DTO contract, so endpoints are typed against them; the id-type
  mismatch is pre-existing and runtime-neutral (components never arithmetic on ids).
  A follow-up prompt should align the models (or the backend) deliberately.

### Static demo subclasses — typed for the `production-static` graph

The static build swaps the four façades for `*.service.static.ts` via `fileReplacements`,
so the fixture subclasses must satisfy the typed base signatures — and neither `tsc`
project sees those files (no import path outside the static build), so only the static
gate catches them. The first post-G static run failed with **91 errors**: TS2416
(override incompatibility) plus TS2339/TS2696/TS2322 where components read fields off
the inferred `Observable<Object>` (qualifications' `res.categories`, automatic-update's
`res.update_time`, backups' `res.internal.last_update`, data-reporting's
`new Blob([res])`, profile-settings' `this.profile = res`, …). Fix — runtime unchanged:

- `staticResponse<T = Object>(response: object): Observable<T>` and
  `staticResponse200<T = Object>()` — generic, with a single internal `response as T`
  cast so fixtures need not match the DTO models (they carry UUID-string ids the models
  declare as `number`). Unannotated overrides keep inferring `T = Object` exactly as
  before; annotated ones infer `T` from the declared return type.
- Explicit return types matching the base on every incompatible override: **shared 17**
  (profile/message/backup/utilization/globals), **resources 23** (all CRUD lists;
  `deleteProcessRecipe → Observable<void>`), **scheduling 1**
  (`getRecurringUpdate → Observable<RecurringAutomaticUpdate>`), **runsheets 1**
  (`getUserProfile → Observable<UserProfile>`). `deleteProfile(index: number)` aligned
  to the base's `deleteProfile(profile: Profile)` — the demo ignores the argument, as
  it always did.
- Gate after fix: `production-static` EXIT 0, **329 routes prerendered**, 269 s. The
  default build/test graphs do not include the static files (façades extend the cores
  only), so their earlier green runs remain valid for this state.

### Remaining 183 `: any` — inventory & why they stay

- **49 in the four `*.service.static.ts` demo subclasses** — demo-only code that Option A
  deletes outright; typing their fixture-reading bodies (`formData.category_id` etc.)
  would need casts the DoD forbids. Falls out with the F follow-up.
- **~115 in components** — overwhelmingly **view models**, not the API surface: tree/grid
  structures (`grid_rows`, `branches_selection`, `makeHieratchyTree(Map<number, any[]>)`),
  form registries, `custom_settings_list`, scheduling `res.headers/res.priority_list/
  res.items` payloads whose shapes have no models yet (`ScheduleCreationSettings`,
  schedule-data DTOs), and the **10 leftover `(res: any)`** subscribe handlers in
  scheduling/runsheets components whose endpoints are still untyped (see G follow-ups).
  Typing these properly means designing view-model interfaces — prompt 06 territory
  (SideNav/layout) or a dedicated typing pass after F.
- **19 in spec files** (tooltip/notification directive specs mock with `any`).

## C. One CRUD feedback/refresh spine — DONE

**Decision:** port the directive's `AUTO_DISMISS_MS = 5000` verbatim into the service so
the visible UX timing is unchanged; keep `saving`/`executing` as spinner-only booleans.

### New / changed core pieces

- `src/app/core/notification.service.ts` (`providedIn: 'root'`): `success(msg)` /
  `fail(msg)` / `info(msg)` (+ optional `durationMs`), a reactive `notifications` signal
  (capped at `MAX_VISIBLE = 3`), `dismiss(id)` / `clear()`. Destroy-safe: every
  auto-dismiss timer is tracked in a `Map` and cleared on dismiss, on overflow-push, and
  in `ngOnDestroy` — no timer survives the service. `notification.service.spec.ts` covers
  push/cap/dismiss/clear/timer-cleanup.
- `src/app/core/refresh-guard.service.ts`: `cooledDown` signal + `run<T>(obs$)`
  (re-entry suppression → returns `EMPTY` while in flight or cooling) + `lock(ms)` for the
  initial page-load debounce. **Not** a root singleton — each page with a refresh button
  lists it in `providers` so the cooldown is isolated per page (matches the old per-component
  `enable_refresh` field). `refresh-guard.service.spec.ts` covers cooldown/run/lock.
- `src/app/ui/notification-feed.component.{ts,html,css}`: the single shell-level renderer,
  placed in `app.component.html`; applies Bulma `notification is-{success,danger,info}
  is-light` so the look matches pre-migration. (Prompt 06 owns final styling.)

### Deleted

- `src/app/ui/notification.directive.ts` + `notification.directive.spec.ts` — the
  `[appNotification]` directive is fully orphaned (no template references it). Its
  `AUTO_DISMISS_MS` pattern lives on in the service.

### Migrated components

`read_success | save_success | save_fail | clear_* | update_* | create_* | stop_* |
enable_refresh | error` flags + their hand-rolled `setTimeout` resets removed everywhere;
components now call `notify.success/fail(...)` (message text preserved, including the
historical label quirks: stop failures render under `update_fail`/`create_fail`, and
`make-booking.setError()` keeps the `save_fail:` prefix). `saving`/`executing` kept only
where they drive a button spinner.

- **27 components** inject `NotificationService` (resources ×6, runsheets ×8,
  scheduling ×6, shared ×6, + the feed).
- **11 components** provide `RefreshGuardService` (operators, categories, recipes,
  qualifications, samples, tools, view-runsheet, scheduling-master, timeline-master,
  messages, profile-administration).
- Inheritance chains handled at the base: `GanttChartComponent` lost its
  `save_success/save_fail/error` fields (kept `saving`); `EditScheduleComponent` /
  `MakeBookingComponent` (and their `*-timeline` subclasses) inject the service and drop
  the directive import.

### Result / gates

- DoD greps: `appNotification` in HTML → **0**; flag-field declarations
  (`read_success:` etc.) → **0**; `this.<flag>` accesses → **0**;
  `enable_refresh`/`dorefresh` → **0**; `err.error.detail` → **0**.
- `setTimeout` sites in `src/app`: 238 → **140** (the remainder are unrelated UI delays —
  form self-interference patches, debounce guards, mouse-overflow timers — not CRUD
  feedback timers).
- Inline `notification is-danger` divs that remain are all **form-control validation**
  messages (`control?.invalid && (dirty||touched)`) or static enum text — field-level UX,
  correctly out of C's scope.
- `tsc tsconfig.app --noEmit` EXIT 0; `ng test` **117/117** (was 106; +15 service specs,
  −4 directive specs = +11 net); `ng build` EXIT 0 (329 routes, 372 s);
  `ng build --configuration production-static` EXIT 0 (329 routes, 271 s).

## I. Small structural hygiene — DONE (NgClass conversion deferred)

**Naming convention (new code):** adopt **snake_case** for component/data fields and
template-bound state, matching the dominant existing style (enum field objects;
`view_mode`, `hide_inactive`, `week_days_checkboxes`, `schedule_shortcuts`). Angular
decorators/metadata (`templateUrl`, `changeDetection`) and purely-local helpers stay
camelCase per Angular idiom. **No mass-rename** — existing mixed usage is left as-is; the
convention guides new code only.

- **`page-header` → `layout/`:** `git mv src/app/shared/page-header
  src/app/layout/page-header` (history preserved). 23 importers rewritten: 13 feature
  files (`../../shared/page-header/…`) and 10 shared-sibling files (`../page-header/…`)
  now resolve to `../../layout/page-header/…`. `nav.service.ts` mentions page-header only
  in comments — untouched. `core/` already houses the services; `layout/` now owns the
  shell header, so `shared/` is no longer the catch-all. tsc app+spec EXIT 0.
- **Unused imports removed** (surfaced by a temporary `--noUnusedLocals` sweep; the flag
  is intentionally NOT enabled project-wide): `step.component` (OnInit/Input/OnDestroy/
  FormGroup — orphaned by the cluster-C step refactor), `make-booking` (ElementRef/
  ViewChild), `view-schedule` (ElementRef/ViewChild). tsc app+spec EXIT 0 after removal.
- **Dead code:** the commented "Original" provider block from earlier hygiene notes is
  already gone — `app.config.ts` is clean and no commented provider block exists anywhere
  in `src/app`. The remaining `--noUnusedLocals` hits are 6 **DI properties**
  (`app.component`'s `_appService/__doc/_sharedService`, forwarded to `super()`;
  `qualifications.formBuilder`; `messages._doc`) and one unused local (`edit-schedule`'s
  `resource`). These are not imports and several are intentional DI pass-through, so they
  are left in place; a dedicated `noUnusedLocals` pass is a better follow-up than
  speculative removal.
- **NgClass → [class.x]: DEFERRED.** 144 `[ngClass]` bindings across 24 components. The
  dominant trivial pattern (`cond ? 'is-x' : ''` → `[class.is-x]="cond"`) is semantically
  identical, but a wrong class name in a `[class.x]` binding is a styling regression that
  neither `tsc` nor the test suite catches. Converting 144 bindings is high-churn,
  marginal-value, regression-untestable work; the prompt's "where trivial" gives latitude
  to defer it to a focused, reviewed pass rather than rush it here. The 24 `NgClass`
  imports are NOT unused (templates rely on them).

## Still open (NgClass conversion + G/F follow-ups)

I follow-up: the deferred `NgClass` → `[class.x]` conversion (144 bindings / 24
components). The trivial `cond ? 'x' : ''` cases are semantically identical, but styling
regressions are not test-caught — do it as a focused, reviewed pass.
G follow-ups (post-F): type the scheduling `get-schedule-creation-settings` /
   `get-schedule-data` / runsheets `get-headers` / `get-runsheet-data` response models;
   retype the four emitter params; retire the redundant local `Message` interface;
   resolve the UUID-vs-`number` id drift.
F follow-up: Option A is implemented (see above); the remaining item is a manual demo
   click-through to confirm fixture fidelity, which is not type-checkable.