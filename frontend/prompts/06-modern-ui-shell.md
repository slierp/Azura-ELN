# Prompt 06 — Modern App Shell (sidebar, top bar, drawer, page frame)

## Objective
Replace the 389-line `app.component.html` (which renders the entire navigation **twice**)
with a modern, accessible application shell built on the prompt-04 nav model and the
prompt-05 tokens. This is the prompt where the app stops looking 2019. Screens follow in
prompt 07 — but everything they inherit (frame, header, notices, spacing) is built here.

## Current shell (the starting point)
- `app.component.html`: session-expired modal (1–14) → `div.columns.is-gapless` → desktop
  sidebar (19–193: logo, five collapsible sections, messages, `expiration_str` countdown,
  logout button, version) → right column with a **second** copy of the menu for mobile
  (198–377) → `router-outlet` → `#watermark` GitHub link.
- `app.component.css`: `div.columns { height: 100vh }`, `.logo { height: 82px }`,
  `.menu-item { color: white }` with a `hsl(0,0%,40%)` hover, `.menu-border-color`,
  `.sidebar-wrapper` (declared but unused).
- Every string comes from `app.enums.ts` (`navfields`, `tooltips`, `extrafields`,
  `languages`) and the shortcut maps — keep that.

## A. Component breakdown (new `src/app/layout/`)
| Component | Replaces |
|---|---|
| `ShellComponent` (or a slimmed `AppComponent`) | the columns/grid + modal + watermark |
| `SideNavComponent` | desktop menu (data from `NavService`, prompt 04-D) |
| `MobileNavDrawerComponent` | the duplicated mobile menu |
| `TopbarComponent` | new: breadcrumbs, session chip, language menu, profile/logout |
| `SessionCountdownComponent` | the `expiration_str` block (owns its own tick, destroy-safe) |
| `NoticeHostComponent` | per-page notification divs (fed by prompt-03 `NotificationService`) |
| `PageShellComponent` | the standard page frame every screen wraps itself in |
| `EmptyStateComponent`, `SkeletonTableComponent` | blank/broken "no data" and loading UX |

Keep `AppComponent`'s session logic where prompt 03 put it (`SessionService`); the shell
components read signals, they do not poll.

## B. Desktop layout
- CSS grid, not Bulma columns: `[ side-nav 260px | main 1fr ]`, full viewport height, only
  `main` scrolls (sticky sidebar, sticky top bar). Drop `div.columns { height: 100vh }`.
- Sidebar: `--az-surface` with a `--az-border` divider, compact 13–14 px items, icon column
  aligned, section headers from `NavSection`, `routerLinkActive` → active pill using
  `--az-primary` at low alpha (`color-mix(in oklab, var(--az-primary) 18%, transparent)`)
  with a 3 px `--az-primary` inset bar and `aria-current="page"`.
- Collapse state per section persists in `localStorage` (`nav_state`) through a service —
  and an icon-rail collapse toggle (260 px ↔ 68 px) persisted the same way, tooltips on the
  rail (the theme-safe tooltip from prompt 05).
- Content column: `--az-bg`, `--az-space`-based padding, content capped by the existing
  `.window-max-width` (1408 px) — keep that constant, it is the app's measure.
- Logo block: `src/assets/azura_logo.svg` at a sane height (~40 px in the rail, not 82 px),
  real `routerLink="/"`, `alt` text from `extrafields.logo`.

## C. Top bar (new) + session chip
- Breadcrumbs derived from `NavService` + the activated route (section → page), the current
  crumb `aria-current="page"`.
- **Session chip**: the countdown currently sits in the sidebar as `08:00` with no meaning.
  Move it to the top bar as a labelled chip (clock icon + remaining time), switch it to
  `--az-warning` under 15 min and `--az-danger` under 5 min, `title`/tooltip explaining it,
  and show `extrafields.expired_s` rather than a fake `08:00` when there is no session
  (prompt 03 B7).
- Language menu from `LanguageService` (prompt 03 B6) as a compact dropdown with
  `aria-current="true"` on the active locale; profile link → `/profile-settings/.`; logout as
  a single icon button with a confirm for the unsaved-work case if the shell can detect it.
- Version string (`environment.VERSION`) becomes muted micro-text at the sidebar foot or in
  an "About" popover — not a floating block.

## D. Mobile (< `is-desktop`)
- One hamburger button (`aria-expanded`, `aria-controls`) opening a slide-in drawer with
  `role="dialog"`, `aria-modal="true"`, CDK focus trap, Escape and backdrop click close it,
  body scroll locked, animation only under
  `@media (prefers-reduced-motion: no-preference)`.
- The drawer renders the **same** `NavService` tree as the sidebar (no second copy — prompt
  04), with ≥ 44 px touch targets.
- Top bar collapses to: hamburger + page title + session chip; everything else in an
  overflow menu.


## E. `PageShellComponent` — the frame every screen reuses
```html
<app-page-shell section="resources" component="tools" [privilege]="Privilege.Staff">
  <ng-template #actions> …toolbar buttons… </ng-template>
  …content…
</app-page-shell>
```
- Header band: replaces `app-page-header`'s `hero is-link` with a token-driven band
  (icon + title + privilege hint from prompt 03 B11) and an actions slot right-aligned.
- Body: `--az-bg`, `calc(var(--az-space) * 1.5)` padding, `.window-max-width`, and a
  consistent vertical rhythm so pages stop inventing their own `p-4`/`m-0` soup.
- Migration path: keep `app-page-header` working until a page is converted (both may
  coexist during the prompt); delete it once 20/20 pages use the shell.

## F. Notices, loading, empty, error
- `NoticeHostComponent`: fixed stack (top-right on desktop, top full-width on mobile),
  `.az-notice` variants, `aria-live="polite"`, dismiss button, auto-dismiss timings from the
  prompt-03 constants. It removes the 22 inline `notification is-danger` blocks.
- Loading: a `.az-card` skeleton for tables (rows of shimmering bars, reduced-motion safe)
  instead of the blank page + `apiresponses.loading` text.
- Empty state: icon + message + primary action, used by every list page when the API returns
  `[]`.
- Error screen (`shared/error/`): themed card, the status it caught, a "back" primary button,
  no stray light-background classes.
- Session-expired modal in the shell: `.az-dialog` with a real countdown to the redirect and
  a single clear action.

## G. Dashboard (`shared/main/main.component.html`)
The landing page is five columns of `button is-light` tiles plus two inline forms.
- Convert to a responsive CSS grid of `.az-card` tiles (icon + label + one-line description),
  grouped by `NavSection`, 1 / 2 / 3 columns across mobile / tablet / desktop.
- Tiles are real `<a routerLink>` elements (keyboard + middle-click + "open in new tab"
  work), focus-visible ring, hover lift via `--az-shadow`.
- The search and "go to id" forms become a compact "jump to" panel with
  `.az-field-label` + `.az-input-toggle`-style inputs; validation messages use
  `.az-notice .az-notice-danger .az-notice-sm` instead of `notification is-danger is-light`.

## H. Accessibility & responsiveness (non-negotiable)
- Landmarks: `<nav aria-label="Primary">`, `<main id="main">`, a skip link
  ("Skip to content") as the first focusable element.
- Every interactive element is reachable and visibly focused (`base.css` provides the ring);
  icon-only buttons need `aria-label` from the existing enums; decorative icons get
  `aria-hidden="true"`.
- Nav state communicated: `aria-current="page"`, `aria-expanded` on collapsibles.
- Breakpoints to check at minimum: 1440, 1024, 768, 390 — no horizontal page scroll, tables
  scroll inside their own container, drawer covers content, sidebar hidden below desktop.
- `@media print` still works (`.noprint` on nav/drawer/notices; readable dark-on-white).

## Verification (record the artefacts)
```bash
source .nenv/bin/activate && npx ng serve --configuration development-static > /tmp/fe-serve.log 2>&1 &
# poll /tmp/fe-serve.log until "watch mode enabled", then screenshot the shell at 3 widths
CHROME=~/.cache/puppeteer/chrome/linux-159.0.8154.112/chrome-linux64/chrome
"$CHROME" --headless --disable-gpu --screenshot=/tmp/shell-1440.png --window-size=1440,900 http://localhost:4200/
"$CHROME" --headless --disable-gpu --screenshot=/tmp/shell-390.png  --window-size=390,844  http://localhost:4200/
```
Also confirm in the served DOM: one `<nav>` per viewport state (not two menus in the DOM at
desktop), `aria-current` present on the active item, session chip present.

## What NOT to do here
- No changes to API calls, routes or the `/.` convention.
- Do not restyle individual feature screens beyond swapping them into `PageShellComponent`
  (prompt 07).
- No new colour literals — tokens and `.az-*` only (prompt 05 discipline).

## Definition of Done
- `app.component.html` no longer contains the duplicated menu; the nav tree is rendered once
  per viewport from `NavService` (`grep -c 'menu-list' src/app/app.component.html` → 0).
- Drawer is a real dialog (focus trap, Escape), sidebar state persists across reloads.
- Session chip replaces the bare countdown and turns warning/danger as time runs out.
- Dashboard is a card grid of links; notices render from `NoticeHostComponent`.
- Screenshots at 1440/390 attached or referenced in `prompts/06-shell-notes.md`, plus a
  keyboard-path walkthrough (skip link → nav → content) and the build gates green.
