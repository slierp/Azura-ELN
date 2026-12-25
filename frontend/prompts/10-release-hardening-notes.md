# Prompt 10 — Release Hardening & Verification Notes (`frontend`)

Working document behind `prompts/10-release-report.md`. Everything here traces to a
command output or a log file; nothing is from memory. Logs live in `/tmp/fe-rel-*.log`,
the browser probe in `/tmp/fe-rel-smoke.mjs`, screenshots in `prompts/screenshots/`.

## A. Build & configuration matrix

Round 1 (pre-hardening) and round 2 (post-fix, this commit) both green:

| Gate | Command | Round 1 | Round 2 |
|---|---|---|---|
| prod | `npm run build` | EXIT=0, 375 s | EXIT=0 (`/tmp/fe-rel-prod2.log`), EXIT=0 again with VERSION 1.35 (`/tmp/fe-rel-prod3.log`) |
| static | `ng build --configuration production-static` | EXIT=0 | EXIT=0 (`/tmp/fe-rel-static2.log`) |
| dev | `ng build --configuration development` | EXIT=0 **but 140 × NG0955** | **EXIT=0, 0 × NG0955** (`/tmp/fe-rel-dev2.log`) |
| tests | `npm run test:ci` | 283/283 SUCCESS | **283/283 SUCCESS** (`/tmp/fe-rel-test2.log`, TEST2_EXIT=0) |
| i18n | `npm run extract-i18n` + `scripts/i18n-diff.mjs` | 0 / 6×694 units, 0 missing / 0 obsolete / 0 empty | **exit 0 / 6 catalogs × 694, 0 missing / 0 obsolete / 0 empty** (`/tmp/fe-rel-i18ndiff2.log`) |

Initial payload (round 2, `/tmp/fe-rel-prod2.log`): 1.27 MB raw / 185.11 kB transfer
(`styles-ED65FD3K.css` 706.27 kB, `main-LPBXPWBS.js` 530.34 kB, `polyfills` 34.67 kB);
icon pack stays lazy (`chunk-DwZCZy7N.js` 985.10 kB); **0 budget warnings, 0 errors**.

Artefact assertions (round 2, script `/tmp/fe-rel-artifacts.sh` + `/tmp/ngsw-assert.mjs`):

- prerendered pages: `find dist/frontend/browser -name index.html | wc -l` → **168** =
  24 routes × 7 locale dirs (source `en` + 6 target catalogs nl/de/fr/es/pt/it, 24 each);
- `ngsw.json` present in every locale; `app` asset group = **55 URLs, prefetch**, incl.
  `/en/main-*.js`, `/en/polyfills-*.js`, `/en/styles-*.css`; `index: /en/index.csr.html`;
  `navigationRequestStrategy: performance`; **`dataGroups: 0`**; **0 `/backend|api` URLs
  in any precache group** → the SW can never serve API answers from cache;
- theme reached the browser: `styles-ED65FD3K.css` contains `--az-primary`,
  `--az-on-primary` and `.az-table` (prompt 05 contract survived the build);
- SW hash changes when content changes: `/tmp/ngsw-A.json` (prod2) vs
  `/tmp/ngsw-B.json` (prod3, after the VERSION 1.34→1.35 bump): **changed** —
  `main-LPBXPWBS.js` → `main-3UVCT4H3.js`; `styles-ED65FD3K.css` unchanged because
  the styles content did not change (hash follows content, not the build).

**NG0955 root cause (fixed).** `automatic-update.component.html:178` tracked the day
names themselves (`@for(day of day_names; track day)`). `day_names` holds single-letter
weekday labels, so every locale with repeated letters produced duplicate keys — exactly
the key sets in `/tmp/fe-rel-dev.log`: en `T@1,3 S@5,6`, nl `D@1,3 Z@5,6`, fr/de
`M@1,2` / `M@0,2 D@1,3`, pt `S@0,4 Q@2,3`. Fixed to `track $index` (the pattern the
sibling `create-schedule.component.html:317` already used). Round-2 dev build: **0 × NG0955** (was 140).

## B. Runtime flows

Probe: `/tmp/fe-rel-smoke.mjs` (headless Chrome via `puppeteer-core`, SSR server on
:4000, static-demo config — no backend reachable on :8000, see §G).

Round 1: 4/7 flows passed. Triage of the three failures + the two weak passes:

| Flow | Round-1 observation | Verdict | Action |
|---|---|---|---|
| B4 print | `navHidden=false` under emulated print media although `.side-nav` carries `.noprint` | **app defect** | component CSS (`.side-nav{display:flex}`) is injected after the global sheet and wins the equal-specificity tie → `styles.css` print block now `.noprint{display:none!important}` |
| D | `liveRegions=0` on an idle dashboard | **app defect** | the `aria-live="polite"` container only rendered together with its content; a live region that appears with its content is not reliably announced → `notice-host.component.html` now renders the container unconditionally (spec updated: empty live region stays in the DOM) |
| B7 | offline `fetch('/backend/api/get-globals', {cache:'force-cache'})` returned 200 | **probe + server defect** | the SSR catch-all answered *any* GET (incl. `/backend/api/*`) with 200 HTML and no cache headers → browser heuristically cached it. `server.ts` now 404s `/backend/api/*` and sends `Cache-Control: no-store` on SSR output; probe now also fetches a never-seen `/backend/api/probe-never-*` URL offline |
| B3 | "no add button near input", "notice still visible" | **probe bug** | the add button sits in a sibling `.control` of the same `.field`; the `.az-notice` selector matched the page-header demo banner; switches/trash only exist inside the per-row customization editor | → probe: `closest('.field')`, notices scoped to `app-notice-host .notice-host-item`, edit opened via `fa-icon[icon="pen"]` first |
| B4 | "no `experiments/sheet/…` link" | **probe bug** | list rows navigate via `(click)="gotoHeader(code)"` on `<tr>`, not via `<a routerLink>` | → probe clicks the first visible `tbody tr`; step header = `.menu-label.is-size-5`; filter step added (`input[formcontrolname="search"]` + magnifying-glass button) |
| B5 | "no gantt cells found" | **probe bug** | the gantt grid is `.time-sch-table` / `.time-sch-item`; `view-schedule` has **no booking dialog** — the documented interactions are the resource-row items modal (`showResource`) and mousedown/up period resize | → probe counts `.time-sch-table`, clicks `.time-sch-section` → expects `.modal-card.az-dialog`, closes via the background |
| D | skip link not focused by first Tab | **probe bug (suspected)** | focus was left inside the drawer test before the Tab | → probe adds `bringToFront()` + `blur()` + an activeElement diagnostic (`tabDebug`) |

Round 2: 4/7 (B4 and B5 fixed by the probe-selector work; B3/B7/D still failing).
Triage of round 2 (diagnostic probe `/tmp/fe-rel-diag.mjs`):

| Flow | Round-2 observation | Verdict | Action |
|---|---|---|---|
| B3 | confirm button never appeared within 600 ms | **probe bug** | `askConfirmDelete()` reveals the danger button after a 1000 ms `setTimeout` → probe now waits 1600 ms |
| B7 | offline fetches "responded 404" instead of failing | **probe criterion + Chromium limitation** | `navigator.onLine=false` and the SW controls the page, but the SW's own network fetch still reaches the live server (CDP offline emulation does not block SW-initiated requests). The 404 body is the demo server's `{"error":"API not served by the frontend demo server"}` — i.e. the SW fabricated nothing; precached `/en/` still serves 200 offline. Criterion now: any non-2xx (or genuine network failure) for API paths passes; a cached/fabricated 2xx would fail |
| D | first Tab landed on BODY | **probe bug** | the Tab test raced app bootstrap (`.skip-link` not rendered yet). Diagnostic with `waitForSelector('app-side-nav')` showed `tab1 = A.skip-link` → probe now waits for `.skip-link` before the Tab test |

Round 3 (`/tmp/fe-rel-flow3.log`, PROBE3_EXIT=0): **7/7 flows PASS**.
B3 `delete=asked/confirmed; notice-after-delete=yes; auto-dismiss=dismissed`;
B4 print `navHidden=true`, body white/black; B5 `gantt=tables=6; rows/cells=108; resource-modal` open/close;
B7 `sw-registered=true`, offline shell served from precache, API answers never fabricated;
D `tabDebug=A.skip-link`, `skipEnterFocusesMain=true`, `liveRegions=1`, drawer `aria-modal=true` + Escape-closes, no horizontal scroll at 390/768/1024/1440.
Screenshots regenerated in `prompts/screenshots/`.

## C. Static review greps (target → measured)

| Check | Target | Measured (round 2) |
|---|---|---|
| `err.error.detail` | 0 | 0 |
| static `checked=` | 0 | 0 |
| colour literals in `src/app/**/*.css` | 0 | 1 found → **fixed**: `app.component.css` skip-link `#ffffff` → `var(--az-on-primary)`; now 0 |
| theme-fighting modifiers | 0 | 0 |
| `tooltip-example` dead styles | 0 | 0 |
| icon pack in initial JS (`helicopter`) | 0 | 0 |
| `: any` | ≤ prompt-04 figure (183) | **128** (same metric both ways: `grep -rc ': any' src/app` summed = `grep -rn … src \| wc -l` = 128) |
| TODOs | 0 or listed | 2, both the recorded DST edges (03 B13): `scheduling-master.component.ts:245`, `gantt-chart.component.ts:254` — listed in the report |
| `[innerHTML]` | 5 reviewed | 5: four are `\| linky`; the fifth (`eventlog.component.html:59`) is `printTimeNeeded(run_time)` which parses the duration with `split(':').map(Number)` and re-emits only numbers (`1h 2m 3s`, `-`, `∞`) — **no raw user input interpolated**, left as-is per the prompt's rule |

## D. Accessibility & responsiveness

Round 1: drawer `role="dialog"` + `aria-modal="true"` + Escape-closes ✓; no horizontal
scroll at 390/768/1024/1440 ✓; `aria-current` present on breadcrumbs/nav; contrast
targets from prompt 05 step 7 (15/15 PASS) re-checked against the final palette — the
palette is unchanged since prompt 05 except the skip-link token fix above.
Round-1 failures (skip-link Tab, live regions) are addressed in the §B triage.
Round 3: **PASS** — skip link is the first Tab stop and Enter moves focus to `#main`
(`tabindex="-1"`); `liveRegions=1` (the unconditional notice-host container); drawer
`role="dialog"` + `aria-modal="true"` + Escape-closes; `aria-current` on nav/breadcrumb;
no horizontal scroll at 390/768/1024/1440.

## E. Operations notes (stated, not implemented silently)

- `src/app/app.environment.core.ts` still embeds `COOKIE`/`COOKIE_VALUE*` constants —
  client-side UX gating only. Prompt 03 B12 finding stands: the backend does not
  enforce these cookies; treat them as UX affordances, never as security.
- Deployment: served at `/`, `baseHref` unchanged, the nginx/portal `/.` trailing-slash
  contract, SW `ngsw-worker.js` "two refreshes" update behaviour, prerendered pages are
  per-locale files (24 routes × 7 locale dirs).
- New in this prompt (`server.ts`): the demo SSR server returns **404 for `/backend/api/*`**
  (nginx proxies the API in production; the demo server must not fake API answers) and
  sends **`Cache-Control: no-store`** on all SSR output. Static asset headers are unchanged
  (`.html` → `no-cache`, hashed assets → `1y`).
- CSP/HSTS: nginx-side task, out of scope here.

## F. Documentation

- `README.md` rewritten (stock CLI text replaced): purpose, portal/backend relationship,
  `/.` URL convention, `.nenv`, run/build/test/i18n commands, measured budgets, theming
  contract, layout, CI, pointer to this `prompts/` series and the release report.
- `src/themes/README.md` verified current — the contract table already records the
  `bulma-switch` removal and the `.az-table` upstreaming (frontend → theme → copied back);
  no change needed.
- `environment.VERSION` bumped **1.34 → 1.35** in `src/app/app.environment.core.ts`
  (side-nav shows it); mentioned in the release report per the DoD.

## G. Not verified / deferred (stated, not faked)

- **Live-backend session behaviour (B6)**: no backend reachable on `http://localhost:8000`
  during this run. Countdown ticks, warning/danger thresholds, expiry modal + `/portal`
  redirect and logout cookie clearing remain **unverified**; they need a live `../backend`.
- B16 hand-rolled modals without Escape handling: inventory recorded in prompt 03, deferred.
- DST TODOs (2): recorded with accepted-impact note in prompt 03 B13.