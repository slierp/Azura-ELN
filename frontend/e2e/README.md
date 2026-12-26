# e2e — live-backend functional sweep

A Puppeteer harness that drives the **running app** (`ng serve` + the Django
backend) and asserts real rendered behaviour across all 26 routes: component
mounts, fixture data visibility, gantt geometry + prev/next windowing, dialog
a11y attributes, quickjump navigation, privilege gating, and logout cookie
clearing. It complements the Karma unit suite (which mocks HTTP) — this file is
the only test that exercises the real wire contract.

## Prerequisites

1. **Backend running** on `http://localhost:8000` (dev flavour — it whitelists
   `http://localhost:4200` for CORS, so no proxy is needed):
   ```sh
   cd ../backend && .venv/bin/python manage.py runserver 8000
   ```
2. **Cookie alignment** — the frontend reads privilege state from the cookie
   literals in `src/app/app.environment.core.ts` (`COOKIE`,
   `COOKIE_VALUE_ADMIN`, …). The open-source `settings_local.py` ships with
   *different* literals, so client-side privilege gating silently fails.
   Mirror the frontend values into `backend/backend/settings_local.py` before
   logging in (existing sessions with old values are stale — log in again).
3. **Fixture data** — `fixtures.json` is a Django dumpdata file (34 objects:
   2 users FEPA/FEUB, sample types, categories, recipes, tools,
   qualifications, 2 run-sheet headers with codes 1001/1002 + groups/steps,
   scheduled items **stamped relative to load time**, event-log rows,
   messages). Load into a disposable dev DB:
   ```sh
   cd ../backend && .venv/bin/python manage.py loaddata <path-to>/e2e/fixtures.json
   ```
   Note: the two accounts (`fe-probe@azura.local` / `Probe!2026tmp`,
   `fe-user@azura.local` / `User!2026tmp`) are throwaway local-only logins;
   the JSON contains their password hashes on purpose so `loaddata` is enough.
   Scheduled items were exported on 2026-12-26; the gantt "items today" checks
   need rows in the current day — re-create or shift `ToolItem`/`WaitItem`
   start/stop if running much later.
4. **Chrome** — `puppeteer-core` is a devDependency (no bundled browser).
   Point `E2E_CHROME` at any Chrome/Chromium binary.

## Running

With backend + `ng serve --port 4200` up:

```sh
npm run e2e:live            # or: node e2e/live-sweep.mjs
```

Output: per-check console summary and a JSON report (`pass`, `fail`,
`consoleErrors`, `apiErrors`, `info`) in `e2e/shots/live-sweep-report.json`,
plus screenshots in `e2e/shots/`.

### Env overrides

| Var | Default | Purpose |
|---|---|---|
| `E2E_FRONTEND` | `http://localhost:4200` | app under test |
| `E2E_BACKEND` | `http://localhost:8000` | Django origin (login + cookies) |
| `E2E_CHROME` | puppeteer-cache Chrome 159 | browser binary |
| `E2E_SHOTS` | `e2e/shots` | screenshots + report dir |
| `E2E_ADMIN_EMAIL/PASS` | fixture FEPA creds | admin pass |
| `E2E_USER_EMAIL/PASS` | fixture FEUB creds | plain-user pass |

## Known-good quirks (baked into the harness — keep them)

- **Login happens on the backend origin first.** Any app page load *before* a
  valid session triggers `readExpirationDate()` → 4 s countdown → forced
  logout/redirect, racing the first navigation. Opening `:8000` and PUTting
  `/api/login` from there avoids the app JS entirely.
- **The run-sheet route uses the numeric `code`, not the UUID** —
  `view-runsheet.component.ts` does `+paramMap.get('id')`; a UUID becomes
  `NaN` and the backend answers 400. `/experiments/sheet/1001/` is the real
  app URL shape.
- `get-runsheet-data` is a **PUT** whose body is the raw code (e.g. `1001`),
  not a JSON object.
- Gantt item blocks are `.time-sch-item` (not `.item`); the shared-backups
  page mounts `app-shared-backups` (not `app-backups`).
- Lazy routes can take a few seconds to compile on a cold `ng serve`;
  `visit()` retries once and the schedule route gets a longer settle time.
