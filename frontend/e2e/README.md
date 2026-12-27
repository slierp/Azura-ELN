# e2e — self-provisioning live-backend suite (prompt 12)

A Puppeteer harness that drives the **running app against a throwaway stack**
it provisions itself: a per-run `azura_fe_e2e_*` PostgreSQL database, the
Django backend on `:8011` and `ng serve` on `:4200`. Every check exercises
the real wire contract — no HTTP mocks — and the suite set exits non-zero on
any failed check, with JUnit XML + JSON artifacts and screenshots on failure.

It complements the Karma unit suite (which mocks HTTP): this is the only test
that proves login cookies, blur-commit forms, the gantt geometry over a DST
changeover, the dialog contract and privilege gating actually work end to end.

## Quick start

```sh
npm run e2e:doctor   # read-only preflight; exits non-zero with actionable fixes
npm run e2e:up       # provision: throwaway DB + migrate + fixtures + seed + backend :8011 + ng serve :4200
npm run e2e:live     # the full suite set (read-only first, session last)
npm run e2e:down     # teardown: processes, ports, DB, e2e/.tmp — proven empty afterwards
```

`e2e:up` calls the doctor first and aborts on any failure. `SIGINT`/`SIGTERM`
during `up` run the same teardown. Everything is idempotent — `up` twice in a
row works, `down` with no state is a no-op.

Optional, needs a build (never part of `e2e:live`):

```sh
npm run e2e:prod     # §F prod-parity: dist + SSR server + /backend/api proxy (see below)
```

## npm scripts

| Script | What it runs |
|---|---|
| `e2e:doctor` | `e2e/doctor.mjs` — preflight (node, Chrome, psql, venv, cookie literals, DB-name guards, ports, CORS) |
| `e2e:up` | `e2e/stack.mjs up` — doctor → DB → migrate → fixtures → seed → backend → ng serve |
| `e2e:live` | `e2e/live-sweep.mjs` — the suite set; `process.exitCode` from results |
| `e2e:down` | `e2e/stack.mjs down` — teardown + `pg_database` proof |
| `e2e:prod` | `e2e/prod-sweep.mjs` — §F prod-parity pass (build + SSR + proxy) |

### `e2e:live` CLI flags

`--suite=<name>` (repeatable, e.g. `--suite=read-only --suite=session`),
`--grep=<regex>`, `--keep-open` (debug: keep browser/contexts), `--headed`,
`--base=<url>`, `--api=<url>`, `--check-timeout=<ms>` (default 45 000).

## Env overrides

| Var | Default | Purpose |
|---|---|---|
| `E2E_FRONTEND` / `E2E_FE_PORT` | `http://localhost:4200` / `4200` | app under test |
| `E2E_BACKEND` / `E2E_API_PORT` | `http://localhost:8011` / `8011` | throwaway backend (login + cookies) |
| `E2E_CHROME` | newest Chrome-for-Testing in the puppeteer cache | browser binary |
| `E2E_ADMIN_EMAIL/PASS`, `E2E_USER_EMAIL/PASS` | fixture FEPA/FEUB creds (`e2e/accounts.mjs`) | logins |
| `E2E_DB_NAME` | from `e2e/.tmp/state.json` | DB the suites double-verify against |
| `E2E_SSR_PORT` / `E2E_PROXY_PORT` | `4301` / `4300` | `e2e:prod` servers |
| `E2E_PROD_BUILD` | unset | `1` forces a fresh `ng build` for `e2e:prod` |

## Suites (`e2e/suites/*.mjs`, run in this order)

| Suite | Covers |
|---|---|
| `read-only` | 26-route sweep: component mount + shell chrome (topbar/side-nav/breadcrumbs/title) + no-expiry-overlay per route, fixture-visibility table, global-settings structure, quick-jump `1001` → sheet route |
| `write:resources` | tool create/rename/duplicate-rejected/delete + sample-type create/unit-edit/delete — DOM check **and** DB double-verify each |
| `write:runsheets` | empty-title blocked submit, sheet create (blur-commit form), group add, step add (category+recipe gated), reload persistence, group delete via confirm modal |
| `write:scheduling` | booking create by real mouse click on the gantt + modal form, Escape-cancel writes nothing, edit + stop≤start rejection probe, delete via edit-dialog footer |
| `gantt-geometry` | header-row geometry, minute-proportional widths, two-week window, Oct-2026 DST changeover (1500-min cell), seeded 25 h item, prev/next stability |
| `dialogs` | B16 contract at **every** `appDialog` site (source-inventoried: 15 instantiations in 8 templates — 14 driven live, the backups restore confirm guarded because the fixture has no archive), the two-deep stack (Escape closes topmost only), and the expired `role=alertdialog` overlay |
| `privileges` | plain user: no profile-administration data, write attempt → 403 + DB unchanged, no 500s; admin: same write succeeds, then baseline restored |
| `responsive` | 390×844 + 768×1024: drawer dialog contract (CDK trap), no horizontal scroll on dashboard/materials/sheet/scheduling; desktop chrome at 1600px |
| `i18n` | `/nl/` + `/de/` translated shell, deep-route-preserving language switch, XLIFF targets, no `{{` leaks, `lang`/`dir` state |
| `session` | cookies after login, chip state + HH:MM label, countdown decrement, CDP-forced expired cookie → alertdialog with zero console errors, logout cookie clearing, cookieless load → overlay/portal, no demo banner |
| `api-hygiene` | (automatic, last) zero unexpected console errors/warnings/pageerrors, zero unexpected `/api/` ≥400, zero `NG0*` — allow-list in `e2e/expected-noise.mjs` |

Artifacts: `e2e/shots/report.xml` (JUnit), `e2e/shots/live-sweep-report.json`
(counts, per-suite, info notes, full noise lists), `e2e/shots/fail-*.png`
(failure screenshots only, ≤25 files). The summary block prints PASS/FAIL,
## Safety rails (never relax these)

- Every database name must match `^azura_fe_e2e_[a-z0-9_]+$` and not be on the
  forbidden list (`localhostdb`, `azura_scratch`, `azura_prodcopy`, …) —
  `assertDbName()` guards every create/drop/migrate/loaddata path.
- The resolved `DATABASES['default']` is printed and read back **before** the
  first write (backend prompts/03 §3).
- The `:8000` dev backend and its database are never touched: this stack uses
  its own ports (`:8011`) and its own throwaway database.
- Teardown proves via `pg_database` that no `azura_fe_e2e_*` database remains
  and that `:8011`/`:4200` are released. Before proving, it sweeps strays left
  by a run that never tore down (every such name is prefix-guarded by
  `assertDbName()`); set `E2E_KEEP_STRAY_DBS=1` to leave them alone when a
  second run is deliberately in flight.
- The fixture accounts are throwaway local-only logins; `fixtures.json`
  carries their password hashes on purpose so `loaddata` is enough.

## Known-good quirks (baked into the harness — keep them)

- **Login happens on the backend origin first.** An app page load without a
  valid session triggers `readExpirationDate()` → countdown → forced logout
  that races the first navigation. `Runner.loginAs()` opens `:8011/healthz`
  and PUTs `/api/login` from there, avoiding the app JS entirely.
- **The :8000 bridge.** The dev app hard-codes `http://localhost:8000/api`
  (`computeBackendUrl`, a frozen contract). `attachPage()` rewrites
  `localhost:8000` → `localhost:<E2E_API_PORT>` at the request level. Cookies
  are port-independent on `localhost`, so the session survives the bridge.
- **The run-sheet route takes the numeric `code`, not the UUID** —
  `/experiments/sheet/1001/.` is the real URL shape (`+paramMap.get('id')`).
- `get-runsheet-data` is a **PUT** whose body is the raw code (e.g. `1001`).
- `new-runsheet` form controls are `updateOn: 'blur'` — every field needs a
  Tab/blur before it commits; the steps add button stays disabled until a
  category **and** a recipe are selected.
- Tool delete is two-step (trash → ~1 s → confirm) inside `section.az-card`;
  sample-type delete is immediate. The save button is the 2nd button in
  `.page-shell-actions`. Toasts: `app-notice-host .az-notice-danger|-success`.
- UI `previous_id` is 1-based (`submit()` sends `-1`); `ToolItem` has no
  `code`/`previous_id` columns — they derive via `step_id → header`.
- The gantt renders in `session.timezone()` (default `Europe/Amsterdam`) — the
  same zone `seed.py` stamps the DST item in, so the 1500-minute cell is
  reproducible.
- Lazy routes take seconds to compile on a cold `ng serve`; `visit()` retries
  once when its selector never appears.
- **The scheduling masters mount all three grids** (view / make-booking /
  edit-schedule) and switch them with `[hidden]`; the URL's case segment maps
  onto `view_mode` via `['view','add','edit']` (`switchViewMode`). So grid
  selectors are always scoped `<tag>:not([hidden])` (the `dom.mjs` helpers do
  it) and the booking grid is `/schedules/timeline/add/.`, not a `/booking/`
  path. Item overlays live in the row's OWN `.time-sch-section-wrapper` —
  hidden overlay copies contribute 0×0 containers to the document.
- **Focus is a condition, not a snapshot.** `dialog.directive.ts` defers the
  CDK trap (`Promise.resolve()` + `focusInitialElementWhenReady()`, which runs
  on `afterNextRender`), so `activeElement` right after the open can still be
  the opener. `assertDialogContract()` polls for it (budget
  `focusTimeoutMs`, default 6 s) and prints a focus trail when it fails — an
  instant read produced a false "focus moved outside" on a correct
  view-timeline fullscreen dialog.
- **Database reads after a write are conditions too.** The list re-renders
  before the POST/PUT commits; `Runner.waitForDbCount()` polls instead of the
  instant `dbCount()` that raced once in a full run.
- **CORS (corrected):** the dev flavour already answers a preflight for
  `http://localhost:4200` with `access-control-allow-credentials: true`
  (`dev.py` / `AZURA_CORS_ALLOWED_ORIGINS`; the doctor re-measures it when a
  backend is up). No proxy or header injection is needed in dev. The prod
  same-origin `/backend/api` shape is exercised proxy-first by `e2e:prod`.

## Prod-parity pass (`e2e:prod`, §F)

Reuses `dist/frontend` (build it with `npm run build`; `E2E_PROD_BUILD=1`
forces a rebuild), starts the real SSR server on `:4301` — which deliberately
404s `/backend/api` — and puts `e2e/proxy.mjs` on `:4300` mapping
`/backend/api/*` → the throwaway backend, like nginx does. The `origin` suite
then asserts: the same 26 routes render, `/backend/api` calls reach the
backend (the SSR 404 handler is proven not to answer), fixture data flows
through the proxy, and the service worker registers on a locale route (the SW
files are per-locale in the localized build; `registerWhenStable:30000` makes
this the slowest check — ~30 s). NOTE: it overwrites `e2e/shots/report.xml` —
run `e2e:live` last when CI artifacts matter.

## CI

`frontend-ci.yml` is untouched (typecheck, i18n, karma, build gates). The
live suite is **manual-only**: `.github/workflows/live-e2e.yml`
(`workflow_dispatch`) provisions its own postgres service container + a
generated `settings_local.py` (placeholder secrets; the four cookie literals
are READ from `src/app/app.environment.core.ts` so the doctor's cookie check 5
can never drift) + Chrome for Testing, then runs
doctor → up → live → (optional prod parity) → down with `if: always()`
teardown and artifact upload of `report.xml`, the JSON report and failure
screenshots. It is deliberately not a required check — see prompt 12 §H.
per-suite counts, and the slowest 5 checks.