# Prompt 01 — Environment Setup (`.nenv` / Node 26) & Green Baseline

## Objective
Stand up the project on the provided nodeenv, install dependencies, and reach a
**green baseline** (build + serve) on Node 26 — or document an exact, reproducible
compatibility problem if one blocks you. Do not restyle anything yet.

## Ground rules (reminder)
Always activate the env first:
```bash
source .nenv/bin/activate
node --version   # -> v26.13.1
```

## Steps
1. **Inspect the env**
   - `.nenv/bin/` already contains `node`, `npm`, `npx`, `ng`. Activate and confirm
     `which node`, `which npm`, `which ng` all resolve into `.nenv/bin`.
   - `node_modules/` is currently MISSING — install fresh.

2. **Install dependencies**
   ```bash
   source .nenv/bin/activate
   npm install
   ```
   Capture any peer/engine warnings. Angular 18 declares supported Node as
   `^18.19 || ^20.11 || ^22`; **Node 26 is outside that range.** If `ng build` fails due
   to Node version, FIRST try ignoring engine checks (`npm install --force` /
   `npm config set engine-strict false`) and re-test. If the toolchain itself (esbuild,
   `@angular/cli`) refuses to run on Node 26, STOP and write a short note in
   `prompts/01-node-compat-notes.md` with the exact error, the Node version, and the
   Angular version, then present two options to the user:
     - (A) rebuild on a supported Node (18/20/22) while keeping `.nenv` for the rest, or
     - (B) plan an Angular upgrade to a version that supports Node 26 (Angular 19/20).
   Do NOT silently pick one — surface it.

3. **Remove the duplicate Bulma import (safe cleanup)**
   - `src/styles.css` contains `@import "../node_modules/bulma/css/bulma.css";`
     while `angular.json` `build.options.styles` ALSO lists
     `node_modules/bulma/css/bulma.css`. This double-loads Bulma. Remove the `@import`
     from `src/styles.css` (leave a comment noting styles are injected via `angular.json`).
     This is the ONLY styling change allowed in this prompt.

4. **Baseline verification**
   ```bash
   source .nenv/bin/activate
   npm run build           # SSR + prerender; must exit 0
   npm run serve           # open http://localhost:4200/portal/ in dev if possible
   ```
   Confirm: routes `/portal/`, sign-up, reset-request all render; login form loads.

5. **Record baseline facts** at the top of `prompts/01-node-compat-notes.md`:
   Node version, Angular/CLI versions actually installed, any deprecation warnings.

## Definition of Done
- `source .nenv/bin/activate && npm run build` exits 0 (or a precise compatibility report
  is produced and escalated to the user).
- Duplicate Bulma import removed.
- Dev server boots and the login screen renders.
- `prompts/01-node-compat-notes.md` exists with versions + any warnings.
