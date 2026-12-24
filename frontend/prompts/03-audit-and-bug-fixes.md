# Prompt 03 — Audit, Bug Fixes & Robustness

## Objective
Fix the concrete, verified defects below and apply behaviour-preserving hardening. No
visual redesign (prompts 05–07), no re-architecture beyond what a fix needs (prompt 04).
Every fix must be verifiable by a build, a log, or a headless check.

## Ground rules (reminder)
`cd /home/ronald/git/Azura-ELN/frontend && source .nenv/bin/activate` on every command;
`npx ng build --prerender=false` as the inner-loop gate; end with `npm run build` — this is
the prompt where the prerender gate must turn green.

## Confirmed defects

### B1. Prerender/SSR crash — `npm run build` is red end to end
Failure text (verbatim from the baseline log):
`ERROR ReferenceError: document is not defined at Object.<…> [as useFactory]` …
`An unhandled exception occurred: Cannot destructure property 'routes' of '(intermediate value)' as it is undefined.`
- **Locate it deterministically**: temporarily set
  `"prerender": { "discoverRoutes": false, "routes": ["/"] }` and re-run, then add routes
  back by bisection until the crash returns — that pins the component/DI subtree. Prime
  suspects are the DOM-heavy third-party pieces (`@revolist/angular-datagrid`, `ngx-linky`)
  and anything touching `document`/`window` at construction:
  `grep -rn 'document\.\|window\.' src/app --include=*.ts`.
- **Fix pattern** (apply everywhere it is needed, not only where it crashed):
  - Inject `DOCUMENT` instead of the global `document`; inject `PLATFORM_ID` and guard
    browser-only work with `isPlatformBrowser(this.platformId)`; prefer `afterNextRender`
    from `@angular/core` for DOM-touching initialisation.
  - A component that fundamentally needs a browser (the datagrid step) must render its grid
    only in the browser (`@if (isBrowser) { … }`) so SSR emits a placeholder.
  - `app.component.core.ts` reads cookies and can call `expireSession()` (→ `logoutWrapper()`
    → `location.href` after 300 ms) from `ngOnInit` — that must be browser-only, or
    prerender schedules navigation/HTTP work for every route.
- Remove the temporary `prerender` narrowing, restore the real config, and prove every
  discovered route prerenders: `find dist/frontend/browser -name index.html | wc -l`.

### B2. Unguarded error access — a malformed backend error breaks the screen
`this.error = \`${err.status} ${err.error.detail}\`;` appears **72 times in 28 files**
(e.g. `resources/tools/tools.component.ts:111,186,269,294`;
`resources/processes/recipes/recipes.component.ts:134,247,276,311,407`;
`shared/messages/messages.component.ts:106,124,152`). On an empty body, a plain-text body,
or a gateway error page, `err.error` is `undefined`/a string and `.detail` throws **inside
the error handler**.
- Add one typed helper in `src/app/shared/` (e.g. `api-error.ts`):
  ```ts
  export interface ApiErrorShape { status?: number; statusText?: string; error?: unknown }
  export function describeApiError(err: unknown, fallback: string): string { /* detail | message | string body | fallback */ }
  ```
- Replace **all 72 call sites** with
  `this.error = describeApiError(err, apiresponses.noresponse);`
  (`apiresponses.noresponse` = "No response from server" already exists in `app.enums.ts`).
- While there: `(res: any)` callbacks → the existing model classes; a wrong
  `err.status` should still show something useful.

### B3. Timer leaks — 239 `setTimeout` calls, zero `DestroyRef` / `takeUntilDestroyed`
Worst offenders:
- `app.component.core.ts`: `checkMessagesLoop()` (line 137) re-arms `checkMessages()` every
  60 s; `calcExpiration()` (275) re-arms itself every 60 s; plus `expireSession()` (232),
  `closeTopBar()` (249), `logout()` (238). `ngOnDestroy` unsubscribes the HTTP subscription
  **only** — the timer chains outlive the shell.
- `scheduling/scheduling-master/scheduling-master.component.ts:83`:
  `ngZone.runOutsideAngular(() => setInterval(() => this.refresh_loop(), 10 * 60 * 1000))`
  in the **constructor** with **no `clearInterval`** → keeps firing after the route is
  destroyed, touching dead state. `gantt-chart.component.ts:106` does clear its interval
  (see 114/119) — use it as the in-repo reference implementation.
- ~30 more components repeat `setTimeout(() => { this.save_success = false; }, 5000)`
  (23 files contain `save_success`).
- **Fix**: one `NotificationService` whose `scheduleNotice()` tracks ids and clears them via
  `DestroyRef` / `takeUntilDestroyed(this.destroyRef)`; named constants
  (`FAIL_NOTICE_MS`, `SUCCESS_NOTICE_MS`, `REFRESH_COOLDOWN_MS`, `EXPIRATION_TICK_MS`,
  `MESSAGES_POLL_MS`) instead of 3000/5000/10000 magic numbers; `interval(...).pipe(…)` for
  polling loops, and stop polling while `document.hidden`.
- Related small bug in the same file: `const id = this.route.snapshot.paramMap.get('id')!;`
  is non-null-asserted and then tested with `if (id)` — drop the `!`.


### B4. `TooltipDirective` leaks DOM nodes and untracked timers
`ui/tooltip.directive.ts`: `create()` appends a `<span>` to the document body (line 66);
`hide()` only sets `hidden = true` — the `removeChild` is commented out (line 49, "gave
errors but ideally would be removed"). The timer is scheduled with
`this._doc.defaultView.setTimeout(...)` and **no id is kept**, so a fast re-hover can act on
a detached node and the callback can fire after the host is destroyed. The class declares
`ngOnDestroy` without `implements OnDestroy`, and only detaches the *current* tooltip.
- Store the timer id; clear it on `show()`, `hide()` and destroy; detach the node created by
  the same `Renderer2`; type the class `implements OnDestroy`; drop `var` for `const`.
- Accessibility: `aria-describedby`, show on `focusin`/`focusout` as well as mouse, render
  nothing for an empty input, honour `prefers-reduced-motion` (the theme already declares a
  reduced-motion block in `src/themes/base.css`).
- Preferred alternative if it lands clean: delete the directive and use
  `@angular/cdk/tooltip` — CDK is already a dependency (used via `@angular/cdk/drag-drop`).

### B5. `NotificationDirective` stacks elements and can remove from a detached parent
`ui/notification.directive.ts` appends a child in `ngOnInit` and removes it with an
untracked 5 s `setTimeout`. Re-initialising the host stacks duplicates; destroying the host
first makes `removeChild` act on a detached parent. It also hardcodes Bulma
`is-success|is-danger|is-info is-light` — prompt 05 replaces those with the theme's
`.az-notice` family. Route this through the same `NotificationService` as B3.

### B6. Language switcher throws the user to the locale root
`app.component.html` hardcodes 14 anchors (`href="/en"`, `href="/nl"`, … — sidebar lines
110–116 and mobile menu lines 298–304). Switching language from
`/experiments/sheet/123/.` lands on `/nl/` instead of `/nl/experiments/sheet/123/.`.
- Introduce a `LanguageService`: the locale list (single source of truth), the current
  locale (derived from the URL prefix), and `switchUrl(lang)` that preserves the current
  path **and** query/fragment.
- Render both menus with `@for (loc of locales …)`; mark the active locale with
  `aria-current="true"`; keep the `/.` convention intact.

### B7. Session-expiry cookie parsing with magic offsets
`app.component.core.ts:155-160` finds the `expiration=` cookie and slices with
`substring(0, 11)` + `slice(12, -1)`; `readAccountPrivileges()` (197-227) repeats the
pattern with `environment.COOKIE.length`; `app.service.core.ts` has its own
`deleteCookieIfPresent()`. One malformed cookie and the countdown silently shows `08:00`
(the field's initial value) or the user is logged out early.
- Add `getCookie(name): string | null` to `AppService` (using the injected `DOCUMENT`), use
  it in all three places, and cover it with a unit test (well-formed, malformed, absent).
- The `expiration: Date = new Date()` + `expiration_str = '08:00'` defaults are misleading —
  show the "expired" text until a real value is read.

### B8. `ngsw-config.json` precaches **no JavaScript**
`assetGroups[0].resources.files` contains `/*.js.gz` instead of `/*.js`, so the service
worker installs an app shell with no code in it (the same bug was already fixed in portal).
Fix the pattern, then confirm the precache manifest in `dist/frontend/browser/ngsw.json`
lists the initial chunks.

### B9. Budgets that cannot warn
`angular.json` sets `initial` `maximumWarning: "4MB"` **and** `maximumError: "4MB"` in both
`production` and `production-static`; the actual initial payload is 2.36 MB raw, so a
regression only fails the build when it nearly doubles. Set `maximumWarning` just above the
current size and `maximumError` at a ceiling you can defend (prompt 08 finalises the numbers
— here it is enough that warning < error, and record both).

### B10. Invalid CSS declaration in `src/styles.css`
```css
.table { --bulma-table-background-color: color #2e333d; … }
```
The stray `color` keyword makes the declaration inert (the rule never applied) and the
hardcoded `#2e333d` / `hsl(0,0%,100%)` values bypass the theme. Prompt 05 replaces this block
with token-driven table styling; here, delete it or fix it to `var(--az-…)`.

### B11. `page-header` privilege gating with magic numbers
`shared/page-header/page-header.component.ts` takes `privileges_input: number` and maps
`2 → privileges.admin`, `1 → privileges.staff`, `default → ''`, while 20 templates pass raw
literals (`[privileges_input]=1`) and `selected_shortcuts` is typed `any`. Introduce a
`Privilege` enum (viewer/staff/admin) shared with the components that disable controls
(`this.disabled = type !== COOKIE_VALUE_STAFF && type !== COOKIE_VALUE_ADMIN` is repeated in
17 components), and type the shortcut maps. Behaviour identical.

### B12. Client-side privilege values are not a security boundary
`app.environment.core.ts` ships `COOKIE`, `COOKIE_VALUE`, `COOKIE_VALUE_STAFF`,
`COOKIE_VALUE_ADMIN` and components enable/disable UI from the cookie value. The backend is
the only real gate — verify (do not assume) that privileged endpoints are enforced server
side (`../backend`), and add a code comment where the UI gating explicitly means
"UX only". Do not weaken the UI gating; do not treat it as protection.

### B13. Daylight-saving correctness (documented TODOs, do not silently keep)
- `scheduling/scheduling-master/scheduling-master.component.ts:247` — "no of intervals
  should increase/decrease in case of daylight saving time change".
- `scheduling/gantt-chart/gantt-chart.component.ts:247` — "Has bug in case of wintertime;
  two columns on 30 Oct 2022 instead of one in two-week view".
Both compute slots as `duration * 24 * 4` fixed 15-minute intervals over a DST-sensitive
range. Either fix them with DST-aware dayjs calculations (the repo already depends on
`dayjs`) and prove it with a unit test around a DST boundary, or record a precise
reproduction + accepted-impact note in the notes file for the owner. Do not leave the TODO
comment as the only artefact.

### B14. Small, verifiable cleanups while you are in the file
- `shared.service.core.ts` `boolArrayToInt`/`intToBoolArray` are duplicated in 4 services
  (`convertAndFormatFromUTC*` too) — keep one copy (prompt 04 relocates it; here at least
  make the copies identical and note the dup).
- Misleading key name: `apiresponses.read_success` holds **"Could not access data"**. Rename
  the *object key* (e.g. `read_fail`) — the `$localize` message id is hashed from the text,
  so translations are unaffected; do not change the text.
- `tooltip`/`navfields` etc. are interpolated as `tooltip="{{tooltips.back}}"`; use property
  binding `[tooltip]="tooltips.back"` (also avoids re-escaping) — mechanical, template-wide.
- Remove the commented-out "Original" providers block in `app.config.ts`.

### B15. 35 switches bind `checked` as a static attribute while also using `formControlName`
`grep -rn 'checked=' src/app --include=*.html` → **35 hits**, all of the shape
```html
<input formControlName="active" type="checkbox" class="switch is-rounded is-link" checked="active" (click)="toggle_active(...)" />
```
`checked="active"` is a **static attribute whose value is the literal string "active"** — it
is always truthy, so the DOM starts checked regardless of the model, and the `(click)`
handler + `formControlName` fight each other (the same defect class portal fixed in its
prompt 02 B4/B5). Locations include
`resources/tools/tools.component.html:167,216`,
`resources/processes/categories/categories.component.ts` template lines 184,199,214,229 and
neighbours (11 files).
- Fix: remove the bogus `checked` attribute; let the reactive control own the value; keep the
  `(change)` handler if a side effect is needed (prefer `(ngModelChange)`/`valueChanges` over
  `(click)` so keyboard toggles work); verify the saved payload still matches what is shown.
- Prompt 05 restyles exactly these inputs (`.az-switch`), so fix the binding *here* and the
  look *there*.

### B16. 16 hand-rolled modals with no focus or keyboard contract
`grep -rn 'modal-background' src/app --include=*.html` → 16 occurrences (confirm-delete,
backups, booking dialogs, …). None declares `role="dialog"`/`aria-modal`, none traps focus,
and Escape does not close them.
- Minimal, behaviour-preserving fix in this prompt: wrap them in a small shared
  `ConfirmDialogComponent` (or `@angular/cdk/dialog`, already a dependency) that provides
  `role="dialog"`, `aria-modal="true"`, labelled-by the title, focus trap and Escape-to-close,
  then migrate the 16 call sites in a follow-up commit each. Prompt 07 finishes the visuals.


## What NOT to do here
- No colour/utility-class migration (prompt 05), no layout redesign (06–07), no bundle-size
  work (08) beyond the budget warning/error sanity fix in B9.

## Definition of Done
- `npm run build` (prerender ON) exits **0**; every discovered route prerenders; no
  `document is not defined` in any log.
- `grep -rn 'err\.error\.detail' src --include=*.ts | wc -l` → **0**.
- No untracked repeating timers: `grep -rn 'setInterval' src --include=*.ts` shows only ids
  that are cleared on destroy; shell polling loops stop on destroy (verify by navigating
  between two routes in the static build and watching the network tab for stray calls).
- Tooltip nodes no longer accumulate: after ~20 hovers, the body still holds ≤ 1 tooltip
  node (measure with a quick `document.querySelectorAll('.ng-tooltip').length` probe).
- `ngsw.json` precaches JS; budgets warn before they fail; `.table` invalid declaration gone.
- `npx ng build --configuration production-static` still exits 0.
- No `checked="<literal>"` left on a `formControlName` input
  (`grep -rn 'checked=' src/app --include=*.html | wc -l` → 0 or only `[checked]` bindings);
  every dialog is `role="dialog"` + `aria-modal="true"` + Escape closes it.
- `prompts/03-audit-notes.md` lists every defect B1–B16 with: fix commit, verification
  command + output, and anything deferred (with a reason) to prompts 04/08/10.

