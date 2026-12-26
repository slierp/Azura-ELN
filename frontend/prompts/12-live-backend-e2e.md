# Prompt 12 — Live-Backend Functional Tests on a Throwaway Database

## Objective

Turn the one-off live probe that shipped with the prompt-11 follow-up
(`e2e/live-sweep.mjs`) into a **repeatable, self-provisioning end-to-end suite** that:

1. builds its own **throwaway PostgreSQL database** (never the dev database),
2. starts/stops the backend and the Angular dev server it needs,
3. drives the **real app over the real wire contract** (unit suite mocks HTTP; this does not),
4. **exits non-zero when a check fails** so it can gate a run, and
5. tears itself down completely.

Everything the unit suite already protects (timers, `describeApiError`, `slotCount`,
the dialog directive contract) must **not** be duplicated here — this suite earns its
keep on what only a live stack shows: the wire contract, cookie/session behaviour,
privilege gating, write round trips, rendered gantt geometry, a real locale, and
console/API hygiene.

## Start from the measured baseline, not from a guess

`e2e/live-sweep.mjs` (192 lines) + `e2e/README.md` + `e2e/fixtures.json` exist today but
are **uncommitted** (`git status`: untracked `e2e/`, modified `package.json`
[`e2e:live` script + `puppeteer-core`], `package-lock.json`, `.gitignore`
[`e2e/shots/`]). **First action: commit that baseline** (or fold it into this prompt's
first commit) so the harness evolves from a tracked state.

What it already does — keep it: 26 route visits (2 checks each: component selector
present + no expiry overlay), fixture-content assertions, gantt rows/items/prev-next
windowing, the B16 dialog contract on one overlay, quickjump-by-code, a plain-user
privilege probe, logout cookie clearing, and a JSON report + screenshots in
`e2e/shots/` (git-ignored).

Measured gaps this prompt must close:

| Gap | Evidence (measured today) |
|---|---|
| **Cannot fail a run** | no `process.exitCode`/`process.exit` anywhere — it prints `PASS=n FAIL=m` and still exits 0 |
| **No provisioning** | assumes a hand-loaded DB, a hand-started backend and a hand-started `ng serve`; nothing checks either |
| **Rotting fixture** | `fixtures.json` is a static `dumpdata` from 2026-12-26; its `scheduling.toolitem`/`waititem` rows leave "today", so `gantt shows >=2 item blocks today` silently rots (the README admits this) |
| **Fixed sleeps, no conditions** | `visit(path, wait=1600)` + `sleep(700)` everywhere → flaky cold, slow warm |
| **Assertions that pass on an error page** | `check('plain user home renders', rph.text.length>50 …)`, `rm.text.includes(…)||rm.text.length>50`, `visited['global-settings'].text.length>200` |
| **Read-only** | no create/edit/delete anywhere → the write paths (the 72 `describeApiError` call sites exist precisely because writes fail) are untested against a real backend |
| **Only console `error`** | `page.on('console')` filters `type==='error'`, so **warnings** (NG0955 duplicate track keys, other NG0 codes) pass unnoticed |
| **No session/i18n/responsive coverage** | the expiry countdown, the `expiration` cookie, the `/portal` redirect hand-off, locale routes and mobile breakpoints are never exercised |
| **One global `page` + mutable `out`** | no per-suite isolation, no per-check timeout, no `--grep`/`--suite` filter, one browser context shared by admin and plain user |

## Verified environment facts (re-measured 2026-12-26 — trust these, re-verify cheaply)

| Fact | Value | How it was measured |
|---|---|---|
| PostgreSQL server | **18.6 on `192.168.2.25`**, superuser `postgres` / `123` | `psql -h 192.168.2.25 -U postgres -Atc "select version()"` |
| Server-side databases | `localhostdb` (what the running dev backend uses), `azura_scratch`, `azura_prodcopy`, `postgres`, templates | `select datname from pg_database` |
| Client tools | `psql`, `createdb`, `dropdb`, `pg_restore` on `PATH` | `which` |
| **`AZURA_DB_NAME` does not work here** | `backend/settings/base.py:241-250` reads the env vars, **but `backend/settings_local.py:35` re-assigns `DATABASES` wholesale and is imported last** (its own comment says so; backend `prompts/03 §8`) | `AZURA_DB_NAME=azura_env_probe … python -c "print(settings.DATABASES['default'])"` → `RESOLVED: localhostdb` |
| Wrapper settings module works | a module doing `from backend.settings.dev import *` then overriding `DATABASES["default"]["NAME"]`, selected via `DJANGO_SETTINGS_MODULE` (manage.py only `setdefault`s it), beat `settings_local` cleanly | resolved DB printed `azura_e2e_probe` |
| Empty DB migrates | all **14** migration files apply to an empty database, exit 0, ~40 s | `manage.py migrate --no-input` |
| Fixture loads | `manage.py loaddata frontend/e2e/fixtures.json` → `Installed 34 object(s) from 1 fixture(s)`, exit 0 | against the probe DB |
| Backend serves + login works | `/healthz` **200**; `PUT /api/login` with the fixture admin → **200** and cookies `http-only-insecure`, `cookie-QcGC5MwIXHy9x4V`, `new_message`, `expiration` | `runserver 8011 --noreload` + python urllib with a cookie jar |
| **Dev-flavour CORS is already correct** | preflight with `Origin: http://localhost:4200` → `access-control-allow-origin: http://localhost:4200`, `access-control-allow-credentials: true`; list is `AZURA_CORS_ALLOWED_ORIGINS` (`dev.py:23-29`) | `OPTIONS` request against the probe server |
| Cookie literals must match | `src/app/app.environment.core.ts:13-16` (`COOKIE`, `COOKIE_VALUE`, `COOKIE_VALUE_STAFF`, `COOKIE_VALUE_ADMIN`) vs the "FE functional-probe alignment" block in `settings_local.py:51-54` — aligned today; a divergence makes **client-side privilege gating fail silently** | read both files |
| Dev API base | `computeBackendUrl()` (`core/api-client.ts`): `http://localhost:8000/api` in dev, `${origin}/backend/api` in prod | source |

> **Doc correction to carry into the notes:** `11-followup…notes.md` §D ends with "the bare dev
> backend serves no CORS headers, so browser-side dev testing needs either the backend on same
> origin or header injection". That is **wrong for the dev flavour** — `dev.py` allows
> `http://localhost:4200` with credentials (measured above). The note only holds for a prod
> `dist` served **without** the nginx `/backend/api` proxy. Correct the sentence in the notes
> and make the harness **assert** the CORS header instead of arguing about it.


## A. Provisioning: a throwaway DB on demand, with hard guards

Add `e2e/stack.mjs` (npm scripts `e2e:up` / `e2e:down`) that owns the whole lifecycle.

**Database name.** One per run, matching **`^azura_fe_e2e_[a-z0-9_]+$`** (e.g.
`azura_fe_e2e_<pid>`, kept under 63 chars). Nothing else may ever be created, dropped or
written by this harness.

**Safety rails — copy the philosophy of `backend/tests/conftest.py`:**

- refuse to run when the resolved DB name does not match the prefix;
- refuse when it is in a forbidden set — mirror the backend's
  `FORBIDDEN_TEST_DB_NAMES = {"localhostdb", "azura_scratch", "azura_prodcopy"}` and add
  `postgres`, `template0`, `template1`, `azura_scratch_test`;
- **print the resolved `settings.DATABASES["default"]` and read it back before the first
  write**, exactly as backend `prompts/03 §3` requires;
- `dropdb --if-exists` only names matching the prefix, at start (stale runs) and at teardown.

**Settings for the throwaway DB.** Because `settings_local.py` overwrites `DATABASES`, env
vars alone cannot point the backend at the scratch DB. Two acceptable answers — pick one and
say which in the notes:

1. **Preferred:** add `backend/backend/settings/e2e.py`, an additive flavour sibling of
   `test.py` (~15 lines):
   ```python
   from backend.settings.dev import *  # noqa: F401,F403
   DATABASES = {**DATABASES, "default": {**DATABASES["default"],
                    "NAME": env("AZURA_E2E_DB_NAME", "azura_fe_e2e_local")}}  # noqa: F405
   ```
   run with `DJANGO_SETTINGS_MODULE=backend.settings.e2e`. It keeps `settings_local`'s
   host/user/password and replaces only the name (spreading the existing dict also preserves
   any `TEST` entry).
2. Or generate that same module at runtime into `e2e/.tmp/` and put it on `PYTHONPATH` — zero
   backend-repo changes, slightly more magic. Either way, resolve-and-print it first:
   `PYTHONPATH=… DJANGO_SETTINGS_MODULE=… python -c "from django.conf import settings as s; print(s.DATABASES['default'])"`.

**`e2e:up` sequence** (every step logged to `e2e/.tmp/`, fail fast, non-zero exit):

1. preflight (§G); ports `E2E_API_PORT` (default **8011**) and `E2E_FE_PORT` (4200) free;
2. `createdb` on the configured host;
3. `migrate --no-input` (expect 14 migrations, ~40 s);
4. seed (§C);
5. start `runserver $E2E_API_PORT --noreload` with the e2e settings, write a pidfile;
6. poll `GET :$E2E_API_PORT/healthz` to 200 (bounded: 60 × 500 ms);
7. `ng serve --port $E2E_FE_PORT` (development configuration), log to
   `e2e/.tmp/ng-serve.log`, poll until the root URL answers;
8. print resolved DB, both base URLs, seeded row counts, the accounts in use.

**`e2e:down`** stops both processes (pidfile first, then a `pkill -f` scoped to the exact
port argument — never a broad pattern), `dropdb --if-exists` the run's DB, removes
`e2e/.tmp/`, and afterwards asserts via
`psql -Atc "select datname from pg_database where datname like 'azura_fe_e2e_%'"` that nothing
is left. Running `e2e:up` twice in a row must work.

**Never** target `localhostdb`: the dev backend on `:8000` is somebody's live session. If one
is running, this harness uses its own port and states that the two point at different
databases.

## B. Harness skeleton: make it a runner, not a script

Refactor `live-sweep.mjs` into a small framework, keeping its entry name (or alias it from
`npm run e2e:live`) and preserving the README's **known-good quirks** (they were paid for in
debugging time):

- login happens **on the backend origin** first — an app page load without a valid session
  triggers `readExpirationDate()` → a few-second countdown → forced logout that races the
  first navigation;
- the run-sheet route takes the **numeric `code`** (`view-runsheet.component.ts` does
  `+paramMap.get('id')`; a UUID becomes `NaN` → backend 400), so `/experiments/sheet/1001/.`
  is the real URL shape;
- `get-runsheet-data` is a **PUT whose body is the raw code**, not a JSON object;
- gantt item blocks are `.time-sch-item`, the shared-backups page mounts
  `app-shared-backups`;
- lazy routes compile slowly on a cold `ng serve` — keep a retry, but make it conditional
  (§ below) rather than a longer sleep.

Framework requirements:

- `check(name, ok, detail)` **plus** `await check(name, async () => …)`; a module-level
  registry per suite; **`process.exitCode = out.fail.length ? 1 : 0`** at the end;
- explicit waits everywhere: `page.waitForFunction`, `waitForSelector`, `waitForResponse(url
  predicate)` — a bare `sleep()` is allowed only inside a wait helper, and each suite must
  state its slowest wait in the notes;
- per-suite `browser.createBrowserContext()` so admin/plain-user cookies cannot leak, and a
  hard per-check timeout that fails the check instead of hanging the run;
- CLI: `--suite=<name>` (repeatable), `--grep=<regex>`, `--keep-open`, `--base`, `--api`,
  `--headed` for debugging;
- artifacts: `e2e/shots/live-sweep-report.json` (as today) **plus** JUnit XML
  (`e2e/shots/report.xml`) so a CI job can publish it without a parser rewrite;
  screenshots on failure only (plus a named few), never more than ~25 files;
- **console/API policy**: capture `console` messages of type `error` **and** `warning` and
  every `pageerror`, and every response with `status>=400` on `/api/`. Failures are
  allow-listed in one file, `e2e/expected-noise.mjs`, where each entry is a regex **with a
  one-line reason**; anything not listed fails the run. Rationale: "0 unexpected console
  errors" was the headline of the prompt-11 live pass — keep it provable, not aspirational;
- a summary block that prints `PASS/FAIL`, counts per suite, the slowest 5 checks, and any
  `info` notes; keep it under ~40 lines (redirect to a log and read the tail).


## C. Fixtures that do not rot

`e2e/fixtures.json` (34 objects: 2 users FEPA/FEUB, 4 tools + 4 qualifications, 2 sample
types, 3 categories + 2 recipes, 2 run-sheet headers (codes 1001/1002) + groups + steps,
3 `toolitem` + 1 `waititem`, 2 messages, 2 event-log rows, 1 `schedulecreationsettings`) is
fine as a *base*, but its absolute timestamps rot. Do this:

- keep `fixtures.json` as the static base and load it into the empty throwaway DB;
- **re-stamp the time-relative rows at seed time** — either a `manage.py shell` snippet or a
  small management command run by `e2e:up` that (a) shifts every `ToolItem`/`WaitItem`
  start/stop onto *today* (keep their intra-day offsets), and (b) inserts one **extra item
  spanning the October DST changeover window** (Sun 25 Oct 2026 on Europe/Amsterdam) so the
  prompt-11 gantt geometry pass has data no matter when the suite runs;
- create the accounts programmatically if the fixture hashes stop working (the README already
  flags that the JSON carries password hashes on purpose) — never reuse a real account, and
  keep the credentials in one file (`e2e/accounts.mjs`) referenced by both the seeder and the
  suites;
- assert the seed: after loading, count rows per model (`shared.user` 2, `resources.tool` 4,
  `runsheets.header` 2, …) and fail immediately if a suite's precondition is not in the DB —
  "the fixture did not load" must never surface as 30 selector failures;
- document the seeded names the assertions depend on (`TOOLA`, `TOOLB`, `OP1`, `vial`,
  `prep`, `E2E Alpha sheet`, `Ping from the fixture user`, …) in one table.

## D. Suites to add (the actual value of this prompt)

Split into named suites so `--suite` can run one during development. Each entry is a
requirement, not a suggestion; every assertion must be specific enough to fail on an error
page.

1. **`read-only`** — the existing 26-route sweep, converted to conditional waits, tightened
   content assertions, and one assertion per route that the shell chrome rendered (sidebar
   label + breadcrumb) so a blank page cannot pass.
2. **`write:resources`** — create an equipment row → it appears in the list → edit its name →
   delete it; create + delete a sample type; assert a validation failure (empty/duplicate
   code) surfaces as a themed `.az-notice` **error**, not a console exception.
3. **`write:runsheets`** — create a run sheet from the "new" screen → add a group → add a
   step → set a quantity → save → reload the route and see the data persisted → delete. This
   is the app's heart; the unit suite can only mock it.
4. **`write:scheduling`** — on `/schedules/schedule/.`: drag/click a free slot to create a
   booking through the dialog, edit it, cancel it; assert the `.time-sch-item` appears/moves/
   disappears, and that the blocking grid (prompt 11 `slotCount`) still renders for a resource
   with `availability_set` on.
5. **`gantt-geometry`** — port the prompt-11 live checks into the suite: two-week window over a
   DST changeover, one column per calendar day, header cell widths proportional to real minutes
   (±2 px), the changeover cell at the 1500/1440 ratio, header/item axes coincident, prev/next
   windowing stable. Reuse `screenshots/fe-live-gantt-dst.png` as the reference expectation.
6. **`dialogs` (B16)** — drive **all 15 overlay sites** where reachable, not one: assert
   `role=dialog` + `aria-modal=true` + an accessible name on open, focus moved inside, body
   scroll locked, Escape closes only the topmost (open a booking editor over a fullscreen grid),
   attributes and focus restored on close. Sites and handlers are listed in
   `prompts/11-followup…notes.md` §A.
7. **`session`** — the flow no mocked test can express:
   - after login the `expiration` cookie exists and the countdown in the header decreases;
   - forcing the cookie to a near/expired value (via CDP `page.setCookie`) shows the
     `role="alertdialog"` session overlay and **no console errors**;
   - logout clears every session cookie except `http-only-insecure-auto-login` (already
     asserted — keep), and a subsequent navigation lands on the expiry/redirect path toward
     `/portal` rather than a half-rendered screen;
   - the "Demo version with static content" banner must **not** appear against a live backend.
8. **`privileges`** — admin vs plain user vs (cheap to add) a `restrict_access`/
   `runsheet_access`-restricted row: the plain user must *not* see `profile-administration`
   data, must not see admin-only nav entries, and the API calls it does make must not 500.
   Replace the current `|| text.length>50` style checks with named negative assertions.
9. **`i18n`** — navigate `/nl/` (and one more locale), assert a known translated nav label and
   that the locale switch keeps the deep route (prompt 06 B6 behaviour); assert
   `dir`/`lang` on `<html>`; no missing-translation placeholder strings.
10. **`responsive`** — 390 × 844 and 768 × 1024: drawer opens with `role=dialog` + Escape,
    no horizontal scroll (`document.documentElement.scrollWidth <= innerWidth`) on the
    dashboard, materials list, run-sheet view and scheduling screen.
11. **`api-hygiene`** — after every suite, assert: zero `/api/` responses ≥ 400 outside the
    allow-list, zero console errors/warnings outside the allow-list, and (dev mode only) zero
    `NG0` warnings. Report the count, not just a boolean.

Order matters: `read-only` before the write suites (so a write failure is distinguishable from
a broken app), `session` last (it destroys the login).

## E. Prove the write suites are not theatre

For each write suite, verify the effect **twice**: once through the DOM, and once out-of-band
with a direct DB read (`manage.py shell -c "…"` or a `psql -Atc` count through the same
throwaway connection). A UI that optimistically renders a row the backend never stored must
fail. Record in the notes which checks are double-verified.


## F. Prod-parity pass (recommended, keep it separate)

Everything above runs `ng serve` and therefore `http://localhost:8000/api` (dev mode,
`computeBackendUrl`). Add an opt-in suite that exercises the **shipped** shape:

- `npm run build` (already green: 168 `index.html`, 24 routes × 7 locales);
- serve `dist/frontend` with the existing SSR server (`server.ts` deliberately 404s
  `/backend/api`) behind a **tiny local proxy** mapping `/backend/api/* → the e2e backend` the
  way nginx does in production — either a 20-line express proxy in `e2e/proxy.mjs` or a
  documented nginx snippet;
- assert the same 26 routes render from the prerendered output, that `/backend/api` calls reach
  the backend (not the 404 handler), and that the service worker registers;
- run it as `npm run e2e:prod`, never as part of `e2e:live` — it needs a build.

## G. Preflight: `npm run e2e:doctor`

A read-only checker that exits non-zero with actionable messages, so the next person does not
rediscover each prerequisite. Checks, in order:

1. `.nenv` active and `node --version` = v26.x; `puppeteer-core` installed;
2. the Chrome binary resolves (`E2E_CHROME` or the puppeteer cache path that
   `scripts/run-tests.mjs` already resolves for karma);
3. `psql`/`createdb`/`dropdb` on `PATH`, and `psql -h … -Atc "select 1"` succeeds;
4. the backend venv exists (`../backend/.venv/bin/python`) and Django imports;
5. **`settings_local.py` COOKIE literals equal `src/app/app.environment.core.ts`** — print both
   sides on mismatch, because the alternative is silently broken privilege gating;
6. the resolved e2e DB name passes the prefix + forbidden-set guards (print the dict, touch
   nothing);
7. ports free (or report what holds them);
8. `AZURA_CORS_ALLOWED_ORIGINS` (dev default) includes the frontend origin — assert it with a
   real `OPTIONS` preflight when a backend is up (see the correction in §Verified facts).

`e2e:up` must call the doctor first and abort on any failure.

## H. CI: keep it honest

The shared PostgreSQL server at `192.168.2.25` and a seeded fixture DB are not available to a
GitHub runner, so **do not** make `e2e:live` a required check. Do:

- leave `frontend-ci.yml` as it is (typecheck, build, karma, i18n gates) and **add** a
  `workflow_dispatch`-only job (or a manual-only `live-e2e.yml`) running
  `e2e:doctor` → `e2e:up` → `e2e:live` → `e2e:down`, uploading `e2e/shots/report.xml` and the
  failure screenshots, and **always running teardown** (`if: always()`);
- if a hosted Postgres is ever introduced, revisit making it required — say so in the notes
  rather than half-doing it now;
- the runner has no database credentials, and the prefix guard means even a misconfiguration
  cannot name a real database.

## What NOT to do

- **Never** create, drop, migrate or `loaddata` a database outside the `azura_fe_e2e_*`
  prefix; never point the harness at `localhostdb`, `azura_scratch` or `azura_prodcopy`; never
  kill the `:8000` dev backend.
- Do not change the API contract (paths, verbs, payload shapes), the cookie/session scheme or
  the `/.` URL convention to make a check pass — those are frozen (prompt 00 ground rules).
- Do not modify backend production code to accommodate the suite, except the additive
  `backend/settings/e2e.py` (§A option 1) or a defect the suite legitimately exposes — a real
  defect gets its own commit and a notes line naming the prompt-03 class.
- Do not weaken an assertion to make it green; a check that cannot fail is worse than no check
  (see the three `text.length>N` checks in the current file).
- No new npm dependencies beyond what is already there (`puppeteer-core` is in; do not add
  Selenium/Cypress/Playwright, do not add `puppeteer` with a bundled browser).
- Do not commit `e2e/shots/` (already git-ignored), and do not commit screenshots containing
  real user data; copy only defect-proving images to `prompts/screenshots/`.
- Do not leave a database, a `runserver` or an `ng serve` behind — teardown must run on
  `SIGINT`/`SIGTERM` too, and the notes must show the post-teardown `pg_database` query.


## Definition of Done

- The untracked baseline is committed, and `npm run e2e:doctor` exits 0 with the eight checks
  above (log tail in the notes).
- `npm run e2e:up` provisions a database matching `^azura_fe_e2e_` (printing the resolved
  `DATABASES` dict **before** the first write), migrates (exit 0), seeds and re-stamps the
  relative rows, starts the backend on `E2E_API_PORT` with `/healthz` 200 and `ng serve`
  answering; running it twice in a row succeeds.
- `npm run e2e:live` runs the full suite set, **exits 1 when a check fails** (prove it once by
  breaking a selector on purpose, then revert) and **exits 0 on a clean run with ≥ 120
  checks**, 0 unexpected console errors/warnings and 0 unexpected `/api/` 4xx/5xx.
- `write:resources`, `write:runsheets` and `write:scheduling` pass, each double-verified
  through the DOM **and** a direct DB read.
- `dialogs` covers all 15 B16 overlay sites (state how many were reachable through the UI and
  which needed a direct route, e.g. the class-toggled fullscreen overlays); `session`,
  `privileges`, `i18n`, `responsive`, `api-hygiene` and `gantt-geometry` all pass.
- `npm run e2e:down` leaves no `azura_fe_e2e_*` database (show the `pg_database` query), no
  processes and no `e2e/.tmp/`.
- Optional `npm run e2e:prod` pass, or a written reason it is deferred.
- Docs: `e2e/README.md` rewritten to match reality (setup, npm scripts table, env vars,
  known-good quirks, the CORS correction); `prompts/12-live-backend-e2e-notes.md` written with
  the measured numbers (checks per suite, wall-clock, slowest checks, seeded row counts,
  teardown proof) and every log path; the stale CORS sentence in `11-followup…notes.md` §D
  corrected; `frontend-ci.yml` untouched except for an explicitly manual-gated live job (§H) or
  a written reason not to add it.
- Nothing else regressed: `npm run test:ci` still **296/296** green and `npm run build` still
  exits 0 (both re-run at the end, since a defect fix may have touched app code).

## Appendix — the throwaway-DB chain, verified end-to-end on 2026-12-26

```bash
# 1. scratch database on the dev PG server
PGPASSWORD=123 createdb -h 192.168.2.25 -U postgres azura_e2e_probe            # exit 0

# 2. wrapper settings (§A option 2; commit the real one under backend/backend/settings/)
cat > /tmp/e2e_probe_settings.py <<'PY'
from backend.settings.dev import *  # noqa: F401,F403
DATABASES = {**DATABASES, "default": {**DATABASES["default"], "NAME": "azura_e2e_probe"}}  # noqa: F405
PY
cd ../backend && PYTHONPATH=/tmp DJANGO_SETTINGS_MODULE=e2e_probe_settings \
  .venv/bin/python -c "from django.conf import settings as s; print(s.DATABASES['default'])"
# -> {'ENGINE': 'django.db.backends.postgresql', 'NAME': 'azura_e2e_probe', … 'HOST': '192.168.2.25'}

# 3. schema + fixtures  (exit 0, ~40 s; "Installed 34 object(s) from 1 fixture(s)")
PYTHONPATH=/tmp DJANGO_SETTINGS_MODULE=e2e_probe_settings .venv/bin/python manage.py migrate --no-input
PYTHONPATH=/tmp DJANGO_SETTINGS_MODULE=e2e_probe_settings .venv/bin/python manage.py loaddata \
  ../frontend/e2e/fixtures.json

# 4. serve + probe: /healthz 200; PUT /api/login -> 200; cookies http-only-insecure,
#    cookie-QcGC5MwIXHy9x4V, new_message, expiration
PYTHONPATH=/tmp DJANGO_SETTINGS_MODULE=e2e_probe_settings \
  .venv/bin/python manage.py runserver 8011 --noreload > /tmp/e2e-api.log 2>&1 &

# 5. teardown
pkill -f 'runserver 8011'; PGPASSWORD=123 dropdb -h 192.168.2.25 -U postgres azura_e2e_probe
PGPASSWORD=123 psql -h 192.168.2.25 -U postgres -Atc \
  "select datname from pg_database where datname like 'azura_fe_e2e_%'"        # empty
```


## Response protocol (agent operating rules — mandatory)

This environment has a nested shell (a `.venv` Python venv is active before the project
`.nenv` Node venv is layered on top). Because of that nesting the VS Code terminal
integration cannot reliably detect command completion, so long or backgrounded commands
print *"Command completion could not be observed; the terminal has been left open"* and
can look like a stalled or finished turn when nothing was actually wrong with the command.
To keep the session moving, follow these rules on EVERY turn:

1. **Never end a turn with prose alone.** Every assistant turn must contain at least one
   tool call. Prose explaining the plan is fine, but it must be in the *same* message as
   the tool call it sets up. A turn may be text-only ONLY when the whole task is finished
   and you are delivering the final summary.
2. **Analysis → action in one message.** If you write an analysis or a decision, emit the
   corresponding tool call in that same response. Do not stop after the analysis.
3. **Foreground + poll, don't orphan.** Prefer running a long command in the foreground
   redirecting to a log (`cmd > /tmp/x.log 2>&1; echo EXIT=$?`) and reading the log, rather
   than backgrounding and leaving the terminal "open". If you must background, poll the log
   file to completion in a follow-up tool call — never assume success.
4. **One source of activation per command.** Start frontend commands with
   `cd /home/ronald/git/Azura-ELN/frontend && source .nenv/bin/activate && ...` and backend
   ones with `cd /home/ronald/git/Azura-ELN/backend && source .venv/bin/activate && ...` so
   each is self-contained; do not rely on state from a previous command's shell.
5. **Verify before claiming.** State a step as done only after a tool call has shown the
   result (build exit code, log tail, `npm ls`, HTTP status, `pg_database` listing, etc.).
6. **This prompt creates long-running processes.** Every `ng serve` and `runserver` must be
   started by `e2e/stack.mjs` with a pidfile and a log file — never a bare background command
   in the agent shell — and the teardown proof is part of the verification.

