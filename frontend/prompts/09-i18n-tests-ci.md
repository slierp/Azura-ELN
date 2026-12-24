# Prompt 09 — Tests, i18n Workflow & (optional) CI

## Objective
Turn the 50 auto-generated `*.spec.ts` files into a suite that actually protects the app,
make the headless test run reproducible in this environment, and lock the 7-locale i18n
workflow so future prompts cannot silently drift a translation.

## Why the current suite is not usable
- **50 spec files**, all generated `it('should create')` with `fixture.detectChanges()`.
  These components call the API in `ngOnInit`, read `localStorage`/cookies and inject
  `DOCUMENT` — with no backend and no mocks they cannot pass.
- `npm run test` is bare `ng test`; there is **no `karma.conf.js`** and no `CHROME_BIN` in the
  environment, so karma cannot start. Chrome for Testing 159 is already installed at
  `~/.cache/puppeteer/chrome/linux-159.0.8154.112/chrome-linux64/chrome` (portal installed it).

## A. Make the runner work (mirror portal)
- Add `scripts/run-tests.mjs` following `../portal/scripts/run-tests.mjs`: resolve Chrome from
  `CHROME_BIN` if set, else `FRONTEND_CHROME_DIR` (default `~/.cache/puppeteer`), else install
  on demand; export `CHROME_BIN`; then run ng test. Wire it as
  `"test": "node scripts/run-tests.mjs"` and keep
  `"test:ci": "node scripts/run-tests.mjs --watch=false --browsers=ChromeHeadless --no-progress"`.
- Prove it runs:
  ```bash
  source .nenv/bin/activate
  CHROME_BIN=~/.cache/puppeteer/chrome/linux-159.0.8154.112/chrome-linux64/chrome \
    npx ng test --watch=false --browsers=ChromeHeadless > /tmp/fe-test1.log 2>&1; echo EXIT=$?
  ```
  Expect the generated specs to **fail for real reasons** — that is the starting point, and
  the failure list is your work queue (paste the summary into the notes).

## B. A test harness that fits this app
Create `src/app/test-utils.ts` (or `testing/`) exporting a helper that configures a TestBed with:
- `provideHttpClient(withTestingInterceptors())` / `HttpTestingController`,
- `RouterTestingHarness` or a stub `Router` + `ActivatedRoute` (routes use `:id` params),
- a mock `SessionService`/`LanguageService` (cookie + localStorage free),
- the icon registration (so `<fa-icon>` resolves), and
- `FontAwesome`/tooltip/notice directives as-is (they are real and cheap).
Every screen spec then: render → flush the expected HTTP calls with fixture payloads →
assert the rendered rows/actions. Keep fixtures small and typed (reuse the models).

## C. What to actually test (prioritised, not coverage theatre)
1. **Pure logic introduced by prompts 03/04** (fast, no DOM):
   `describeApiError` (JSON body, string body, empty body, gateway HTML, unknown shape —
   these were the 72 crash sites), cookie reader (`getCookie` with malformed/expired/absent
   values), `boolArrayToInt` ↔ `intToBoolArray` round trip (`week_days` = 127 and short
   arrays), the trailing-slash patch (`/x/`, `/x/.`, root, with query string),
   `LanguageService.switchUrl` (deep route + `/.` suffix + query preserved),
   `NavService` (sections/lookup agree with `app.routes.ts` paths), the DST interval
   calculation from prompt 03 B13 across a DST boundary.
2. **Services**: URL/verb/payload per method with `HttpTestingController` — one test per
   service asserting `withCredentials` is present (it is the auth mechanism).
3. **Timer behaviour** with `fakeAsync`/`tick`: a notice set at `t=0` is gone after
   `FAIL_NOTICE_MS`; destroying the host **before** the tick throws nothing and writes nothing
   (this is the regression guard for the 239 `setTimeout` sites); the shell's messages poll and
   countdown stop on destroy.
4. **Screen smoke tests** for one representative screen per area (dashboard, a CRUD page,
   view-runsheet, scheduling master, global settings) asserting the shell chrome, the empty
   state and the error notice path.
5. Delete or rewrite any spec that asserts behaviour the earlier prompts removed — never keep
   a spec by weakening it to `expect(true)`.

## D. i18n: protect the 7 locales
Facts: `src/locale/messages.xlf` (source, 5771 lines) plus `messages.{nl,de,fr,it,es,pt}.xlf`
(6468 lines each — **the locale files do not match the source file line-for-line**, which
means obsolete units accumulated; verify and report, do not guess).
- Workflow after each prompt:
  ```bash
  source .nenv/bin/activate
  npm run extract-i18n > /tmp/fe-i18n.log 2>&1; echo EXIT=$?
  git diff --stat src/locale/messages.xlf          # what drifted?
  ```
  **New** units → add to the hand-off list for the translators. **Obsolete** units → list them
  in the notes (removal is a translator decision, not an agent's).
- Add `scripts/i18n-diff.mjs` (no new dependencies): parse `messages.xlf` and each locale file,
  print per-locale counts of missing / obsolete / total units, and exit non-zero when a locale
  is missing units *that the app now renders*. This makes "the Italian build shows English" a
  build-time signal rather than a user complaint.
- **Never reword an existing `$localize` message** — the id is hashed from the source text, so
  a wording change silently unlinks all 6 translations. If wording genuinely must change, do it
  in a dedicated commit, and mark the affected ids in the hand-off list.
- `replace_strings/replace_strings_{de,fr,it,nl}.py` are the existing post-machine-translation
  cleanup scripts (wording fixes like `Gids → Handleiding`). They exist for 4 of the 6 locales:
  document them in `prompts/09-i18n-notes.md` (what they rewrite, how to run them with the
  venv python) and note that `es`/`pt` have no equivalent — do not silently extend them.
- Locale smoke test on the built output: for each of the 7 locale folders, assert
  `dist/frontend/browser/<lang>/index.html` exists and that a known translated string appears
  (e.g. the dashboard section label), so a missing/broken locale cannot ship:
  ```bash
  for l in en nl de fr it es pt; do
    test -f dist/frontend/browser/$l/index.html && echo "$l ok" || echo "$l MISSING"
  done
  ```

## E. Optional but recommended: a frontend CI workflow
There is **no CI for `frontend`** (root `.github/workflows/` contains only `backend-ci.yml`).
Mirror that file's philosophy — no deploy step, no secrets, path-filtered — in
`.github/workflows/frontend-ci.yml`:
```yaml
on:
  push:    { paths: ["frontend/**", ".github/workflows/frontend-ci.yml"] }
  pull_request: { paths: ["frontend/**", ".github/workflows/frontend-ci.yml"] }
concurrency: { group: frontend-ci-${{ github.ref }}, cancel-in-progress: true }
jobs:
  frontend:
    defaults: { run: { working-directory: frontend } }
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with: { node-version: "26", cache: "npm", cache-dependency-path: frontend/package-lock.json }
      - run: npm ci
      - run: npm run build
      - run: npm run test:ci
      - run: npm run extract-i18n && git diff --exit-code src/locale/messages.xlf
```
Preconditions to state honestly in the notes: `npm ci` needs the lockfile decision from
prompt 01 to have landed, and `node-version: "26"` must be available on the runner image (if
not, use the highest available and record the divergence from `.nenv`). Keep the workflow
strictly additive — it must not gate the backend pipeline.

## What NOT to do here
- No production-code changes except where a test exposes a real defect (then fix it and say so
  in the notes, tagging which prompt-03 defect class it belongs to).
- Do not machine-translate and commit locale content as if it were reviewed; hand new strings
  to the translator with the id list.
- No coverage thresholds added before there are meaningful tests.

## Definition of Done
- `npm run test:ci` exits 0 with the suite described above; the run is reproducible without
  hand-exporting `CHROME_BIN` (the helper resolves it) — show the log tail.
- `scripts/i18n-diff.mjs` exists and its output (missing/obsolete per locale) is captured in
  `prompts/09-i18n-notes.md`, together with the translator hand-off list.
- The 7-locale smoke loop passes.
- Optional CI: workflow file added (or a written reason it is deferred), with the preconditions
  above resolved or explicitly flagged.

