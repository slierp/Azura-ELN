# Azura-ELN — `frontend`

The authenticated workspace of the **Azura Electronic Lab Notebook**: run sheets
(experiments), facilities (materials, equipment, operators, qualifications), and
equipment scheduling with a gantt timeline.

Angular **22.3** standalone app (TS 6.0, zone.js 0.15) with **SSR + prerender +
service worker** and **7 locales** (en source + nl/de/fr/it/es/pt via
`$localize` / XLIFF catalogs in `src/locale/`).

## Relationship to `portal` and `backend`

- **`portal`** (sibling app) owns login / register / password reset and redirects
  here once authenticated. `frontend` redirects back to `/portal` when the session
  expires.
- **`backend`** (sibling Django app) is the only data source: the API base URL is
  `http://localhost:8000/api` in dev and `${origin}/backend/api` in production
  (nginx proxies `/backend/api`). Every request uses `withCredentials: true`;
  session cookies (`expiration`, `environment.COOKIE`) drive the session
  countdown and auto-logout. The cookie privilege values are **client-side UX
  gating only** — the backend verifies signed JWT claims on every privileged
  endpoint.
- **URL convention:** route paths end in `/.` (e.g. `schedules/schedule/.`) and
  `src/app/core/trailing-slash.ts` patches `Location.stripTrailingSlash` — the
  backend/nginx expect those URLs. Do not "fix" the convention; centralise
  changes in that module (16 specs pin its behaviour).
- Both apps share the **Azura design theme** in `src/themes/` — see
  [`src/themes/README.md`](src/themes/README.md) for the token contract.

## Environment

The project ships its own Node environment (`.nenv`, Node 26.13.1). Activate it
before **every** npm/ng command:

```bash
cd frontend
source .nenv/bin/activate
node --version   # v26.13.1
```

Never use the system node or nvm. `package-lock.json` is committed — use
`npm ci` for reproducible installs (CI does this).

## Run

```bash
npm start                                    # ng serve (dev, live backend expected on :8000)
ng serve --configuration development-static  # dev with the built-in demo fixtures
```

The **static demo** needs no backend: `fileReplacements` swap
`app.config.ts → app.config.static.ts` (provides `StaticApi` behind the
`API_CLIENT` token; fixtures in `src/app/core/static/`) and
`app.environment.ts → app.environment.static.ts` (the `STATIC` flag that drives
the "Demo version" banner and the neutral session chip).

## Build

```bash
npm run build                                       # production: SSR + prerender + SW, 7 locales
npx ng build --configuration production-static      # production demo build (StaticApi fixtures)
npx ng build --configuration development            # fast inner-loop build
npm run serve:ssr:frontend                          # run the built SSR server (port 4000)
```

Bundle budgets are **measured** (initial 1.4 MB warn / 1.7 MB error; per-component
CSS 3 kB warn / 4 kB error) and applied to both production configurations — a
regression fails the build. The FontAwesome icon pack and every route component
are lazy chunks; the initial payload is ~1.27 MB raw / ~185 kB transfer.

Prerendered output: `dist/frontend/browser/<locale>/…` with per-route
`index.html` files; `ngsw.json` + `ngsw-worker.js` per locale. Deployment
assumptions: served at the origin root (`baseHref` unchanged), nginx routes
`/<locale>/*` to that locale's SSR bundle and proxies `/backend/api` separately;
the service worker needs its usual "two refreshes" to activate an update.

## Tests

```bash
npm run test        # karma headless (scripts/run-tests.mjs resolves Chrome automatically)
npm run test:ci     # --watch=false --browsers=ChromeHeadless --no-progress
npx tsc -p tsconfig.spec.json --noEmit   # spec type-check
```

`scripts/run-tests.mjs` resolves `CHROME_BIN` → `FRONTEND_CHROME_DIR` →
on-demand Chrome Headless Shell install, so no manual Chrome setup is needed.

## i18n

```bash
npm run extract-i18n          # regenerates src/locale/messages.xlf from the source
node scripts/i18n-diff.mjs    # locale consistency gate (missing / obsolete / empty targets)
```

Workflow rules (details in `prompts/09-i18n-notes.md`):

- Never reword an existing `$localize` message — ids are hashed from the source
  text, so a reword silently unlinks all six translations (CI turns that red).
- New strings go to the translator hand-off list; machine translation is never
  committed as if reviewed.
- `replace_strings/` holds legacy post-machine-translation cleanup scripts
  (nl/de/fr/it only, Windows paths, blind whole-file replacement). Documented,
  **not run** — prefer direct, reviewed XLIFF edits.

## Theming

All styling flows through the `--az-*` token contract in `src/themes/`
(`_tokens.css` is the single source of truth; `azura-theme.css` maps Bulma 1.0
onto the tokens; `utilities.css` carries the `.az-*` component vocabulary;
`overrides.css` is the consumer-side override layer). Re-skinning means
overriding tokens, never editing feature templates. See
[`src/themes/README.md`](src/themes/README.md).

## Project layout

- `src/app/core/` — cross-cutting services: session, nav model, notifications,
  refresh guard, icon registry, trailing-slash patch, typed API client +
  static demo fixtures, date utils, API-error helper.
- `src/app/layout/` — the app shell: side nav, topbar, mobile drawer, page
  shell, notice host, session countdown, empty state, skeleton table.
- `src/app/shared/`, `resources/`, `runsheets/`, `scheduling/` — feature areas.
- `src/app/ui/` — hand-rolled tooltip directive.
- `prompts/` — the numbered rebuild series (00–10) with per-prompt notes and
  the release report (`prompts/10-release-report.md`).

## CI

`.github/workflows/frontend-ci.yml` (path-filtered, secret-free): `npm ci` →
spec type-check → i18n diff → extract-i18n drift gate → karma → production-static
build → 7-locale artifact smoke.