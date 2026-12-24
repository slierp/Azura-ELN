# Prompt 10 — Release Hardening, Verification Matrix & Report

## Objective
Prove the rebuilt app end to end, fix whatever the proof exposes, replace the stock CLI
README with a real one, and write the report the owner reads. This is the acceptance gate for
prompts 01–09 — anything that cannot be shown with a command output is not done.

## A. Build & configuration matrix (all must exit 0)
```bash
cd /home/ronald/git/Azura-ELN/frontend && source .nenv/bin/activate
npm run build > /tmp/fe-rel-prod.log 2>&1;                        echo "prod EXIT=$?"
npx ng build --configuration production-static > /tmp/fe-rel-static.log 2>&1; echo "static EXIT=$?"
npx ng build --configuration development > /tmp/fe-rel-dev.log 2>&1;          echo "dev EXIT=$?"
npm run test:ci > /tmp/fe-rel-test.log 2>&1;                      echo "test EXIT=$?"
npm run extract-i18n > /tmp/fe-rel-i18n.log 2>&1;                 echo "i18n EXIT=$?"
```
Then assert from the artefacts:
- prerendered pages: `find dist/frontend/browser -name index.html | wc -l` and per-locale
  coverage (7 locales × the route set);
- bundle budgets: no budget warning in the prod log;
- service worker: `dist/frontend/browser/ngsw.json` exists, its `packages` include the initial
  JS + styles, and the hash changes when content changes;
- theme reached the browser: the styles bundle contains `--az-primary` and the `.az-table`
  rules added in prompt 05.

## B. Runtime flows (static config first, live backend if available)
Serve without a backend (`--configuration development-static`) and walk the golden paths with
headless Chrome (screenshots + console captured to `/tmp/fe-rel-*.log`):
1. Dashboard → open every nav item (both collapsed and expanded sections, desktop and drawer);
   assert no 404 route and no console error.
2. Language switch from a **deep** route (prompt 03 B6) lands on the same page in the new
   locale, with the new locale marked `aria-current`.
3. A CRUD round trip on equipment/materials/operators: add → edit → toggle switch → delete
   (confirm dialog closes on Escape) → notices appear and auto-dismiss, and leaving the page
   mid-notice produces no error.
4. Runsheet: list → filter → open a sheet → expand a step → the revolist parent-step grid
   loads (deferred chunk!) → print preview (`Ctrl+P` equivalent: the `@media print` output must
   be readable dark-on-white with nav hidden).
5. Scheduling: master tabs, gantt interactions (drag, click a cell), booking dialog,
   event-log table, and the DST edge from prompt 03 B13.
6. Session behaviour in the **live** config (needs `../backend` on `http://localhost:8000`):
   countdown ticks, warning/danger colour thresholds, expiry modal + redirect to `/portal`,
   logout clears cookies/localStorage except `auto_login`. If the backend is not runnable,
   say so explicitly in the report and list what remains unverified — do not fake it.
7. Offline: after the SW activates, hard-reload a precached route with networking disabled;
   the shell renders, `/backend/api` requests are **not** served from cache.

## C. Static review (cheap greps that catch regressions)
| Check | Command | Target |
|---|---|---|
| No unsafe error access | `grep -rn 'err\.error\.detail' src --include=*.ts` | 0 |
| No static `checked` on reactive inputs | `grep -rn 'checked=' src/app --include=*.html` | 0 / only `[checked]` |
| No colour literals in app CSS | `grep -rn '#[0-9a-fA-F]\{3,8\}' src/app --include=*.css` | 0 |
| No theme-fighting modifiers | `grep -rc 'has-background-dark\|hero is-link' src/app --include=*.html` | 0 |
| Icon pack not in initial JS | `grep -c helicopter dist/frontend/browser/en/<initial>.js` | 0 |
| No dead demo styles | `grep -rn 'tooltip-example' src/styles.css` | 0 |
| No `any` regrowth | `grep -rn ': any' src --include=*.ts \| wc -l` | ≤ the prompt-04 figure |
| TODOs resolved or documented | `grep -rn 'TODO' src` | 0 (or listed in the report) |
| Sanitised HTML reviewed | `grep -rn 'innerHTML' src/app --include=*.html` | 5 sites, all through `linky`/sanitised data — confirm `printTimeNeeded()` in `scheduling/eventlog` interpolates no raw user input; if it does, bind text + pipe instead |

## D. Accessibility & responsiveness sweep
Keyboard-only pass through the shell + one screen per area (skip link → nav → content →
dialog → back), visible focus everywhere, `aria-current`/`aria-expanded`/`role="dialog"`
present where prompts 03/06 promised them, notices announced (`aria-live`), contrast targets
from prompt 05 step 7 re-checked on the **final** palette, and 390/768/1024/1440 widths with
no horizontal page scroll. Record screenshots in `prompts/screenshots/` (or reference paths).

## E. Operations notes (write them down, do not implement silently)
- `src/app/app.environment.core.ts` still embeds `COOKIE`/`COOKIE_VALUE*` constants — that is
  client-side UX gating only; state the backend-enforcement finding from prompt 03 B12.
- Deployment assumptions to restate: served at `/`, `baseHref` unchanged, the nginx/portal
  `/.` trailing-slash contract, SW `ngsw-worker.js` needs the usual "two refreshes" update
  behaviour, and prerendered pages are per-locale files.
- If CSP/HSTS work is wanted, note it as an nginx-side task (out of scope here).

## F. Documentation
- Replace the stock `README.md` (it is still the generated Angular CLI text and quotes
  "version 18.2.12") with a real project README: what the app is, the portal/backend
  relationship, how to run dev/static/live, the `.nenv` activation, build configurations
  (incl. the static-demo `fileReplacements`), i18n workflow + `replace_strings/`, theming via
  `src/themes/README.md`, how to test, and a pointer to this `prompts/` series.
- Update `src/themes/README.md` if prompts 05/07 changed what `frontend` consumes (e.g.
  `bulma-switch` removed, `.az-table` upstreamed) — that table is the contract between apps.

## G. The report — `prompts/10-release-report.md`
Aggregate from the notes files (01, 02, 03, 04, 05, 08) — do not re-measure from memory:
1. **Environment**: Node/npm/Angular before → after; lockfile decision.
2. **Bugs fixed**: the B1–B16 table with one-line proof each (log line, grep result, test name).
3. **Architecture**: icons, session/nav/notification consolidation, typing delta
   (`: any` before → after), static-demo decision.
4. **Design**: theme adoption evidence (token probe, greps, `.az-table`, screenshots),
   a11y outcomes.
5. **Performance**: before/after initial raw + transfer, top-10 chunks, styles bundle,
   lazy/defer chunk list, budgets set.
6. **i18n & tests**: suite summary (specs/tests passing), per-locale missing/obsolete unit
   counts, translator hand-off list.
7. **Known issues & follow-ups**: everything deferred with a reason and a suggested next
   prompt (candidates already identified: promote `src/themes/` to an `@azura/theme` package,
   portal ↔ frontend shared-component library, an auth route guard (the app currently relies
   on cookies + redirects rather than guards), replacing `@revolist/angular-datagrid`,
   migrating the remaining `snake_case`/`camelCase` inconsistency).
8. **How to verify this release yourself**: copy-pasteable command block from sections A–D.

## Definition of Done (and of the series)
- Every row of the matrix in A exits 0; every grep in C is at target; every flow in B has an
  artefact (screenshot and/or log) referenced from the report.
- The live-backend items are either verified or explicitly listed as unverified with the reason.
- `README.md` and `src/themes/README.md` describe reality; `prompts/10-release-report.md`
  exists and its numbers trace back to the earlier notes files.
- The working tree is committed with a coherent message set (one commit per prompt cluster),
  tagged or noted for release, and `environment.VERSION` bumped with the bump mentioned in the
  report.

