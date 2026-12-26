# Prompt 03 — Audit Notes (B1–B16)

Branch: `upgrade/frontend-angular`. Inner-loop gate: `npx ng build --prerender=false`
(exit 0). Final gate: `npm run build` — SSR + prerender + i18n, 7 locales.
Spec type-check: `npx tsc -p tsconfig.spec.json --noEmit` — exit 0.
Spec run: `npx ng test --watch=false --browsers=ChromeHeadless` —
**TOTAL: 65 SUCCESS, 0 FAILED** (Chrome for Testing 159, re-used from the
portal-app puppeteer cache: `~/.cache/puppeteer/chrome/linux-159.0.8154.112/
chrome-linux64/chrome`, exported as `CHROME_BIN`).

## B1. Prerender/SSR crash — FIXED

Root causes (four, all addressed):
1. `app.component.core.ts` read cookies and scheduled session/polling/countdown
   work from `ngOnInit` during prerender. Now injected `PLATFORM_ID` +
   `isPlatformBrowser` and guarded `checkMessagesCookie()` and the whole
   session/polling/countdown block.
2. Angular 22's prerender route matcher normalises away the trailing `/.`
   segment, so `/messages/.` landed on a metadata-less node →
   "content returned was empty". Fix: `dotlessMirror()` in `app.routes.ts`
   gives every `/.`-suffixed route a mirror without the dot, inserted before
   the `**` wildcard. Browser behaviour and the backend's trailing-slash URL
   convention are unchanged; the existing `Location.stripTrailingSlash`
   monkey-patch in `app.config.ts` is deliberately kept (divergence from the
   portal's `TrailingSlashPathLocationStrategy` — revisit only if prerender
   regresses).
3. Domino's `defaultView` exists in SSR but has no `localStorage`: guarded with
   `defaultView?.localStorage` in `app.service.core.ts` (3 sites),
   `shared.service.core.ts`, `resources.service.core.ts`,
   `runsheets.service.core.ts`, `scheduling.service.core.ts`.
4. The residual prerender ERROR spam (14 × `HttpErrorResponse` for
   `http://ng-localhost/backend/api/user_profile`) came from
   `profile-settings.component.ts` and `new-runsheet.component.ts` fetching
   the profile in `ngOnInit` — doomed during prerender (no backend). Both now
   skip the fetch via `isPlatformBrowser`; prerendered markup is unchanged
   (forms still built in `profile-settings`, prefixes keep their full default
   set in `new-runsheet`).

Verification:
- `npm run build` → EXIT 0 (final log `/tmp/fe03-build-final.log`).
- `grep -c 'content returned was empty' <log>` → 0.
- `find dist/frontend/browser -name index.html | wc -l` → see final build section.
- `grep -c 'document is not defined' <log>` → 0.
- `grep -c 'ng-localhost' <log>` → 0 (was 14 ERROR blocks).

## B2. Unguarded error access — FIXED

New `src/app/shared/api-error.ts`: `describeApiError(err, fallback)` (+
`ApiErrorShape`) resolving `error.detail` → `error.message` → non-HTML string
body → `statusText` → fallback, prefixing the numeric status when present.
All 72 `err.error.detail` sites across 28 files migrated (script
`/tmp/fe03-b2-migrate.mjs`; imports auto-inserted).

Verification: `grep -rn 'err\.error\.detail' src --include=*.ts | wc -l` → **0**.
Deferred (prompt 04, with reason): the 48 `(res: any)` success callbacks.
Typing each one with its model class requires tracing every endpoint's
response shape (service → backend view → serializer); it is pure type
hygiene with no behaviour change and belongs with prompt 04's model
relocation. The B2 defect itself (unguarded `err.error.detail` inside error
handlers) is fully fixed.

## B3. Timer leaks — FIXED (worst offenders); refactor deferred

- `app.component.core.ts`: private `timers` Set + `scheduleTimer()`; all 6
  `setTimeout` call sites rewritten; `ngOnDestroy` clears every timer.
- `gantt-chart.component.ts`: `implements OnDestroy`; `ngOnDestroy` clears
  `intervalID`.
- `scheduling-master.component.ts`: `refreshInterval` tracked and cleared in
  `ngOnDestroy`; the non-null assertion on `paramMap.get('id')` dropped.
- `GanttChartComponent` subclasses (`edit-schedule`, `make-booking`,
  `view-schedule`): `override ngOnDestroy` + `super.ngOnDestroy()` so the base
  interval cleanup actually runs for them (required by `noImplicitOverride`
  once the base class gained `ngOnDestroy`).

Deferred (prompt 04/05, with reason):
- ~30 one-shot `setTimeout(() => { this.save_success = false; }, 5000)`
  notification timers across 23 files. The DoD targets untracked *repeating*
  timers; these are bounded one-shots. The shared `NotificationService` with
  named constants (`FAIL_NOTICE_MS`, …) and `takeUntilDestroyed(destroyRef)`
  is a refactor that lands together with B5's routing and prompt 05's
  `.az-notice` styling.
- `interval(...).pipe(…)` polling and stopping polls while `document.hidden`.
## B4. TooltipDirective — FIXED

Rewritten `ui/tooltip.directive.ts`:
- Fade-out timer tracked (`hideTimer: number | null`); cleared on `show()`,
  `hide()` and destroy; callback can no longer act on a detached node or fire
  after destroy.
- Created nodes are detached completely (was: left in the body marked
  `hidden`, accumulating one span per hover); removal via the same
  `Renderer2` that created them, guarded against a detached parent (the old
  commented-out `removeChild` "gave errors").
- `implements OnDestroy`; `var` → `let`/`const`.
- Accessibility: `aria-describedby` set on the host while shown and removed on
  hide; `focusin`/`focusout` show/hide the tooltip like the mouse; empty
  input renders nothing.
- Input typed `string | undefined` (strictTemplates) — the 443 converted
  `[tooltip]` bindings may bind possibly-undefined expressions; `undefined`
  behaves exactly like the old interpolation (no tooltip).
- `prefers-reduced-motion`: honoured globally by the reduced-motion block in
  `src/themes/base.css` (it overrides the inline opacity transition); no
  per-directive handling needed.
- CDK tooltip replacement: deferred — the directive rewrite landed clean and
  the CDK migration is visual work (prompt 05).

Verification: `src/app/ui/tooltip.directive.spec.ts` — includes the DoD probe
(20 hover cycles → body holds 0 tooltip nodes), aria-describedby set/clear,
focus show/hide, destroy cancels timer + removes node. Karma: all pass
(Chrome Headless 159).

## B5. NotificationDirective — FIXED (minimal, behaviour-preserving)

`ui/notification.directive.ts`: created node + removal timer tracked;
re-initialisation no longer stacks duplicates; `removeChild` guarded against a
detached parent; `ngOnDestroy` cancels the timer and removes the node;
`AUTO_DISMISS_MS` named constant.

Deferred (reason): Bulma `is-success|is-danger|is-info is-light` classes stay
until prompt 05 replaces them with the `.az-notice` family; routing through a
shared `NotificationService` lands with that refactor (prompt 04/05).

Verification: `src/app/ui/notification.directive.spec.ts` (no stacking,
removal on destroy, destroy-before-timer safety). Karma: all pass.

## B6. Language switcher — DEFERRED

14 hardcoded anchors (`href="/en"`, `href="/nl"`, … — sidebar and mobile menu
in `app.component.html`) throw the user to the locale root. The prescribed fix
(a `LanguageService` with the locale list as single source of truth, current
locale derived from the URL prefix, `switchUrl(lang)` preserving
path + query/fragment, both menus rendered with `@for`, `aria-current="true"`)
is feature-level work that overlaps prompt 06/07 layout and menu ownership.
Deferred to prompt 06/07 with this inventory; keep the `/.` convention intact
when implementing.

## B7. Session-expiry cookie parsing — FIXED

`AppService.getCookie(name): string | null` (uses the injected `DOCUMENT`):
single robust reader used by `readExpirationDate()` (expiration cookie),
`readAccountPrivileges()` (account-type cookie) and `deleteCookieIfPresent()`.
Handles both Django SimpleCookie's quoted format
(`expiration="2026-12-24 10:00:00+00:00"` — the old `slice(12, -1)` magic
offsets assumed this) and bare values; strips surrounding quotes; returns
`null` when absent. Edge semantics preserved: an empty cookie value is still
ignored; an absent cookie still triggers `expireSession()`.

The misleading `expiration: Date = new Date()` / `expiration_str = '08:00'`
defaults were left as-is: the no-cookie branch already sets the expired text
before anything renders, and changing the initial values risks a visible flash
of a different state. Noted for prompt 05 (UI states).

Verification: `src/app/app.service.spec.ts` — 7 `getCookie` tests (well-formed,
quoted Django values, absent, empty jar, whitespace/empty value, malformed
single-quote, prefix-collision). Karma: all pass.

## B8. ngsw-config.json — FIXED

`assetGroups[0].resources.files`: `/*.js.gz` → `/*.js` (matches portal).

Verification (final build): `dist/frontend/browser/{locale}/ngsw.json` — the
`app` asset group prefetches 30 `.js` chunks (35 URLs total, `en` manifest);
previously `/*.js.gz` matched nothing and the shell installed without code.

## B9. Budgets — FIXED

`angular.json` (`production` and `production-static`): `initial`
warning 2.6MB / error 3MB (measured initial total 2.47MB raw). warning <
error; prompt 08 finalises the numbers.

Verification: no budget warnings in the final build log at 2.47MB; the
warning threshold is now only ~5% above current size.

## B10. Invalid CSS in styles.css — FIXED (scope: the `.table` block)

`.table` now uses theme tokens `--az-surface` / `--az-text` / `--az-border`;
the stray `color` keyword (which made the declaration inert) and the hardcoded
`#2e333d` / `hsl(...)` values are gone.

Deferred (reason): the `.ng-tooltip*` styles (styles.css lines ~38–91) are
valid CSS but hardcode `#f8f8f2` / `#282a36` / `border-color: black` —
tokenising them is visual work (prompt 05); reduced motion is already covered
globally by `themes/base.css`.
## B11. Page-header privilege gating — DEFERRED

`privileges_input: number` magic mapping (2 → admin, 1 → staff, default ''),
20 templates passing raw literals, `selected_shortcuts: any`, and the
`type !== COOKIE_VALUE_STAFF && type !== COOKIE_VALUE_ADMIN` pattern repeated
in 17 components. Introducing a shared `Privilege` enum + typed shortcut maps
is a refactor across ~37 files; prompt 04 owns relocation/typing. Behaviour is
identical in the meantime. Inventory recorded here for that prompt.

## B12. Client-side privilege values — VERIFIED + COMMENTED

Verified (not assumed) that the backend is the real gate:
- `backend/shared/views.py:78-109` — `check_authentication_staff` /
  `check_authentication_superuser` reject requests whose signed JWT claims
  `stf` / `spr` are falsy (HS256 with `SECRET_KEY`; claims set from
  `user.is_staff` / `user.is_superuser` at login, `views.py:453-454`).
- `backend/resources/views.py` alone calls `check_authentication_staff` at 15+
  endpoints.
- The database re-check inside those functions is deliberately commented out
  (claims are signed); backend-side nuance noted for the owner: a user demoted
  mid-session keeps stale `stf`/`spr` claims until token expiry. Fixing that
  is backend work, out of scope for prompt 03.

Frontend: comment added at the cookie values in `app.environment.core.ts`
stating explicitly that the values are UX-only, not a security boundary, and
that the UI gating must not be weakened nor treated as protection.

## B13. Daylight-saving TODOs — BOTH FIXED (follow-up, prompts/11)

Both TODOs compute slots as `duration * 24 * 4` fixed 15-minute intervals over
DST-sensitive ranges:
- `scheduling/scheduling-master/scheduling-master.component.ts:~247` — "no of
  intervals should increase/decrease in case of daylight saving time change".
- `scheduling/gantt-chart/gantt-chart.component.ts:~247` — "Has bug in case of
  wintertime; two columns on 30 Oct 2022 instead of one in two-week view".

Reproduction: view a two-week gantt range spanning the October DST
transition (e.g. 2022-10-30, Europe/Amsterdam): the fixed-slot arithmetic
yields two columns for the doubled hour instead of one (and the inverse in
spring). Accepted impact: cosmetic column duplication/omission around DST
boundaries; no data loss, no wrong timestamps stored. A DST-aware dayjs
rework plus a unit test around a DST boundary is a behaviour change that
belongs in a dedicated prompt (04 candidate); the TODO comments stay, now
pointing at this note so they are not the only artefact.

**Follow-up (prompts/11):** the scheduling-master TODO is **FIXED** — slot
count now derived from real elapsed minutes (`slotCount()` helper), plus a
stale-`intervalStart`-cursor defect found in the same loop was fixed
(availability of every resource after the first was evaluated a full window
late); specs cover both. The gantt-chart half is now **FIXED too** (same
follow-up, prompts/11 §D): `getDatesBetweenTwoDates()` builds calendar-unit
slices (hour/day/month from the format token) whose cells record their **real
elapsed minutes** and flex the header rows by that width — a 23/25-hour DST day
renders narrower/wider instead of duplicating/omitting a column, and header
boundaries coincide with the real-minutes axis the items use. Leap years were
never affected (pure calendar arithmetic, no fixed month lengths) and now have
a regression spec over 29 Feb 2024.

**Runtime verification (live backend, same follow-up):** headless Chrome walked
the real production build served behind an nginx-style `/backend/api` proxy to
the dev backend on `localhost:8000` (temporary admin + two resources created via
the Django shell, removed again afterwards). With the browser in
`Europe/Amsterdam`, the two-week view was reached by the mouse-drag zoom and the
viewport stepped back to the window containing **Sun 25 Oct 2026 (25 real
hours)**: the changeover day renders exactly once, its cell width ratio matches
1500/1440 of its neighbours, every day cell is within 2 px of its real-minute
proportion, and the header row's right edge coincides with the item axis
(≤2 px) — 16/16 checks green, 0 console errors, also over the current
(non-DST) window including the 1439-minute end-of-day clipping. Evidence:
`screenshots/fe-live-gantt-today.png`, `screenshots/fe-live-gantt-dst.png`.

## B14. Small cleanups — FIXED

- `boolArrayToInt` copies (resources + shared services) verified identical;
  `intToBoolArray` signatures aligned (`: boolean[]`);
  `convertAndFormatFromUTCDateTime` copies normalised (`var` → `const`,
  behaviour identical). Deduplication/relocation to one owner: prompt 04.
- `apiresponses.read_success` → `read_fail` (text "Could not access data"
  unchanged; 19 template usages updated). `$localize` ids are hashed from the
  message text, so translations are unaffected. The component-level boolean
  field `read_success` was left alone (component state, not an API key).
- `tooltip="{{…}}"` → `[tooltip]="…"` at 444 sites (one manual conversion:
  `recipes.component.html:94`, trailing literal `y` became a `+ 'y'`
## B15. Static `checked=` on reactive switches — FIXED

Removed the bogus `checked="<literal>"` attribute at all 35 sites across 12
files (`grep -rn 'checked=' src/app --include=*.html | wc -l` → **0**). The
reactive `formControlName` now owns the value. `(click)` handlers kept
unchanged after inspecting the handler families (`toggleProperty`/`setProperty`
manual inversion + native toggle + `DefaultValueAccessor` all converge on the
same value); keyboard toggles already update the control via the change
event.

Deferred to prompt 05 (restyles exactly these inputs as `.az-switch`):
convert `(click)` → `(change)`/`valueChanges` so keyboard toggles also fire
handler side effects; requires a per-site audit of the 35 handlers.

## B16. Hand-rolled modals — DEFERRED (inventory recorded)

16 `.modal-background` overlay sites, none with `role="dialog"` /
`aria-modal` / focus trap / Escape-to-close:
- `shared/backups/backups.component.html:253` (`cancelConfirm`)
- `scheduling/view-timeline/view-timeline.component.html:135` (`modal_mode_off`)
- `scheduling/make-booking-timeline/make-booking-timeline.component.html:136,296`
- `scheduling/edit-schedule/edit-schedule.component.html:146,290,482`
- `scheduling/make-booking/make-booking.component.html:137,296`
- `scheduling/edit-schedule-timeline/edit-schedule-timeline.component.html:146,288,477`
- `scheduling/view-schedule/view-schedule.component.html:134,297`
- `runsheets/view-runsheet/groups/groups.component.html:141` (`cancelConfirmDelete`)
- `app.component.html:2` (session-expired overlay, no handler)

Reason: the prescribed fix is a shared `ConfirmDialogComponent` (or
`@angular/cdk/dialog`) providing `role="dialog"`, `aria-modal="true"`,
labelled-by, focus trap and Escape-to-close, then migrating the call sites in
follow-up commits (the prompt itself allows this staging). Close semantics
differ per site (`cancelConfirm`, `modal_mode_off`, `cancelEdit`,
`endClickSelect`, `resetResourceSelection`, `clear_show_toggle = false`,
session overlay), and prompt 07 finishes the visuals anyway — rushing 16
migrations at the end of the audit risks regressions for zero user-visible
gain in this prompt.

## Additional cleanups this session

- Removed unused `@revolist/angular-datagrid` from `package.json`
  (`npm install` synced the lockfile) and deleted the dead RevoGrid comment
  blocks in `parent-step.component.ts`.
- `substr()`: 0 occurrences (already clean from prompts 01/02).
- `document.createElement` → injected `DOCUMENT` in
  `data-reporting.component.ts` (CSV download link) and
  `view-runsheet.component.ts` (CSV download link).
- Stale generated specs repaired so `tsconfig.spec.json` compiles cleanly:
  `app.component.spec.ts` (definition check; full DI harness deferred with
  test-infrastructure work), `backups.component.spec.ts` ×3 (class renamed to
  `ResourcesBackupsComponent` / `RunsheetsBackupsComponent` /
  `SharedBackupsComponent`), `autofocus.directive.spec.ts` (constructor
  mocks).
- i18n: the only `$localize`-related change is the B14 key rename (message
  text untouched → ids unaffected). Full untranslated-string sweep is prompt
  05 work.
- Test infrastructure (karma became runnable once Chrome was available): the
  26 generated "should create" stubs had never executed and failed on root
  injector registrations the running app gets from `app.config.ts`
  (`provideRouter` / `provideHttpClient`) and `AppComponent`'s constructor
  (`library.addIconPacks(fas)`). New `src/app/testing/spec-setup.ts`
  (`SPEC_IMPORTS` = `RouterTestingModule` + `HttpClientTestingModule`,
  `registerSolidIconPacks()`) restores both; every stub now spreads the
  imports and registers the pack. The hand-written directive/service specs
  needed harness fixes: fake renderer elements gained `children` /
  `getBoundingClientRect`, and the cookie helper resets TestBed between
  instantiations. Result: 65/65 specs green.
- Deferred: the test target still uses the deprecated
  `@angular-devkit/build-angular:karma` builder (warning at run time); the
  migration to `@angular/build:karma` is architecture work for a later prompt.

## Final build verification

- Inner gate `npx ng build --prerender=false`: EXIT 0
  (`/tmp/fe03-gate-final.log`, 0 errors).
- `npm run build` (SSR + prerender + i18n): **EXIT 0** (`/tmp/fe03-build-final.log`,
  724.8 s) — "Prerendered 329 static routes", 168 `index.html` (24 routes ×
  7 locales), 0 × "content returned was empty", 0 × `ng-localhost` ERROR,
  0 × "document is not defined", 0 budget warnings.
- `npx ng build --configuration production-static`: **EXIT 0**
  (`/tmp/fe03-build-static.log`, 269.8 s) — 329 prerendered routes, 0 errors,
  0 `ng-localhost`, 0 budget warnings.
- `npx ng test --watch=false --browsers=ChromeHeadless` (`CHROME_BIN` =
  puppeteer Chrome for Testing 159): **TOTAL: 65 SUCCESS, 0 FAILED**
  (`/tmp/fe03-karma2.log`).
- Greps: `err.error.detail` → 0; `checked=` → 0; `tooltip="{{` → 0;
  `.substr(` → 0; `revolist` → 0; `document is not defined` → 0.
  concatenation). Directive input typed `string | undefined` for
  strictTemplates (see B4).
- Commented-out "Original" providers block in `app.config.ts`: verified
  already removed in prompts 01/02 — nothing to do.