# Prompt 08 — Post-Review Fixes — Execution Notes

> Produced while reviewing the result of prompts 01–07 on 2026-12-23.
> Verification at the end of this session (all against the final working tree):
> `npm run build` → **exit 0**, 28 routes prerendered, root redirect document
> generated, zero warnings; `npm run test -- --watch=false --browsers=ChromeHeadless`
> → **26/26 SUCCESS**; headless-Chrome (CDP) probe of the built SSR server →
> correct component per URL, **clean console, no request ≥ 400**.

## Summary of findings

| # | Finding | Status | File(s) |
|---|---------|--------|---------|
| B1 | Favicon `<link>`s were root-absolute (`/assets/…`) → 404 under `/portal/` | FIXED | `src/index.html` |
| B2 | Manifest colors out of sync with the design tokens; icon `src` root-absolute | FIXED | `public/manifest.webmanifest` |
| B3 | QR modal showed the *register* success text in the password-reset flow | FIXED | `two-factor-qr-modal.*`, `register/reset .html` |
| B4 | SSR server rendered the wrong component (Error / reset) for every deployed URL and could not serve its own static files | FIXED | `server.ts` |
| B5 | `LanguageService` hardcoded `/portal/`, duplicating `baseHref` (SSR vs browser divergence risk) | FIXED | `src/app/core/language.service.ts` (+ spec) |
| B6 | Comment in `app.config.ts` still described the removed `Location.stripTrailingSlash` patch as active | FIXED | `src/app/app.config.ts` |
| B7 | Karma target did not copy `src/assets` → every test run logged `/assets/azura_logo.svg` 404 | FIXED | `angular.json` |
| B10 | `ErrorComponent` exposed `formfields`/`apiresponses` it never renders | FIXED | `src/app/error/error.component.ts` |
| M8 | No document at the output root: `/portal/` 404s on a static host (`localize: true` emits only `<locale>/…`) | FIXED | `scripts/add-root-index.mjs`, `package.json` |
| M9 | No `extract-i18n` script, so translation drift could not be checked | FIXED | `package.json` |

## B1 / B2 — Relative asset URLs below the deployment root

The localized build rewrites `<base href>` to `/portal/<locale>/`, so every
`/assets/…` reference resolved *outside* the deployment root. All favicon hrefs
and manifest icon `src`s are now relative (resolved against `<base>`/the
manifest location), and the manifest colors match the theme tokens
(`theme_color: #2f6fed`, `background_color: #0b1220`). `src/index.html` carries
a comment so absolute paths are not reintroduced.

## B3 — Per-flow confirmation in the shared QR modal

The modal is shared by sign-up and password reset but hardcoded
`apiresponses.register_success`. It now takes `@Input() successMessage`
(defaulting to the register text) and the parents pass their own message:
`[successMessage]="apiresponses.register_success"` /
`[successMessage]="apiresponses.reset_success"`. Both trans-units are present
and non-empty in all six target locales.

## B4 — SSR server: base href, static files, `publicPath`

Three defects, all localized-build related:

1. **Routing.** `APP_BASE_HREF` was pinned to `/`, so under
   `/portal/<locale>/…` the router matched the wildcard for every URL (`/`
   rendered the reset page, `login` rendered Error). `baseHrefFor()` derives the
   base per request from the URL (deployment root + locale), which also makes
   `:id/:token` match only genuine reset links. `PORTAL_BASE_PATH` overrides the
   mount point (e.g. `""` for the origin root).
2. **Static files.** `browserDistFolder` was `../browser` relative to the server
   bundle; with `localize: true` the bundle lives in `server/<locale>/`, so that
   path does not exist — the server could never serve its own bundles, assets,
   `ngsw.json` or prerendered pages (prompt 06, known limitation #2).
   `browserDistFolderFor()` walks up until a `browser` folder exists, and the
   output is served both at the deployment root and at the origin root, with
   `no-cache` for HTML and `max-age=1y` for hashed assets.
3. **Critical CSS.** Beasties resolved the global stylesheet against the output
   root instead of the locale folder, logging "Unable to locate stylesheet"
   (prompt 06, known limitation #5). `renderTargetsFor()` passes the locale
   folder as `publicPath`; the SSR log is now clean.

Each per-locale bundle only contains its own translations, so the backend must
keep routing `/portal/<locale>/*` to that locale's server (unchanged contract).

## B5 — Language-switch URLs derived from `<base href>`

`switch_url()` no longer hardcodes `/portal/`: `app_root()` strips the locale
segment from the document's `<base href>`, so SSR/prerender and the browser
compute identical URLs (a differing value would be a hydration mismatch). The
`PLATFORM_ID`/`isPlatformBrowser` guard became unnecessary and was removed.
Implemented with plain string handling — the SSR document is domino, which
throws `NotYetImplemented` on `document.baseURI` (found by the prerender run).
Covered by the new `language.service.spec.ts` (5 tests: root from
`/portal/en/`, `/portal/`, `/`, absolute base, link/current metadata).

## M8 — Root document of the localized build

`scripts/add-root-index.mjs` writes `dist/portal/browser/index.html` (run by
`npm run build`, re-runnable standalone). It forwards the deployment root to the
best matching locale using `navigator.languages`, falling back to the source
locale, with a `<meta http-equiv="refresh">` and plain links for
JavaScript-disabled clients. Locale list and default are read from
`angular.json`, and only locales the build actually emitted are offered.

## Verification

```
npm run build                # exit 0, "Prerendered 28 static routes", [add-root-index] wrote …/browser/index.html
npm run test -- --watch=false --browsers=ChromeHeadless   # TOTAL: 26 SUCCESS
npm run extract-i18n         # Extraction Complete (Messages: 56); src/locale/messages.xlf unchanged → no unit added/removed
node dist/portal/server/en/server.mjs   # log: only the "listening" line
```

`curl` against that server: `/`, `/login/`, `/portal/`, `/portal/en/`,
`/portal/en/login/`, `/portal/en/sign-up/`, `/portal/en/reset-request/` → 200 and
the expected page; `/portal/en/<id>/<token>/` → reset page (dynamic route over
SSR); `/portal/en/no-such-page/` → Error page (wildcard, as intended);
`/portal/en/{main*.js,styles*.css,assets/azura_logo.svg,ngsw.json,favicon.ico,manifest.webmanifest}`
→ 200 with correct content types (HTML `no-cache`, assets `max-age=31536000`).

Headless Chrome over CDP (console + network capture):

| URL | rendered | notes |
|-----|----------|-------|
| `/portal/en/login/` | Login | base `/portal/en/`, logo + favicons 200, console clean |
| `/portal/nl/` | Log in (Dutch) | served by the prerendered nl document, base `/portal/nl/` |
| `/portal/` | → `/portal/en/` | locale redirect from M8 |
| `/portal/en/sign-up/` | Sign up | console clean, no request ≥ 400 |
| `/portal/en/no-such-page/` | Error | wildcard route, console clean |

Language pills render as `/portal/<code>/` in every locale, with
`aria-current` on the active one.

## Deployment notes

- `NG_ALLOWED_HOSTS` must list the production host(s) — the SSR host guard only
  allows `localhost`/`127.0.0.1` by default (prompt 06).
- `PORTAL_BASE_PATH` (default `/portal`) must match `baseHref` in `angular.json`;
  set it to `""` when serving from the origin root.
- The backend keeps mapping `/portal/<locale>/*` to that locale's SSR bundle;
  a static host only needs `dist/portal/browser/` — the root document exists now.
- Remaining, deliberately untouched: Bulma makes the styles bundle ≈700 kB raw
  (prompt 06 limitation #3), and `ng-qrcode`'s CommonJS dependency stays
  allow-listed (prompt 06 limitation #4).

