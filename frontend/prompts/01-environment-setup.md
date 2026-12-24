# Prompt 01 — Environment Setup (`.nenv` / Node 26) & Reproducible Baseline

## Objective
Stand the project up on the provided nodeenv, pin down the dependency state, and record a
**reproducible baseline**: exactly what builds, exactly what fails, and the numbers every
later prompt compares against. **No code or styling changes in this prompt** (with one
documented exception, step 6).

## Ground rules (reminder)
Every command starts with
`cd /home/ronald/git/Azura-ELN/frontend && source .nenv/bin/activate`.
Long builds: `... > /tmp/fe-<name>.log 2>&1; echo EXIT=$?` then read the log — never assume.

## Steps

1. **Inspect the env**
   ```bash
   source .nenv/bin/activate
   node --version && npm --version            # v26.13.1 / 11.20.0
   which node npm npx ng                      # all must resolve into ./.nenv/bin
   npx ng version                             # capture the "Node: 26.13.1 (Unsupported)" line
   ```
   Angular 18 declares `engines.node: ^18.19.1 || ^20.11.1 || ^22.0.0` → Node 26 is
   **outside** the supported range but the toolchain runs anyway (verified). Note it; the
   upgrade to a supported major is prompt 02 — do not change any dependency here.

2. **Dependency state / lockfile policy**
   - `node_modules/` exists but there is **no `package-lock.json`** (it was installed with
     `npm install --no-package-lock` during the theme port). Reproduce the state:
     `npm ls --depth=0 > /tmp/fe-npmls.log 2>&1; echo EXIT=$?` and read it — record any
     unmet/invalid peer deps (expect candidates around `@revolist/angular-datagrid`,
     `ngx-linky`, `bulma-switch`).
   - Decide and record the lockfile policy: the recommendation is to generate
     `npm install --package-lock-only` + commit `package-lock.json` (matching `portal`,
     which has one). If you generate it, re-run the build gate afterwards to prove the
     resolved tree still builds. State the decision in the notes file.
   - `npm audit > /tmp/fe-audit.log 2>&1` — record findings; **do not** `audit --force`.

3. **Capture the failing full-build baseline** (do not fix it)
   ```bash
   npm run build > /tmp/fe-baseline-build.log 2>&1; echo EXIT=$?
   ```
   Expected: fails during prerender with
   `ERROR ReferenceError: document is not defined` inside a DI `useFactory`, followed by
   `Cannot destructure property 'routes' of '(intermediate value)' as it is undefined`.
   Copy both lines verbatim into the notes file, plus which chunk path they reference.
   This is defect **B1** of prompt 03 — it stays red until then.

4. **Capture the working interim gate + the numbers**
   ```bash
   npx ng build --prerender=false > /tmp/fe-noprerender.log 2>&1; echo EXIT=$?   # expect 0
   npx ng build --configuration production-static --prerender=false > /tmp/fe-static.log 2>&1; echo EXIT=$?
   ```
   Record from the logs: build time, `Initial total` (raw + estimated transfer), the three
   largest initial chunks, `styles-*.css` size, and the count of lazy chunks. Also record
   which chunk holds the Font Awesome pack (`grep -c helicopter dist/frontend/browser/en/<chunk>`).
   These are the before-numbers for prompt 08.

5. **Runtime smoke test (no backend needed)**
   The live app needs the Django API at `http://localhost:8000/api`; the **static** build
   configuration does not (it swaps in `*.service.static.ts` fixtures). Use it:
   ```bash
   npx ng serve --configuration development-static > /tmp/fe-serve.log 2>&1 &
   # poll, then:
   curl -sS -o /dev/null -w '%{http_code}\n' http://localhost:4200/
   ```
   Confirm the app shell renders (sidebar + dashboard tiles). Record the result. Note in
   the docs that `npm start` is the only serve entry (`package.json` has no `serve` script)
   and that `npm run serve:ssr:frontend` runs the built SSR server (`server.ts`, port 4000).

6. **Only-allowed cleanup:** if `git status` shows files that must not be tracked, fix
   `.gitignore` only (it currently covers `node_modules/`, `.venv`, `.nenv`). Nothing else.

## What NOT to do
- No dependency upgrades, no Angular migration schematics (prompt 02).
- No attempts to fix the prerender crash (prompt 03).
- No styling/template changes (prompts 05–07).

## Definition of Done
- Versions, warnings, peer-dep state and the lockfile decision recorded in
  `prompts/01-node-compat-notes.md`, with the verbatim prerender error and the exact
  before-numbers (bundle sizes, build time).
- `npx ng build --prerender=false` and the `production-static` equivalent both exit 0
  (log tail pasted into the notes).
- Dev server (static config) answers HTTP 200 and the shell renders.

## Deliverable
`prompts/01-node-compat-notes.md` — use the structure of
`../portal/prompts/01-node-compat-notes.md` (baseline table, warnings, tests, hand-offs).
