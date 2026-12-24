# Prompt 02 — Angular Major Upgrade & Alignment with `portal`

## Objective
Move `frontend` from Angular **18.2** to the newest stable major so that (a) Node **26.13.1**
is *officially supported* (no more "Unsupported" warning), (b) `frontend` and `portal`
(portal is on 22.3.x) share one toolchain, one Angular version and one theme, and
(c) the app benefits from three years of compiler, SSR and bundle improvements.
Behaviour, URLs and the backend contract stay identical.

## Why this prompt comes before the bug-fixing prompts
`ng version` on 18.2 reports `Node: 26.13.1 (Unsupported)`, and portal already made this
jump (git log: `chore(portal): ng update … to v19/v20/v21`, `fix(portal): upgrade Angular
to v22`). Doing it first means prompts 03–10 are written once, against a supported, current
framework instead of twice (before/after an upgrade).

## Preparation (mandatory)
1. Clean tree, then a restore point: `git switch -c upgrade/frontend-angular` (or tag
   `pre-upgrade-frontend`). Never do a multi-major upgrade on a dirty tree.
2. Re-read `prompts/01-node-compat-notes.md`. The **known-red** baseline is the prerender
   `document is not defined` failure. After every step below, compare against *that*: a
   pre-existing failure must not be mistaken for an upgrade regression, and a *new* error
   must not be glossed over.
3. Record the exact starting versions (`npm ls --depth=0`).

## Procedure — one major at a time, commit after each
For each `<major>` in 19 → 20 → 21 → 22 (stop at the highest that completes cleanly and
report any you had to skip):
```bash
source .nenv/bin/activate
ng update @angular/cli@<major> @angular/core@<major>       # read ALL output, incl. peer warnings
git diff --stat                                            # what the schematics touched
npx ng build --prerender=false > /tmp/fe-up<major>.log 2>&1; echo EXIT=$?
npx ng build --configuration production-static --prerender=false >> /tmp/fe-up<major>.log 2>&1; echo EXIT=$?
npm run extract-i18n > /tmp/fe-up<major>-i18n.log 2>&1; echo EXIT=$?
git add -A && git commit -m "chore(frontend): ng update core/cli to v<major>"
```
Do not batch majors: `ng update` migrations are version-specific and cumulative.

## Hotspots this repo will hit (checklist, not speculation)

- **SSR server entry.** `server.ts` uses `CommonEngine` + an immediately-invoked `run()` on
  port 4000 — the pre-19 shape. Current Angular deprecates `CommonEngine`/`ExpressEngine` in
  favour of `AngularNodeAppEngine` + `createNodeRequestHandler`, and `angular.json` expects
  `ssr: { "entry": "src/server.ts" }`. Copy the working pattern from **`../portal/server.ts`**
  and `../portal/angular.json`, keep the static-first routing that serves `/backend/api`
  behind nginx, and re-point `npm run serve:ssr:frontend` at the path the new builder emits
  (read `dist/frontend/server/`, do not guess the file name).
- **Prerender options.** `prerender: true` + `ssr` live in `build.options`; the modern form
  is `"prerender": { "discoverRoutes": true }`. Keep route discovery on — that is what
  exposes defect B1 on every route.
- **`app.config.ts`.** The module-level `Location.stripTrailingSlash` monkey-patch must keep
  running (the `/.` URLs depend on it). Its interaction with hydration is prompt 04's job;
  here only make sure it still compiles and the app still navigates.
- **`@angular/localize` + 7 locales.** Verify `$localize`, the `@angular/localize/init`
  polyfill, the `i18n` block in `angular.json` and `npm run extract-i18n` after every major.
  Apply the migration schematics if a major changes the i18n plumbing, then confirm all 7
  locale folders still appear under `dist/frontend/browser/`.

- **TypeScript bump.** `strict`, `strictTemplates`, `noPropertyAccessFromIndexSignature` and
  `noImplicitOverride` are already on; a newer TS surfaces new errors — fix them properly
  (no `any`, no `@ts-ignore`).
- **Third-party peers** (expect the loudest complaints here):
  `@revolist/angular-datagrid@4.11.7` (one consumer:
  `runsheets/view-runsheet/steps/step/parent-step.component.ts`), `ngx-linky@4` (6
  consumers), `@fortawesome/angular-fontawesome@0.15`, `bulma`/`bulma-switch`, `dayjs`.
  For each: take the version `ng update` suggests. If none exists for the target major, pick
  **one** and record it: (i) stop one major lower, (ii) replace the library (`ngx-linky` is a
  tiny linkifier — cheap to reimplement; the datagrid has exactly one consumer), or (iii)
  declare the ceiling and document it. Never `--force` a peer without loading the screen that
  uses it (`/experiments/sheet/:id/.` for the datagrid).
- **Theme files** are plain CSS on both majors — nothing to change in `src/themes/` here, but
  re-check that the schematics left the `styles` array order intact.
- **`fileReplacements`** for the static demo must survive: re-verify `production-static`
  builds and that `app.component.static.ts` still overrides what it claims.

## After the last successful major
```bash
ng version                       # must NOT print "(Unsupported)"
node -p "require('./node_modules/@angular/core/package.json').engines.node"
npx ng build --prerender=false && npx ng build --configuration production-static --prerender=false
```
Re-measure initial raw/transfer sizes and record the delta (prompt 08 owns further
shrinking — do not optimise app code here).

## Definition of Done
- Repo on the highest Angular major reached, one commit per major, no leftover schematic
  residue (no commented-out "Original" blocks, no orphan files).
- `ng version` shows no "Unsupported" Node line for v26.13.1.
- Both build configurations exit 0 (`--prerender=false` is acceptable **only** if the sole
  remaining failure is the pre-existing prompt-03 defect, stated verbatim in the notes).
- All 7 locales still emitted; `extract-i18n` clean.
- `prompts/02-upgrade-notes.md` records: majors applied/skipped and why, peer-dependency
  decisions, SSR-entry changes, size delta, and everything handed to prompts 03/04/08.

## What NOT to do
- No restyling (prompts 05–07), no defect fixing beyond what a migration forces (prompt 03),
  no bundling experiments (prompt 08).

