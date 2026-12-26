# Frontend Rebuild — Prompt Series (Master Overview)

> Original request (kept verbatim in `00-frontend.txt`):
> "Please make a series of prompts in the prompt folder to rebuild this Angular app called
> **frontend**, which is a few years old. The plan should include: (1) use the nodeenv
> already created (node=26.13.1) in `.nenv`, activate with `source .nenv/bin/activate`;
> (2) optimize the code and fix any bugs which you may come across; (3) make the app look
> modern; (4) adopt the design theme that was previously created and copied to the `themes`
> folder; (5) make use of the response protocol stated below."

This folder holds a **numbered, ordered series of prompts**. Execute them in order. Each
file is a self-contained brief for an AI coding agent (or a human). Do **not** skip ahead —
each step assumes the previous one is green.

`portal` (the sibling app) went through the same series first — its prompts and notes live
in `../portal/prompts/`. Read `../portal/src/themes/README.md` before touching the theme.

## App context (what `frontend` is)

- Angular **18.2** standalone app: **SSR + prerender + service worker**, i18n via
  `$localize` with **7 locales** (en source + nl/de/fr/it/es/pt in `src/locale/*.xlf`).
- It is the **authenticated workspace** of Azura-ELN. `portal` owns login/register/reset
  and redirects here; `frontend` redirects back to `/portal` when the session expires.
- Feature areas (`src/app/`):
  - `shared/` — `main` (dashboard), `page-header`, `profile-settings`, `list-profiles`,
    `profile-administration`, `global-settings`, `user-guide`, `data-reporting`,
    `messages`, `backups`, `error`.
  - `resources/` ("facilities") — overview, categories+recipes, materials (samples),
    equipment (tools), operators, qualifications, backups.
  - `runsheets/` ("experiments") — list, new, view (+ `header`, `steps`, `step`,
    `notes`, parent/child step components), backups.
  - `scheduling/` — create-schedule, automatic-update, scheduling-master, timeline-master,
    eventlog, gantt-chart, make/edit booking + timeline dialogs.
  - `ui/` — three hand-rolled directives: `tooltip`, `notification`, `autofocus`.
- **Data layer pattern (keep it working):** `*.service.core.ts` (HTTP logic) +
  `*.service.ts` (thin live subclass) + `*.service.static.ts` (hard-coded demo fixtures),
  swapped by `fileReplacements` in the `production-static` / `development-static`
  configurations; `app.component.static.ts` overrides `readExpirationDate()` so the demo
  never logs out. `environment.STATIC` drives the "Demo version" banner in `page-header`.
- **Backend contract:** `AppService.backend_URL` = `http://localhost:8000/api` in dev,
  `${origin}/backend/api` in prod; every call uses `withCredentials: true`. Session
  cookies (`expiration`, `environment.COOKIE`) drive the countdown + auto-logout.
- **Routing contract:** route paths end in `/.` (e.g. `schedules/schedule/.`) and
  `app.config.ts` monkey-patches `Location.stripTrailingSlash` at module level. The
  backend/nginx expects those URLs — do not "fix" the convention, centralise it.
- UI stack: **Bulma 1.0** + `bulma-switch` + **Font Awesome 6** (the whole `fas` pack is
  registered in 30 components) + `@revolist/angular-datagrid` (1 component) +
  `ngx-linky` + `dayjs`.
- **The theme already exists**: `src/themes/` was copied from `portal` and wired into the
  `angular.json` `styles` array. Element (4) is therefore **adoption + a modern restyle**,
  not the creation of a new theme.

## Baseline measured on 2026-12-23 (re-verify cheaply, then treat as fact)

| Item | Value |
|---|---|
| Node (`.nenv/bin/node`) | **v26.13.1** — `ng version` prints *"Node: 26.13.1 (Unsupported)"* |
| npm | 11.20.0 |
| @angular/cli / core | 18.2.21 / 18.2.14 (TS 5.5.4, rxjs 7.8.2) |
| Lockfile | **none** (`package-lock.json` absent; portal has one) |
| `npm run build` (prerender on) | **FAILS**: `ReferenceError: document is not defined` in a DI `useFactory` during prerender, then `Cannot destructure property 'routes' …` |
| `npx ng build --prerender=false` | **exit 0**, ~29 s |
| Initial JS+CSS (en) | **2.36 MB raw / 427 kB transfer**; largest initial chunk **1.22 MB** (the full `free-solid-svg-icons` pack — the string `helicopter` is inside `dist/frontend/browser/en/chunk-WIYCRRW6.js`) |
| Styles bundle | **720 kB raw / 39.7 kB transfer** (Bulma + bulma-switch + theme) |
| Budgets | `initial` warning **4MB == error 4MB** (in both `production` and `production-static`) — a budget that can never warn, only fail |
| `npm run test` | never run here: no `CHROME_BIN`, no test helper (portal has `scripts/run-tests.mjs`). Chrome for Testing 159 **is** installed at `~/.cache/puppeteer/chrome/linux-159.0.8154.112/chrome-linux64/chrome` |
| CI | none for `frontend` (root `.github/workflows/` has `backend-ci.yml` only) |

Code-size facts: 277 files under `src/`, ~27k lines of TS/HTML/CSS.

## Global ground rules (apply to EVERY prompt)

1. **Node environment** — activate the project nodeenv before any npm/ng command:
   ```bash
   cd /home/ronald/git/Azura-ELN/frontend && source .nenv/bin/activate
   node --version   # must print v26.13.1
   ```
   Never use system node or nvm.
2. **Validate as you go.** A prompt is DONE only when its build gate is green. Fast inner
   loop: `npx ng build --configuration development` (run `npx ng build --help | grep -i
   localize` and, if the installed CLI accepts `--localize=<lang>`/`--no-localize`, use it —
   7 locales make every build slow). Full gate: `npm run build` **and**
   `npx ng build --configuration production-static` (the demo build must keep compiling
   after any service refactor).
3. **Preserve i18n.** Every user-facing string stays behind `$localize` (usually inside the
   `*.enums.ts` field objects). `npm run extract-i18n` must keep working. Do not hardcode
   English.
4. **Preserve the backend contract**: no changes to API paths, verbs, payload shapes,
   `withCredentials`, the cookie/session scheme, or the `/.` URL convention unless a prompt
   says so explicitly.
5. **Preserve the static demo**: if you touch a `*.service.core.ts`, keep its
   `*.service.static.ts` counterpart compiling and behaviourally equivalent, and keep the
   `fileReplacements` list in `angular.json` accurate.
6. **No placeholders, no TODOs, no commented-out dead code.** Keep standalone `imports[]`
   arrays correct. Each prompt leaves the repo committable and deployable.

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
4. **One source of activation per command.** Start every shell command with
   `cd /home/ronald/git/Azura-ELN/frontend && source .nenv/bin/activate && ...` so each is
   self-contained; do not rely on state from a previous command's shell.
5. **Verify before claiming.** State a step as done only after a tool call has shown the
   result (build exit code, log tail, `npm ls`, HTTP status, etc.).

## Order of work

| # | File | Goal |
|---|------|------|
| 01 | `01-environment-setup.md` | `.nenv`/Node 26 baseline, deps, reproducible build gate + version notes |
| 02 | `02-angular-upgrade-alignment.md` | Major-upgrade 18.2 → newest stable so Node 26 is supported and `frontend` matches `portal` |
| 03 | `03-audit-and-bug-fixes.md` | The concrete defect list: prerender crash, error handling, timer/DOM leaks, SW/budget misconfig |
| 04 | `04-architecture-refactor.md` | Kill duplication: shared services, one nav model, one icon registry, typed API layer |
| 05 | `05-theme-adoption.md` | Adopt `src/themes/` tokens: drop ad-hoc Bulma colours, switches, tooltip/notice/table styling |
| 06 | `06-modern-ui-shell.md` | Modernise the app shell: sidebar, mobile drawer, page header, breadcrumbs, a11y |
| 07 | `07-modern-ui-screens.md` | Screen-by-screen restyle of the four feature areas + shared screens |
| 08 | `08-performance-and-bundle.md` | Shrink the 2.36 MB initial payload, realistic budgets, defer/lazy, OnPush |
| 09 | `09-i18n-tests-ci.md` | Real tests (headless Chrome), i18n extract + translation workflow, optional CI |
| 10 | `10-release-hardening-and-report.md` | SSR/SW/locales smoke test, before/after report |
| 11 | `11-followup-dialog-a11y-and-blocking-notes.md` | Post-release follow-up (shipped): B16 dialog contract, B13 DST fixes + gantt header |
| 12 | `12-live-backend-e2e.md` | Live-backend functional suite on a throwaway database (`e2e/`: provisioning, write round trips, session/privilege/i18n coverage) |

## Definition of Done (whole series)

- `source .nenv/bin/activate && npm run build` exits **0 with prerender enabled**, and
  `npx ng build --configuration production-static` also exits 0.
- The app runs on a Node version the installed Angular major **officially supports**
  (prompt 02) — no "Unsupported" line in `ng version`.
- All defects in prompt 03 fixed and verified; no untracked timers, no body-level tooltip
  accumulation.
- The UI is themed exclusively through the `--az-*` tokens / `.az-*` utilities; no
  hard-coded Bulma colour modifiers remain in feature markup.
- Modern, consistent, responsive, accessible UI in all 7 locales at desktop + mobile
  breakpoints.
- Initial payload materially below the 2.36 MB baseline, budgets that warn before they
  fail, numbers recorded in `10-release-report.md`.
- `npm run test -- --watch=false` green headless; `npm run extract-i18n` clean.

## Re-deriving the audit numbers (used to write prompts 03–08)

```bash
cd /home/ronald/git/Azura-ELN/frontend && source .nenv/bin/activate
grep -rn 'err\.error\.detail' src --include=*.ts | wc -l                 # 72 (in 28 files)
grep -rn 'setTimeout'        src --include=*.ts | wc -l                 # 239
grep -rn 'takeUntilDestroyed\|DestroyRef\|OnPush' src --include=*.ts | wc -l   # 0
grep -rl 'addIconPacks(fas)' src --include=*.ts | wc -l                 # 30
grep -rl 'getGlobals()'      src/app --include=*.component.ts | wc -l   # 17
grep -rl 'save_success'      src/app --include=*.ts | wc -l             # 23
grep -ro 'is-link'           src/app --include=*.html | wc -l           # 471
grep -ro 'has-background-dark' src/app --include=*.html | wc -l         # 64
grep -rl 'app-page-header'   src/app --include=*.html | wc -l           # 20
grep -rn ': any'             src --include=*.ts | wc -l                 # 264
```

