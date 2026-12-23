# Prompt 06 — Build, Verify & Optimize

## Objective
Tighten the production build, keep SSR/prerender + service worker healthy, verify the
whole app, and record performance before/after. Always `source .nenv/bin/activate`.

## A. Production build health
```bash
source .nenv/bin/activate
npm run build            # production: SSR + prerender + SW
```
Fix any warnings/errors introduced by the refactor/restyle. Confirm prerendered HTML exists
under `dist/portal/browser/` (or the configured output) for the public routes.

## B. Budgets
`angular.json` currently sets initial budget `maximumWarning` AND `maximumError` to `2MB`,
and anyComponentStyle to `2kB/4kB`.
- Run the build, read the ACTUAL initial bundle size, then set realistic budgets:
  warning slightly above current, error at a ceiling you accept. Do not leave warning ==
  error.
- Because routes are now lazy (prompt 03), confirm per-route chunks appear and that the
  initial payload shrank. Record the before/after numbers.

## C. Styles loading
Confirm the final `styles` order (prompt 04) loads correctly, no duplicate Bulma, and the
theme tokens reach the browser (inspect prerendered HTML). Keep only the CSS actually used.

## D. Service worker (`ngsw-config.json`)
- Verify the new `src/themes/*.css` (built/hashed) assets are covered by the SW install
  patterns; the theme is part of the app shell and should be precached with the app.
- Test SW registration behavior in a production preview (`npm run build && node
  dist/portal/server/server.mjs`) — but do not break SSR.

## E. SSR specifics
- The `Location.stripTrailingSlash` patch and any `localStorage`/`navigator` usage must not
  throw during prerender (prompt 02 B8 guards). Re-run prerender and confirm no SSR errors.
- `<base href>` / `baseHref: "/portal/"` still correct after changes.

## F. i18n verification
```bash
source .nenv/bin/activate
npm run extract-i18n     # regenerates messages.xlf; confirm new UI strings extracted
```
Ensure the six translation files (`src/locale/messages.<lang>.xlf`) still match; note any
new/obsolete keys for the translator. Confirm `ng serve` per-locale still resolves the
route + title.

## G. Tests
```bash
source .nenv/bin/activate
npm run test -- --watch=false --browsers=ChromeHeadless
```
`npm run test` runs via `scripts/run-tests.mjs`, which resolves/installs Chrome for
Testing automatically (cache: `~/.cache/puppeteer`, override with `PORTAL_CHROME_DIR`;
a pre-set `CHROME_BIN` is honoured and skips detection).
Update `*.spec.ts` for the refactor (shared components/services, no longer RegisterComponent
base). Ensure no test asserts removed behavior.

## H. Record results
Create `prompts/06-build-report.md`:
- Node + Angular versions used.
- Initial JS/CSS size before vs after lazy-loading.
- Lighthouse or a quick manual check: first paint / console errors on the login route.
- Any remaining known issues.

## Definition of Done
- Production build green with realistic budgets and correct per-route chunks.
- SSR prerender + SW healthy; theme present in the built output.
- `extract-i18n` clean; `npm run test` green.
- `prompts/06-build-report.md` documents before/after.
