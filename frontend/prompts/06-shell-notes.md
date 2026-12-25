# Prompt 06 — Modern App Shell Notes

Branch: `upgrade/frontend-angular` (19 modified + 12 new files at write time;
+780 / −841 tracked lines).
Inner-loop gate: `npx ng build --prerender=false` — exit 0.
Final gates: `npm run build` — **exit 0**, 372.5 s, 329 prerendered routes,
initial total 1.27 MB / 184.50 kB transfer;
`npx ng build --configuration production-static` — **exit 0**, 270.2 s,
329 routes, 1.31 MB / 188.97 kB transfer.
Karma: **165/165 SUCCESS** (Chrome Headless 159.0.8154.112);
`npx tsc -p tsconfig.spec.json --noEmit` clean.
Env: `.nenv` (Node 26.13.1), Angular 22.3.4, CDK ^22.3.5,
@fortawesome/angular-fontawesome ^5.1.0.

Goal: replace the 389-line `app.component.html` that rendered the whole
navigation **twice** with an accessible app shell — side nav, topbar, mobile
drawer, session chip, notice host, page frame — built on the prompt-04 nav
model and the prompt-05 `--az-*` tokens.

## 1. Component breakdown (new `src/app/layout/`)

| Component | Replaces |
|---|---|
| `AppComponent` (slimmed) | the columns/grid + modal + watermark; orchestration only |
| `SideNavComponent` | desktop menu — the first of the two copies |
| `MobileNavDrawerComponent` | the duplicated mobile menu — the second copy; renders only while open |
| `TopbarComponent` | new: breadcrumbs, session chip, language menu, profile/logout, hamburger |
| `SessionCountdownComponent` | the bare `expiration_str` block; owns its tick, destroy-safe |
| `NoticeHostComponent` | the 22 inline `notification is-danger` divs → one live-region stack |
| `PageShellComponent` | the standard page frame (header band + actions slot + body rhythm) |
| `EmptyStateComponent` | blank "no data" UX (built; wired into list screens in prompt 07) |
| `SkeletonTableComponent` | blank page + `apiresponses.loading` (built; prompt 07) |

`page-header/` is kept working until pages migrate (prompt 07 migration path).

## 2. `app.component` rewrite

- Template 389 → **45 lines**; `grep -c 'menu-list' src/app/app.component.html`
  → **0** (DoD). Structure: skip link → expired `role="alertdialog"` overlay →
  `<app-notice-host>` → `.shell-grid` (`app-side-nav` | `.shell-main` =
  `app-topbar` + `main#main` + `#watermark`) → `<app-mobile-nav-drawer>`.
- Split kept per repo convention: `AppComponentCore` holds the session logic
  (prompt-03 B1 browser guard, B7 cookie rules via `AppService.getCookie`),
  `AppComponent` is the thin subclass re-declaring the decorator.
- Every timer (message polling chain, redirect countdown, logout delay) lives
  in a tracked `Set` cleared in `ngOnDestroy` (B3 — the recursive chains used
  to outlive the shell).
- `expireSession()` is idempotent (cookie rule + chip zero-crossing race):
  sets `sessionExpired`, runs a real 5 s countdown (`redirect_seconds` →
  `$localize` label) and fires `logoutWrapper()` at zero.
- Shell state is signals (`drawerOpen`, `logout_started`, `new_message`,
  `redirect_seconds`); session values are read from `SessionService` —
  components never poll.

## 3. Desktop layout

- CSS grid `[ side-nav 260px | main 1fr ]`, `100dvh`, only `main` scrolls;
  `div.columns { height: 100vh }` and the 82 px logo are gone.
- Icon-rail collapse 260 px ↔ 68 px plus per-section collapse, both persisted
  in `localStorage` (`nav_state`) through `NavStateService`; rail shows
  tooltips.
- Logo `azura_logo.svg` at ~40 px with real `routerLink="/"` and alt text from
  `extrafields.logo`; version is muted micro-text at the sidebar foot.
- Content capped by the existing `.window-max-width` (1408 px) — kept as the
  app's measure.

## 4. Topbar + session chip

- Breadcrumbs derived from `NavService` + the activated route; the current
  crumb carries `aria-current="page"` (verified in the served DOM: a
  `breadcrumb-current` span, "Main page", at `/`).
- Session chip replaces the bare `08:00`: clock icon + remaining time,
  `--az-warning` under 15 min, `--az-danger` under 5 min, explanatory
  `title`; the static demo build shows the neutral `extrafields.expired_s`
  label ("Demo session") instead of a fake countdown (prompt 03 B7).
- Language menu from `LanguageService` with `aria-current="true"` on the
  active locale; profile link → `/profile-settings/.`; logout as a single
  icon button (`logout_started` spins the icon).

## 5. Mobile drawer + the signal-input gotcha

- Contract: `role="dialog"` + `aria-modal="true"`, CDK focus trap
  (`cdkTrapFocus` + auto capture; `FocusTrapFactory`/`InteractivityChecker`
  provided on the component because CDK 22 does not root-provide them),
  Escape + backdrop click + any navigation close it, body scroll locked
  while open, slide-in animation only under
  `@media (prefers-reduced-motion: no-preference)`. Same `NavService` tree as
  the sidebar, ≥ 44 px touch targets, not in the DOM at all while closed.
- **Gotcha found by the spec**: the scroll-lock `effect()` read a classic
  `@Input() open` — effects only *track signals*, so the lock never applied.
  Fixed by converting `open` to a signal input (`input<boolean>(false)`,
  template reads `open()`); the spec asserts lock-on-open / restore-on-close.

## 6. PageShell, dashboard, notices, error

- `PageShellComponent`: token-driven header band (icon + title + privilege
  hint) with a right-aligned actions slot, `--az-space`-based body rhythm and
  `.window-max-width`; pages stop inventing their own padding soup.
- Dashboard (`shared/main`): five `button is-light` tile columns → responsive
  CSS grid of `.az-card` tiles grouped by `NavSection` (1/2/3 columns across
  mobile/tablet/desktop), real `<a routerLink>` tiles with focus-visible ring
  and hover lift; search + "go to id" forms became a compact "Quick jump"
  panel; `main.enums.ts` pruned to the surviving keys.
- `NoticeHostComponent`: fixed stack (top-right desktop / top full-width
  mobile), `.az-notice` variants, `aria-live="polite"`, dismiss buttons and
  auto-dismiss timings from the prompt-03 `NotificationService` constants.
- Error screen (`shared/error`): themed `az-card` with the caught
  `router.url` and a back button; no stray light-background classes.

## 7. Accessibility verification (served DOM, `ng serve --configuration development-static`, 1440 px)

- `<nav>` elements in the DOM: **2** — `side-nav` (`aria-label="Navigation"`)
  and `topbar-breadcrumbs` (`aria-label="Breadcrumb"`). Exactly **one menu**
  (the old template had two full copies); the closed drawer contributes
  nothing (`role="dialog"` count = 0).
- `aria-current="page"` present on the current breadcrumb; side-nav/drawer
  links use `routerLinkActive` + `[ariaCurrentWhenActive]="'page'"`.
- Label inventory in the served DOM: Menu, Logout, Languages, More options,
  Collapse navigation, Navigation, Breadcrumb; hamburger carries
  `[attr.aria-expanded]="drawerOpen"` + `aria-controls="mobile-nav-drawer"`
  (matching the panel id); decorative icons are `aria-hidden="true"`.
- Skip link is the first focusable element; `main#main` is `tabindex="-1"`.
- Keyboard path walkthrough:
  1. **Tab** reveals `.skip-link` (fixed top-left, shown via `:focus-visible`
     transform); **Enter** moves focus to `main#main`.
  2. **Desktop**: logo → side-nav section links (active item marked) →
     messages → rail toggle → topbar language menu → profile → logout.
  3. **Mobile**: hamburger (**Enter**) opens the dialog, CDK auto-captures
     focus on the close button; **Tab** cycles inside the panel only;
     **Escape**, backdrop click or any nav link closes it and focus returns.

## 8. Screenshots + test gates

- `/tmp/shell-1440.png` (1440×900) and `/tmp/shell-390.png` (390×844), served
  at HTTP 200 from `development-static`.
- Karma **165/165**: the six new layout specs (`page-shell`, `side-nav`,
  `topbar`, `mobile-nav-drawer`, `notice-host`, `session-countdown`) plus
  `app.component.spec.ts` upgraded from a definition-only check to a real
  shell harness — children stubbed via `overrideComponent`,
  `AppService`/`SessionService`/`SharedService`/`NavStateService` faked —
  asserting the skeleton, cookie-seeded session, expired dialog + idempotency,
  drawer toggle wiring and logout forwarding.
- Spec fixes from the audit baseline: `language.service.spec.ts` rewritten
  (direct construction, WHATWG-normalised pathnames), `error.component.spec.ts`
  and `main.component.spec.ts` on `SPEC_IMPORTS` (templates use `routerLink`).

## 9. Known warnings / decisions

- **CSS budget warnings** (warning threshold 2 kB, `maxError` 4 kB — build
  stays green): `mobile-nav-drawer` 2.22 kB, `side-nav` 2.58 kB,
  `topbar` 2.85 kB. Accepted: these are exactly the three shell components;
  trimming them for a warning is churn with regression risk.
- **i18n**: the new `$localize` strings (skip/menu/breadcrumb/navigation/
  collapse/expand/more/demo session/portal, redirect label, quick jump)
  report "No translation found" — `src/locale/*.xlf` was not maintained by
  prompts 03–05 either; extraction is prompt 09 (`09-i18n-tests-ci`).
- Pre-existing `NG0955` (duplicate single-char track keys `"T"`/`"S"`) comes
  from `scheduling/automatic-update.component.html` — out of scope here.
- `EmptyStateComponent` / `SkeletonTableComponent` are built and tokenised
  but not yet wired into list screens — that is prompt 07's migration.