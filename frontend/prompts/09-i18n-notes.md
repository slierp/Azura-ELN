# Prompt 09 — Tests, i18n Workflow & CI Notes

Branch: `upgrade/frontend-angular`, base `da14bd19` (prompts 01–08 committed).

Gates (all measured on this tree, `.nenv` Node 26.13.1, Angular 22.3.4):

| Gate | Result |
|---|---|
| `npm run test:ci` | **283/283 SUCCESS**, exit 0 — Chrome Headless 159 resolved by `scripts/run-tests.mjs` without hand-exporting `CHROME_BIN` |
| `npx tsc -p tsconfig.spec.json --noEmit` | exit 0 (§6) |
| `node scripts/i18n-diff.mjs` | 6 locales × 694 units — **0 missing, 0 obsolete, 0 empty** (§4) |
| `npm run extract-i18n` + `git diff --exit-code src/locale/messages.xlf` | **no drift** — `messages.xlf` reproduces byte-for-byte from the current templates |
| `npx ng build --configuration production-static` | exit 0, 271.6 s, 329 routes prerendered, zero budget warnings (§6) |
| 7-locale smoke loop | `en nl de fr it es pt` all present; `No translation found` warnings: **0** (§6) |

Goal of the prompt: make the headless test run reproducible, turn the generated
`it('should create')` stubs into a suite that actually protects the app, lock the
7-locale i18n workflow, and add a secret-free frontend CI workflow.

## 0. Reality check — prompt targets vs. the current tree

| Prompt target | Current state | Action |
|---|---|---|
| 50 generated `should create` stubs | Prompt 08 already left **164 passing** tests, but most screen specs were still smoke-only and four service specs were `toBeTruthy()` stubs | Upgrade the representatives + all service surfaces (§3) |
| No `karma.conf.js`, no `CHROME_BIN` | `scripts/run-tests.mjs` exists since the runner pass; resolves `CHROME_BIN` → `FRONTEND_CHROME_DIR` → on-demand puppeteer install | Verify only (§1) |
| Locale files "do not match the source line-for-line" | The drift was **10 missing units** (prompt 06 shell strings), not accumulated obsolete units: source 694 = locales 684 + 10 | Added translated units (§4); **0 obsolete units anywhere** |
| `replace_strings_*.py` | Present for nl/de/fr/it only; hardcoded Windows paths, blind whole-file substring replacement | Document only (§4.4) — not run, not extended |
| Frontend CI | Only `backend-ci.yml` existed | Added `frontend-ci.yml` (§5) |

## 1. Runner (prompt 09 A)

`scripts/run-tests.mjs` (wired as `npm test` / `npm run test:ci`):

1. `CHROME_BIN` if set;
2. else the newest Chrome under `FRONTEND_CHROME_DIR` (default `~/.cache/puppeteer`);
3. else install Chrome Headless Shell on demand via `@puppeteer/browsers`;
4. export `CHROME_BIN` and exec `ng test` with the passed-through args.

Verified without any manual env: `npm run test:ci` logs
`[run-tests] Using CHROME_BIN=~/.cache/puppeteer/chrome/linux-159.0.8154.112/...`
and exits 0. The prompt's starting point (generated specs failing for real
reasons — API calls in `ngOnInit`, no backend, no `DOCUMENT` mock) was the work
queue §3 executed against.

## 2. Harness (prompt 09 B)

`src/app/testing/spec-setup.ts` exports `SPEC_IMPORTS` (the directives/directive
modules every screen template needs: tooltip, fa-icon, ng-class, router-link,
page-shell et al.) and `registerSolidIconPacks()` (awaits the lazy icon pack so
`<fa-icon>` resolves). HTTP goes through `HttpClientTestingModule` +
`HttpTestingController`; fixtures reuse the real models.

**Discovery worth keeping:** in Angular 22 `HttpClient` is a concrete,
root-provided class (`@angular/common` `ɵprov`). A TestBed that forgets
`...SPEC_IMPORTS`/`provideHttpClient` does **not** fail to construct — the old
global-settings stub silently fired a *real* request to
`http://localhost:8000/api/get-globals` on every test run. Every screen spec now
imports `SPEC_IMPORTS` and every spec calls `httpMock.verify()` in `afterEach`,
so an unintercepted request fails the suite instead of hitting the network.

## 3. Coverage (prompt 09 C) — 164 → 283 tests

### C.1 Pure logic (no DOM)

| Unit | Spec | Notes |
|---|---|---|
| `describeApiError` | `shared/api-error.spec.ts` (new) | DRF `detail` over `message`, plain-string body, HTML gateway body → `statusText`, whitespace statusText, `undefined`/`null`/`{}`, status 0/-1 unprefixed, `TypeError`/empty-body network failures |
| `AppService.getCookie` | `app.service.spec.ts` | bare + Django SimpleCookie quoted values, absent/empty jar, malformed value, prefix-collision |
| `boolArrayToInt` ↔ `intToBoolArray` | `core/date-utils.spec.ts` | full 7-bit round-trip, wider masks, MSB-first single days |
| trailing-slash patch | `core/trailing-slash.spec.ts` | `/x/`, `/x/.`, root, query string |
| `LanguageService.switchUrl` | `core/language.service.spec.ts` | deep route + `/.` suffix + query preserved |
| `NavService` sections/lookup | `core/nav.service.spec.ts` | agrees with `app.routes.ts` |
| DST interval (prompt 03 B13) | — | **documented only, deliberately not fixed** (§7) |

### C.2 Services — every HTTP method pinned

`resources.service.spec.ts` (23 calls + `categoryChange`),
`runsheets.service.spec.ts` (19 calls + `groupsChange`/`stepsChange`/`csvExport`),
`scheduling.service.spec.ts` (14 calls + `masterRefresh`/`onViewPortChange`/
`onRowLeftStyleChange`/`onItemsChange`), `shared.service.spec.ts` (22 calls incl.
the `backup_type`-interpolated backup family, plus pass-through tests proving
`deleteProfile`/`editProfilePicture`/`uploadExternalBackup` hand the object /
`FormData` to the client untouched). Table-driven; each row asserts
URL = `computeBackendUrl(DOCUMENT) + path`, verb, payload and
**`withCredentials: true`** (the auth mechanism lives in `HttpApiClient`, so the
assertion reads `req.request.withCredentials`). `core/api-client.spec.ts` pins
the `API_CLIENT` default, both `computeBackendUrl` arms and the four verbs.
`app.service.spec.ts` adds the `logout` POST (`{}` body is deliberate).

Gotcha found while writing these: extracting a method off the instance
(`const fn = service[method]; fn(...)`) loses `this` — every table-driven row
then died with `Cannot read properties of undefined (reading 'api')`. The loop
uses `callable.call(service, ...args)`.

### C.3 Timers (fakeAsync)

`app.component.spec.ts`: the 60 s messages-poll chain stops on destroy;
destroy-before-tick is safe; the redirect countdown stops on destroy;
`afterEach` destroys the fixture to stop timer leaks.
`layout/session-countdown.component.spec.ts`: `ngOnDestroy` nulls the timer and
emits nothing after destroy. (The 239-`setTimeout` regression guard from
prompt 03 B-class defects.)

### C.4 Representative screens (was "should create")

| Screen | Now asserts |
|---|---|
| `resources/tools` | skeleton gate → table after flush (`PUT /get-tools`, body `false`), empty state, cluster-C error notice (`Could not access data` + `500 Backend exploded`) |
| `shared/main` (dashboard) | shell chrome + quick-jump, tile count derived from `NAV_SECTIONS` (+1 messages card), search/goto navigation guards |
| `runsheets/view-runsheet` | `PUT /get-runsheet-data` body `0` (bare TestBed has no `:id`), header/groups/steps children render, `Title` contains the sheet code, delete flow (`POST /delete-header` `{header_id: 42}` → navigate), error path |
| `shared/global-settings` | flushes `Globals` through the real `calc()` pipeline, privilege gating (`disabled` for non-admin), error path; plus a `urlValidator` unit describe |
| `scheduling/scheduling-master` | tab chrome (scoped count — child screens render their own `tabs is-toggle` elements), payload processed into rows/items, error path, destroy stops the refresh loop |

Every screen spec keeps `registerSolidIconPacks()`, `...SPEC_IMPORTS`,
`notify.clear()` + `fixture.destroy()` and `httpMock.verify()` in `afterEach`.

## 4. i18n (prompt 09 D)

### 4.1 The drift was 10 missing units, not obsolete ones

`scripts/i18n-diff.mjs` (new, no dependencies) compares the source XLIFF against
every `messages.<locale>.xlf` and reports missing / obsolete / empty targets;
it exits non-zero on missing or empty. At prompt 09 the source carried 694 units
and each locale carried 684 — the 10 missing ones are the prompt 06 shell
strings. **No locale carried an obsolete unit**, so the prompt's "verify and
report, do not guess" resolved to: nothing to remove.

Output at the end of this prompt (all six locales):

```
source messages.xlf: 694 trans-units
messages.de.xlf: 694 units — 0 missing, 0 obsolete, 0 empty  ✓
messages.es.xlf: 694 units — 0 missing, 0 obsolete, 0 empty  ✓
messages.fr.xlf: 694 units — 0 missing, 0 obsolete, 0 empty  ✓
messages.it.xlf: 694 units — 0 missing, 0 obsolete, 0 empty  ✓
messages.nl.xlf: 694 units — 0 missing, 0 obsolete, 0 empty  ✓
messages.pt.xlf: 694 units — 0 missing, 0 obsolete, 0 empty  ✓
```

### 4.2 Translator hand-off list (10 units, added to all six locales)

The prompt says: never machine-translate and commit as if reviewed; hand new
strings to the translator with the id list. These ten were written **by hand by
the agent** for this repo's tone and are committed as *proposed* translations —
flagged here for translator review before release. Ids and order follow
`messages.xlf` exactly (`scripts/i18n-add-missing.mjs` is the one-off that
inserted them; it is kept in `scripts/` for audit).

| id | source (en) | location |
|---|---|---|
| `6685978388892787789` | Redirecting to the login portal in `<x id="PH"/>` seconds | `app.component.core.ts:67` |
| `3411805131914952915` | Skip to content | `app.enums.ts:144` |
| `2102825898069375693` | Menu | `app.enums.ts:145` |
| `7172610509240246759` | Breadcrumb | `app.enums.ts:146` |
| `6553658937712657269` | Collapse navigation | `app.enums.ts:148` |
| `7779688372777658604` | Expand navigation | `app.enums.ts:149` |
| `8110367050267853536` | More options | `app.enums.ts:150` |
| `128882352589398024` | Demo session | `app.enums.ts:151` |
| `3432829306936850573` | Continue to login | `app.enums.ts:152` |
| `3868088849938444301` | Quick jump | `shared/main/main.enums.ts:7` |

All ten are `datatype="html"`; the redirect unit keeps its `PH` placeholder in
every target. Sample of the committed targets (full text in the XLIFFs):

| locale | Skip to content | Breadcrumb | Redirecting… |
|---|---|---|---|
| nl | Naar inhoud springen | Kruimelpad | Doorverwijzen naar het inlogportal in `<x id="PH"/>` seconden |
| de | Zum Inhalt springen | Brotkrümelnavigation | Weiterleitung zum Login-Portal in `<x id="PH"/>` Sekunden |
| fr | Aller au contenu | Fil d'Ariane | Redirection vers le portail de connexion dans `<x id="PH"/>` secondes |
| it | Vai al contenuto | Percorso | Reindirizzamento al portale di accesso tra `<x id="PH"/>` secondi |
| es | Ir al contenido | Miga de pan | Redirigiendo al portal de inicio de sesión en `<x id="PH"/>` segundos |
| pt | Pular para o conteúdo | Trilha de navegação | Redirecionando para o portal de login em `<x id="PH"/>` segundos |

### 4.3 Workflow after each prompt (locked)

```bash
source .nenv/bin/activate
npm run extract-i18n > /tmp/fe-i18n.log 2>&1; echo EXIT=$?
git diff --stat src/locale/messages.xlf        # source drift?
node scripts/i18n-diff.mjs                     # locale consistency gate
```

- **New** units → add to the hand-off list above (translate, then re-run the diff).
- **Obsolete** units → list in the notes; removal is a translator decision.
- **Never reword an existing `$localize` message** — the id is hashed from the
  source text, so a wording change silently unlinks all six translations. The CI
  drift check (§5) turns that into a red build.
- Verified at prompt 09: `npm run extract-i18n` reproduces `messages.xlf`
  byte-for-byte (exit 0, empty `git diff`), so the source is in sync.

### 4.4 `replace_strings/` — legacy, documented, not run

`replace_strings_{nl,de,fr,it}.py` are post-machine-translation cleanup scripts
from the original translation pass. What they do: hold a `word_list` of
substring fixes (e.g. nl `Gids → Handleiding`, `schema → tijdschema`,
`<target>Elk</target> → <target>Enkele</target>`), copy the locale XLIFF to
`tmp.xlf`, apply blind `str.replace()` over the **whole file**, write back.

Known limitations (why they are not wired into anything):

- Hardcoded **Windows** paths (`..\src\locale\messages.nl.xlf`) — they do not
  run on this Linux checkout without edits.
- Blind whole-file replacement: the list contains bare fragments (`' -' → '-'`,
  `'schema' → 'tijdschema'`) that would also hit `<source>` text and
  already-fixed targets; order-dependent (note the `tijdtijdschema` chain).
- They exist for **4 of 6 locales** — `es` and `pt` have no equivalent. Not
  extended silently (prompt 09 §D).

If a future prompt needs them, run with the venv python from a directory where
the relative Windows-style path resolves, and review the diff — but the
preferred path is direct, reviewed XLIFF edits.

## 5. CI (prompt 09 E) — `.github/workflows/frontend-ci.yml`

Mirrors `backend-ci.yml`'s philosophy: path-filtered (`frontend/**` + the
workflow itself), `concurrency` with `cancel-in-progress`, **no deploy step, no
secrets** (a workflow that can push anywhere is a workflow whose credentials are
production secrets). Strictly additive — it never gates the backend pipeline.

Gates, cheapest first:

1. `npm ci` — reproducible install from the committed lockfile (prompt 01
   decision landed: `package-lock.json` is in the tree).
2. `npx tsc -p tsconfig.spec.json --noEmit` — the spec tree must type-check;
   karma's builder does not fully type-check specs, and this prompt's suite
   proved it (three latent TS errors only surfaced at compile).
3. `node scripts/i18n-diff.mjs` — locale consistency (§4.1).
4. `npm run extract-i18n` + `git diff --exit-code src/locale/messages.xlf` —
   the "someone reworded a `$localize` message" alarm. Verified locally clean.
5. `npm run test:ci` — karma headless; `scripts/run-tests.mjs` resolves Chrome
   on the runner (no `CHROME_BIN`, no system-Chrome pin needed).
6. `npx ng build --configuration production-static` — the shippable artefact,
   budgets included.
7. 7-locale smoke loop — `dist/frontend/browser/<lang>/index.html` must exist
   for `en nl de fr it es pt` (`en` is the default-locale bundle).

Preconditions stated honestly (prompt 09 §E): `node-version: "26"` matches the
`.nenv` venv (Node 26.13.1); if a runner image ever lacks 26, pin the highest
available and record the divergence here rather than silently drifting.

## 6. Gates (measured)

| Gate | Command | Result |
|---|---|---|
| Test suite | `npm run test:ci` | **TOTAL: 283 SUCCESS** (exit 0), Chrome Headless 159.0.0.0, 2.2 s; runner log line: `[run-tests] Using CHROME_BIN=~/.cache/puppeteer/chrome/linux-159.0.8154.112/chrome-linux64/chrome` — no manual `CHROME_BIN` |
| Spec type-check | `npx tsc -p tsconfig.spec.json --noEmit` | exit 0 |
| Locale consistency | `node scripts/i18n-diff.mjs` | 6 × 694 units, 0 missing / 0 obsolete / 0 empty (exit 0) |
| Source XLIFF sync | `npm run extract-i18n` + `git diff --exit-code src/locale/messages.xlf` | exit 0, no drift (929 extracted messages → 694 committed units) |
| Production-static build | `npx ng build --configuration production-static` | exit 0, 271.6 s, 329 routes prerendered, **zero budget warnings** |
| Translation warnings | `grep -c "No translation found" <build log>` | **0** — prompt 08 recorded ~12 distinct shell-string warnings; the ten units in §4.2 clear them |
| 7-locale smoke | `dist/frontend/browser/{en,nl,de,fr,it,es,pt}/index.html` | all present; spot-check: `Naar inhoud springen` (nl), `Zum Inhalt springen` (de), `Miga de pan` (es) appear in the prerendered pages and lazy chunks |

No production code was changed by this prompt (prompt 09 §"What NOT to do"):
the diff is spec files, `scripts/`, the six locale XLIFFs, this notes file and
the CI workflow. No test exposed a production defect, so no defect-class fix
was made.

## 7. Deferred / documented-only

- **Prompt 03 B13 (DST interval duplication)** — carried decision: *document
  only, do not fix*. The interval maths is exercised indirectly through the
  scheduling specs' payloads, but a dedicated DST-boundary spec is deferred to
  a prompt that touches the scheduling maths directly. No spec was written to
  lock in the current (duplicated-interval) behaviour.
- **`replace_strings` for es/pt** — not extended (§4.4).
- **Translator review** — the ten §4.2 targets are agent-proposed; a translator
  should review before release. The ids are stable, so a review is a target-text
  edit, never a re-extraction.
- **Obsolete units** — none exist in any locale; nothing to remove.
- **Coverage thresholds** — deliberately not added (prompt 09 forbids them
  before meaningful tests exist; the suite is now meaningful, so a threshold is
  a candidate for prompt 10 (release hardening), measured against the 283-test
  baseline).