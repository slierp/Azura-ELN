# Prompt 12 notes — live-backend e2e, first execution log

Companion to `prompts/12-live-backend-e2e.md`. Everything below was measured
on 2026-12-26 against the throwaway stack (`e2e:up` → `e2e:live` → `e2e:down`),
node v26.13.1 (`.nenv`), Chrome-for-Testing 159, Django 6.1.4, PostgreSQL on
192.168.2.25.

## 1. Harness bugs found by the first live run (and fixed)

1. **The :8000→:8011 bridge was dead.** `Runner.attachPage()` registered a
   `request` handler calling `req.continue()` but never called
   `page.setRequestInterception(true)` — with interception off, every
   `continue()` rejects, and the `.catch(() => {})` swallowed it. Symptom:
   the app shell rendered on all 26 routes but **zero** `/api/` requests ever
   reached the backend (`e2e/.tmp/api.log` showed only healthz + logins), so
   every fixture-visibility check failed. Fix: `attachPage` is now `async`
   and awaits `setRequestInterception(true)` before registering the handler;
   the call site awaits it. Comment in `framework.mjs` marks the trap.
2. **quick-jump typed into the wrong input.** Home has TWO `.input` boxes:
   the text *search* (first in DOM, navigates to `/experiments/sheets/<q>/.`)
   and the numeric *goto/code* box (`formcontrolname="code"`,
   `gotoFormSubmit()` → `/experiments/sheet/<code>/.`). The suite selected
   `input.input` (the search box) and timed out. Fix: select
   `input[formcontrolname="code"]`.
3. **global-settings raced its skeleton.** The form sits behind
   `@if(api_response && form)`; a skeleton table renders first. Waiting only
   for the `app-global-settings` host let the control-count check run against
   an empty form. Fix: conditional `waitForSelector('app-global-settings select')`
   before counting — no fixed sleeps.
4. **`wash` is not a top-level category.** fixtures.json gives `wash`
   `parent_id = analysis`, and the categories table renders top-level
   branches only (`branches_selection`; children appear after the row's
   folder button runs `subCategoriesView()`). The fixture check now expects
   the two roots, and a dedicated check clicks analysis' folder button and
   waits for `wash` — nested-fixture coverage without changing app behaviour.
5. **Unattributable console noise.** "Failed to load resource: … 404" carries
   no URL in the text. `attachPage` now appends `m.location().url` to such
   messages, which made the one real 404 identifiable: Chrome requests
   `/favicon.ico` on the **login origin** (`:8011/healthz`, opened by
   `loginAs`) and the bare Django backend 404s it. Allow-listed precisely
   (`^Failed to load resource.*\/favicon\.ico$`); the app origin serves
   `favicon.ico` + `/assets/favicon-*.png`, so any other failed resource
6. **`psqlQuery` never passed `-d`.** psql then connects to the database named
   after the *user* (`postgres`), which has no app tables — every `dbCount`
   died with `relation "resources_tool" does not exist`. The doctor missed it
   because it only runs `select 1`. Fix: `psqlQuery` passes `-d dbConfig.NAME`.
   The fix landed mid-run, so the DB-double-verified suites were re-run.
7. **Gantt helpers assumed a nonexistent `day.grows`.** `dstCellVisible`
   re-parses `flexGrow` from the element instead; `dayRow()`'s guard was
   relaxed to `>=1` cell — the default gantt window is a **single day** (one
   1440-min cell), not one cell per day.
8. **`app-make-booking` is not on `/schedules/create-schedule/.`** — that
   route renders `app-create-schedule`. The booking/edit grids live inside
   `scheduling-master` behind `view_mode`, driven by the `:id` deep links
   `/schedules/schedule/add/.` and `/schedules/schedule/edit/.`
   (`handleNavigation()` → `toggleTab(id)`; each load is fresh schedule data).
   `write:scheduling` and `dialogs` crashed waiting for the selector.
9. **`page.setViewportSize` is Playwright's API** — puppeteer's is
   `setViewport`; the responsive suite crashed on its first viewport switch.
10. **The global 45 s check-timeout killed the countdown proof** — the chip
    label has minute granularity (30 s tick), so a decrement can take ~90 s.
    `check()` gained a per-check `timeoutMs`; the session countdown check runs
    with 130 s.
11. **FEUB's login "200" was a lie — fail-closed 2FA.** Migration 0002
    creates `Globals(pk=1)` with `enforce_2fa=True` (deliberate, safe default),
    so `LoginView` answers every non-superuser login with the 2FA handoff:
    HTTP 200 but **no session cookies** — every plain-user API call 401'd and
    the equipment read check failed. Two fixes: `seed.py` step 5 flips
    `enforce_2fa=false` for the throwaway DB (the 2FA-off deployment shape the
    suites assume), and `loginAs` now proves the `expiration` cookie exists —
    a 200 without a session throws with a named diagnosis instead of poisoning
    every later check.
12. **The i18n suite's dev premise was wrong.** `ng serve` here is the
    **Vite**-based dev server: one bundle (source locale `en`) for every path —
    `/nl/` and `/de/` render English labels and locale-prefixed deep routes
    never match the router (probe: `/nl/facilities/materials/.` renders the
    shell without `app-samples`). `localize` is a build-time feature. The
    suite was rebuilt around what dev can prove (catalog targets, the seven
    menu entries, `switchUrl` hrefs incl. deep-route preservation, one real
    navigation, `{{`-leak sanity); the translated rendering (`Apparatuur`) is
    asserted by `prod-sweep.mjs` against the localized build.
13. **Allow-list entries are now suite-scoped.** The session suite's
    deliberate expired/cookieless probes legitimately produce `get-globals`
    401s + `ERROR [object HttpErrorResponse]`; three `expected-noise.mjs`
    entries carry `suites: ['session']` so the same noise from any other
    suite still fails hygiene.
14. **The delete click hit cancel (footer button index).** The edit-schedule
    card footer renders `[0]=save, [1]=cancel, [2]=delete` when idle
    (`edit-schedule.component.html:534-561`); the suite clicked `buttons[1]`
    (= cancel), so no delete request was ever issued. Fix: locate the visible
    card (non-zero rect **and** a `stop` input — hidden CDK-overlay copies also
    carry `.modal-card`) and click the button carrying `svg[data-icon="trash"]`,
    falling back to index 2; assert it is not `disabled`. Closure waits key off
    `input[formcontrolname="stop"]` disappearing, not `.modal-card`.
15. **`formatDateTimeInput`'s 300 ms deferred patch raced the save.**
    `scheduling.service.core.ts:112-131` defers a 300 ms `patchValue` of
    start/stop through `limitDateTimeInputStartEnd`, which clamps `stop<start →
    stop=start`. The `stop<=start` rejection probe scheduled such a clamp; when
    it landed after the next test set `stop=12:00`, `submit()` read `stop<=start`,
    toasted, and never issued `/api/edit-schedule-item` — `api.log` showed the
    create POST but **no** edit/delete request at all. Fix: `await sleep(400)`
    before *and* after setting `stop`, then assert the committed value survived
    (`…includes('T12:00')`) before clicking save; the failure path dumps
    `saving` / the danger toast / start / stop.
16. **`proxy.mjs` used Express-only API on a raw `node:http` response.**
    `e2e:prod` crashed on its first forwarded request —
    `TypeError: res.status is not a function` — because the forward path called
    `res.status()` / `res.append()` on a plain `http.ServerResponse`. Fix:
    forward via `setHeader` + `res.statusCode = r.status` + `Set-Cookie` handed
    over as an **array**; the error handler writes a manual 502 JSON body and
    `res.destroy()`s on a broken pipe. A crashed prod run also orphans the SSR
    server, so `:4301` must be freed before re-running.

## 2. Product defects found by the suite (app changes)

1. **`intToBoolArray(null)` crashed `/facilities/equipment/.`** —
   `Cannot read properties of null (reading 'toString')`, twice per load
   (two subscribe callbacks). Root cause: fixtures TOOLA has
   `availability_set=false` and `week_days=null`; `tools.component.ts`
   `buildCheckboxes()` calls `intToBoolArray(tool.week_days)` for every tool.
   Any tool whose availability was never set crashes the equipment page —
   a completely normal data shape. Fixed defensively in
   `src/app/core/date-utils.ts` (null/undefined → 0, same rendering as an
   unset mask; `tools.component` already pads short arrays to 7) + a Karma
   case in `date-utils.spec.ts`. Same guard covers every other caller
   (categories, profile-settings/administration, create-schedule,
   scheduling-master), all of which can receive null masks from the backend.
2. **Nav-gating gap (recorded, not fixed — product decision).**
   `NavItem.privilege` exists but no shortcut carries one, so admin-only
   entries render for plain users and are denied server-side by 403. The
   privileges suite asserts this truth (plain user sees the entry, its write
   is 403, DB unchanged) and records it as a note — not a failure.
3. **`html lang`/`dir` gaps (recorded).** `index.html` is statically
   `lang="en"` and sets no `dir`; the i18n suite asserts a non-empty lang at
   runtime and notes the static gap. RTL support would need `dir` plumbing —
   out of scope here.
4. **Locale-prefixed routing in the prod build (open question).**
   `prerendered-routes.json` contains locale-prefixed deep routes
   (`/de/experiments/sheets/.` …), but the app's route table has no locale
   prefix and no app code strips one. Whether `/nl/facilities/materials/.`
   matches the router after hydration in the localized build is unverified —
   the `e2e:prod` pass observes it; if the shell renders empty under a
   prefixed deep route, that is a product defect (the language menu's
   deep-route promise, prompt 03 B6, would only hold for the top-level route).

## 3. Checks double-verified against the database (§E)

DOM-only assertions prove rendering; these checks also prove persistence via
`psql` against the throwaway DB (`runner.dbCount`/`dbSql`):

- write:resources — tool create/rename/delete, sample-type create/unit-edit/delete:
  row counts + column values before/after each DOM action.
- write:runsheets — sheet/group/step creation: `runsheets.header`,
  `runsheets.group`, `runsheets.step` counts; reload-persistence re-reads.
- write:scheduling — booking create: `scheduling.toolitem` count + time bounds;
  Escape-cancel: count unchanged; stop≤start rejection probe: count unchanged
  (the probe that exposed the `formatDateTimeInput` clamp race — §1 #15).
- privileges — plain-user 403 probe: tool count unchanged afterwards; admin
  write: count +1, then delete restores the baseline count.
- session — logout: cookie jar empty; expired-cookie probe: localStorage
  `expiration` overwritten, `.expired-dialog` present.

## 4. Slowest waits (measured)

From the final full-run summary (`PASS=262 FAIL=0`, 262 checks, 395 s) — the
slowest five checks, verbatim:

| # | time | suite · check |
|---|------|---------------|
| 1 | 59.1 s | session · countdown label decrements (minute granularity, <= ~90 s) |
| 2 | 11.8 s | write:runsheets · runsheets: group + step survive a reload |
| 3 | 6.4 s | read-only · route create-schedule renders app-create-schedule |
| 4 | 6.3 s | privileges · admin: the identical write attempt succeeds (row + DB) |
| 5 | 6.3 s | read-only · route profile-gallery renders app-list-profiles |

The pattern is consistent:

1. **Wall-clock waits dominate.** The session countdown chip ticks on real time
   (minute granularity, ~30 s tick), so a decrement can legitimately take ~90 s;
   that check carries a 130 s per-check `timeoutMs` (§1 #10). Everything else
   is single-digit seconds.
2. **Cold lazy-route compiles ~5–6 s on first visit**, cached afterwards — the
   `read-only` route-render checks pay this once each.
3. **Reload-persistence checks** (runsheets group+step survive a reload) add a
   full page reload + re-query (~12 s).
4. **`e2e:prod` SW registration ~31 s** — `registerWhenStable:30000` polls until
   the service worker is active; the single slowest check in the prod pass.

## 5. Teardown proof

`npm run e2e:down` output (verbatim tail):

```
[stack 21:26:24] stopped ng serve (pid 44038)
[stack 21:26:24] stopped backend runserver (pid 44029)
[stack 21:26:24] port :8011 (api) released
[stack 21:26:24] port :4200 (frontend) released
[stack 21:26:25] dropped database azura_fe_e2e_43949
[stack 21:26:25] removed e2e/.tmp/
[stack 21:26:25] pg_database proof: select datname ... like 'azura_fe_e2e_%' -> (empty)
[stack 21:26:25] teardown complete - stack is DOWN and nothing is left behind
DOWN_EXIT=0
```

`pg_database` query after teardown (run directly with psql, not via the harness):

```
### select datname from pg_database where datname like 'azura_fe_e2e_%' ###
<<< end of result rows (empty above = no azura_fe_e2e_* databases remain) >>>

### select count(*) from pg_database where datname like 'azura_fe_e2e_%' ###
0
```

## 6. First-run log tails

**`e2e/doctor.mjs` tail** (preflight inside `e2e:up` — every check green before
the stack is built):

```
[nodeenv / node / puppeteer-core]
  OK   node v26.13.1 from .nenv
  OK   node major = 26
  OK   puppeteer-core installed
[Chrome binary]
  OK   /home/ronald/.cache/puppeteer/chrome/linux-159.0.8154.112/chrome-linux64/chrome
[psql / createdb / dropdb on PATH]
  OK   psql -> /usr/bin/psql
  OK   createdb -> /usr/bin/createdb
  OK   dropdb -> /usr/bin/dropdb
[backend venv + Django]
  OK   Django 6.1.4 at /home/ronald/git/Azura-ELN/backend/.venv/bin/python
[COOKIE literals: settings_local.py == app.environment.core.ts]
  OK   COOKIE aligned ('cookie-QcGC5MwIXHy9x4V')
  OK   COOKIE_VALUE aligned ('RgcZHHLmtHvgPX6')
  OK   COOKIE_VALUE_STAFF aligned ('Bfi0yf55aVY7KDg')
  OK   COOKIE_VALUE_ADMIN aligned ('zGGBLDiKyy0bKce')
[e2e DB name guards + resolved DATABASES]
  OK   NAME resolves to azura_fe_e2e_doctor on 192.168.2.25
  OK   psql select 1 -> 1
[ports]
  OK   E2E_API_PORT=8011 free
  OK   E2E_FE_PORT=4200 free
[CORS: dev list contains the frontend origin]
  OK   http://localhost:4200 allowed with credentials
doctor: ALL CHECKS PASSED (app under test: http://localhost:4200, api: http://localhost:8011)
```

**`e2e:up` tail** (stack is UP):

```
[stack 21:00:25] stack is UP:
[stack 21:00:25]   database : azura_fe_e2e_43949 on 192.168.2.25 (throwaway - dropped by e2e:down)
[stack 21:00:25]   api      : http://localhost:8011  (pid 44029)
[stack 21:00:25]   frontend : http://localhost:4200  (pid 44038)
[stack 21:00:25]   accounts : fe-probe@azura.local (admin) / fe-user@azura.local (plain user)
[stack 21:00:25]   NOTE: the :8000 dev backend, if running, points at a DIFFERENT database (localhostdb).
```

**Live sweep summary block** (`npm run e2e:live`, 11 suites, full run):

```
================ live-sweep summary ================
PASS=262 FAIL=0  (262 checks, 395 s)
  read-only          pass=115 fail=0
  write:resources    pass=15 fail=0
  write:runsheets    pass=14 fail=0
  write:scheduling   pass=13 fail=0
  gantt-geometry     pass=9 fail=0
  dialogs            pass=33 fail=0
  privileges         pass=11 fail=0
  responsive         pass=33 fail=0
  i18n               pass=7 fail=0
  session            pass=9 fail=0
  api-hygiene        pass=3 fail=0
slowest checks:
  59.1s  [session] countdown label decrements (minute granularity, <= ~90 s)
  11.8s  [write:runsheets] runsheets: group + step survive a reload
  6.4s  [read-only] route create-schedule renders app-create-schedule
  6.3s  [privileges] admin: the identical write attempt succeeds (row + DB)
  6.3s  [read-only] route profile-gallery renders app-list-profiles
info notes: 30 (see live-sweep-report.json)
=====================================================
```

**Prod sweep summary block** (`npm run e2e:prod`, SSR origin + hygiene):

```
================ live-sweep summary ================
PASS=34 FAIL=0  (34 checks, 146 s)
  origin             pass=31 fail=0
  api-hygiene        pass=3 fail=0
slowest checks:
  31.0s  [origin] service worker registers on a locale route
  6.2s  [origin] prod route profile-gallery renders (/profile-gallery/.)
  6.1s  [origin] prod route facilities-overview renders (/facilities/facilities-overview/.)
  6.1s  [origin] prod route create-schedule renders (/schedules/create-schedule/.)
  6.0s  [origin] prod route automated-updates renders (/schedules/automated-updates/.)
info notes: 12 (see live-sweep-report.json)
=====================================================
[prod 21:24:45] SSR server + proxy stopped
PROD_EXIT=0
```

The first `e2e:prod` attempt crashed before reaching this summary with
`TypeError: res.status is not a function` — `e2e/proxy.mjs` called Express-only
response helpers on a raw `node:http` `ServerResponse` (§1 #16). After that fix
the prod pass is green end-to-end; note a crashed prod run orphans the SSR
server on `:4301` that has to be freed before re-running.

## 7. Completion audit (2026-12-27)

Second pass over the harness after the first execution log above: what was
still uncovered, what turned out to be a real bug, and what is now pinned so it
cannot drift. All numbers measured on the throwaway stack.

### 7.1 Dialog coverage closed against the source denominator

Prompt 11 §A says the contract must be asserted at **every** dialog site. The
denominator was taken from the source, not from the suite's own list — the
`appDialog` directive (bare attribute or `[appDialog]` binding; the
`(appDialogEscape)` / `[appDialogLabel]` input lines do NOT instantiate it):

```
1  src/app/runsheets/view-runsheet/groups/groups.component.html
3  src/app/scheduling/edit-schedule/edit-schedule.component.html
3  src/app/scheduling/edit-schedule-timeline/edit-schedule-timeline.component.html
2  src/app/scheduling/make-booking/make-booking.component.html
2  src/app/scheduling/make-booking-timeline/make-booking-timeline.component.html
2  src/app/scheduling/view-schedule/view-schedule.component.html
1  src/app/scheduling/view-timeline/view-timeline.component.html
1  src/app/shared/backups/backups.component.html
TOTAL 15 (8 templates)
```

Before this pass the dialogs suite drove 4 of the 15 (make-booking fullscreen +
position_selected, view-schedule resource_selected, groups delete confirm) —
33 checks. It now drives **14 of 15 live** and guards the 15th:

- added: view-schedule fullscreen, view-timeline fullscreen,
  make-booking-timeline fullscreen + position_selected, edit-schedule
  fullscreen + clear-confirm + item edit, edit-schedule-timeline fullscreen +
  clear-confirm + item edit (10 sites, 7 contract checks each);
- **guarded, not driven**: the backups restore confirmation. Both restore
  triggers render `[disabled]` on the fixture (`disable_int_restore()` /
  `disable_ext_restore()` — no archive exists), and the suite must not create
  one: the backup/restore cycle rewrites the whole database and would
  invalidate every other suite's DB proofs. The suite asserts the triggers are
  present and disabled; the dialog's behaviour stays covered by
  `src/app/ui/dialog/dialog.directive.spec.ts` (karma).
- a **denominator check** reads those 8 templates and fails when a count
  drifts, so a modal added tomorrow without a contract assertion turns the
  suite red instead of quietly staying uncovered.

Routes for the new sites come from the master's own vocabulary:
`switchViewMode()` maps the URL's case segment onto `view_mode` through
`['view','add','edit']` (`scheduling-master.component.ts:405-410`), so the
timeline booking grid is `/schedules/timeline/add/.` — there is no `/booking/`
path.

Measured: the `dialogs` suite went from 33 to 105 checks; green in an isolated
run and in a pair run (`write:resources` + `dialogs`: `PASS=123 FAIL=0`).

### 7.2 Focus is a condition, not a snapshot (harness bug, fixed)

`dialog.directive.ts:123-139` creates the trap and defers the initial focus
(`Promise.resolve()` → CDK `focusInitialElementWhenReady()`, which in CDK 22
resolves through `afterNextRender`, `_focus-trap-chunk.mjs:220-234, 330-334`).
An instant `el.contains(document.activeElement)` right after the open therefore
reads the pre-focus state. Measured on view-timeline fullscreen:

| state at click time | `focusInside` sampled immediately |
|---|---|
| grid rows NOT awaited (probe) | false — looked like a contract violation |
| grid rows awaited (probe) | true at t+1 ms (trap focused `div.time-sch-item.has-background-danger-dark`) |

`assertDialogContract()` now polls for focus inside with a bounded budget
(`focusTimeoutMs`, default 6 s, 50 ms polling), prints the measured delay in the
check detail, notes it when > 500 ms, and dumps a **focus trail** (four
`activeElement` descriptors over one second) when it fails.

One failure appeared exactly once, in the first full run after this change
(`view-timeline fullscreen: focus moved inside`, `PASS=332 FAIL=2`), and has not
reproduced since: three isolated dialogs runs (105 checks each) and the second
full run (334 checks, 0 failures) were green. It is instrumented (focus trail on
failure) rather than papered over. The candidate product question, recorded and
deliberately NOT asserted: the trap's first tabbable element inside a fullscreen
grid overlay is a **data-driven `div.time-sch-item`** (`cdkDrag` makes it
tabbable); when the grid re-renders, that node is replaced and focus falls back
to `<body>` while the modal is still open. If the trail ever shows
`IN:div.time-sch-item… -> body`, the fix belongs in the app (a
`[cdkFocusInitial]` on a stable control inside the overlay), not in the suite.

### 7.3 Database reads after a write race the same way (harness bug, fixed)

`write:resources · equipment: rename double-verified in DB` failed once on an
instant `dbCount`, while the duplicate-name check a few lines later found that
very row in the database — the list re-renders from the component model before
the PUT commits. `Runner.waitForDbCount(table, where, pred)` (framework.mjs) is
the DB counterpart of a conditional wait; the equipment create/rename/delete
double-verifications now use it. Green afterwards (0.3 s — the row was already
committed, the old code simply read too early).

### 7.4 CI would have failed on the cookie literal (fixed)

`e2e/doctor.mjs` check 5 compares FOUR keys — `COOKIE`, `COOKIE_VALUE`,
`COOKIE_VALUE_STAFF`, `COOKIE_VALUE_ADMIN` — between
`app.environment.core.ts` and `backend/settings_local.py`. The workflow's
generated `settings_local.py` defined only the three `COOKIE_VALUE*` ones, so
every CI run would have died in the preflight. The step now READS all four
literals out of `src/app/app.environment.core.ts` and writes them, so the job
cannot drift from the frontend (verified: the generated file parses as Python
and carries `COOKIE = "cookie-QcGC5MwIXHy9x4V"` plus the three values).

### 7.5 Teardown sweeps strays instead of failing on them (fixed)

A run that dies without teardown (kill -9, cancelled job) left its
`azura_fe_e2e_*` behind and `e2e:down` could then only report the proof failure.
`down()` now drops those strays before proving — each name still passes
`assertDbName()` (prefix + forbidden list) — logs every drop, and
`E2E_KEEP_STRAY_DBS=1` opts out when a second run is deliberately in flight.

### 7.6 Status of this pass

Full-suite block after all fixes above (`npm run e2e:live`, verbatim):

```
================ live-sweep summary ================
PASS=334 FAIL=0  (334 checks, 475 s)
  read-only          pass=115 fail=0
  write:resources    pass=15 fail=0
  write:runsheets    pass=14 fail=0
  write:scheduling   pass=13 fail=0
  gantt-geometry     pass=9 fail=0
  dialogs            pass=105 fail=0
  privileges         pass=11 fail=0
  responsive         pass=33 fail=0
  i18n               pass=7 fail=0
  session            pass=9 fail=0
  api-hygiene        pass=3 fail=0
slowest checks:
  59.1s  [session] countdown label decrements (minute granularity, <= ~90 s)
  11.8s  [write:runsheets] runsheets: group + step survive a reload
  6.4s  [read-only] route sheets-list renders app-list-runsheets
  6.3s  [privileges] admin: the identical write attempt succeeds (row + DB)
  6.3s  [read-only] route profile-gallery renders app-list-profiles
info notes: 31 (see live-sweep-report.json)
=====================================================
```

Against §6's first run (262 checks) the suite is +72 checks, all of them the new
dialog sites and their guards. Also green in this pass: `npm run e2e:doctor`
(all checks) and karma `297 SUCCESS` — no file under `src/` was touched.

Not re-run here: the prod-parity pass (`e2e:prod`), green on 2026-12-26 (§6);
it needs a full localized build and stays opt-in in CI.

Open, deliberately not fixed (product decisions, no harness change): the
`[cdkFocusInitial]` question of §7.2, the nav-gating gap (§2 #2), the static
`html lang`/`dir` (§2 #3) and locale-prefixed deep routes in the prod build
(§2 #4).

server, so `:4301` must be freed before re-running.