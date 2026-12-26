# Azura ELN `frontend` — Release Report (rebuild series, prompts 01–10)

Release: **version 1.36** (1.34 → 1.35 at prompt 10; → **1.36** with the
post-release follow-up `11-followup-dialog-a11y-and-blocking-notes.md`; bumped in
`src/app/app.environment.core.ts`; the
side-nav shows it). Branch `upgrade/frontend-angular`. This report aggregates the
per-prompt notes (`prompts/01…09-*-notes.md`) plus the prompt-10 verification matrix;
working detail lives in `prompts/10-release-hardening-notes.md`. Every number below
traces to a log file, grep or spec name cited inline.

## 1. Environment

| | Before (prompt 01) | After (prompt 02 → release) |
|---|---|---|
| Node (`.nenv`) | 26.13.1 — flagged "(Unsupported)" by CLI 18 | 26.13.1 — no marker at Angular 22 |
| npm | 11.20.0 | 11.20.0 |
| Angular CLI / core | 18.2.21 / 18.2.14 | **22.3.4 / 22.3.4** |
| TypeScript | 5.5.4 | **6.0.3** (Angular 22 baseline) |
| `npm audit` | 76 vulnerabilities (5 critical) | **3** (1 moderate, 2 high) — 02 §audit |
| Lockfile | none | `package-lock.json` generated + committed at prompt 01 (1045 resolved packages), kept in sync through every upgrade |

The four intervening majors were applied one per commit, gates green before each
commit (`02-upgrade-notes.md` §4). `ng update` silently skips `@angular/cdk` and
`@fortawesome/angular-fontawesome` at every step — handled manually per major.

## 2. Bugs fixed (audit B1–B16, `03-audit-notes.md`)

| # | Status | One-line proof |
|---|---|---|
| B1 | FIXED (prerender/SSR crash) | build log: 0 × "content returned was empty", 0 × `ng-localhost` ERROR (was 14) |
| B2 | FIXED (unguarded error access) | `grep -rn 'err\.error\.detail' src --include=*.ts` → 0 (72 sites migrated to `describeApiError`) |
| B3 | FIXED (worst timer leaks) | `ngOnDestroy` cleanup in app/gantt/scheduling-master + subclass `override` chains; spec-covered |
| B4 | FIXED (TooltipDirective) | spec: 20 hover cycles → body holds 0 tooltip nodes; `aria-describedby` set/clear |
| B5 | FIXED (NotificationDirective) | spec: no stacking, removal on destroy, destroy-before-timer safety |
| B6 | DEFERRED at 03 → shipped in 06 | deep-route language switch keeps path + `aria-current`; probe flow B2 |
| B7 | FIXED (cookie parsing) | `app.service.spec.ts`: 7 `getCookie` tests (quoted Django values, absent, empty jar…) |
| B8 | FIXED (ngsw-config) | `app` asset group prefetches `.js` (was `/*.js.gz` matching nothing); now 55 URLs incl. main/polyfills/styles |
| B9 | FIXED (budgets) | interim 2.6/3 MB replaced by measured 1.4 MB warn / 1.7 MB error (08 §7) |
| B10 | FIXED (invalid CSS) | `.table` block tokenised; stray `color` keyword and hardcoded hex gone |
| B11 | DEFERRED at 03 → resolved in 04 | `selected_shortcuts: any` and the privilege-literal pattern typed/relocated (04 §) |
| B12 | VERIFIED + COMMENTED | backend enforces via signed JWT claims (`backend/shared/views.py:78-109`); cookies are UX-only, commented in `app.environment.core.ts` |
| B13 | FIXED (follow-up 11) | scheduling-master: `slotCount()` real-minute spec (25 h → 101, 23 h → 93) + stale-`intervalStart` spec; gantt: header cells are calendar slices flexing by real minutes — 4 specs incl. DST changeover alignment + leap day |
| B14 | FIXED (cleanups) | 444 `tooltip="{{…}}"` → `[tooltip]`; `read_success` → `read_fail` key rename |
| B15 | FIXED (static `checked=`) | `grep -rn 'checked=' src/app --include=*.html` → 0 (35 sites) |
| B16 | DEFERRED at 03 → FIXED in follow-up 11 | `AppDialogDirective` on all 15 overlay sites: `role="dialog"`/`aria-modal`/labelling, CDK focus trap + restore, topmost-only Escape, scroll lock; 7 directive specs |

**Prompt-10 additions** (exposed by the runtime proof, see hardening notes §B):
print output hid nothing (`.noprint` lost a cascade tie to component CSS → `!important`);
the notices live region did not exist before its first notice (now always rendered);
the demo SSR server faked `/backend/api/*` with cacheable 200 HTML (now 404 + `no-store`);
140 × NG0955 duplicated track keys in the dev build (`track day` on single-letter
weekday labels → `track $index`); one colour literal on the skip link → `var(--az-on-primary)`.

## 3. Architecture (prompts 04, 06, 07)

- **One icon registry**: `src/app/core/icons.ts` — `provideIcons()` registers the solid
  pack once via an `APP_INITIALIZER` that lazily `import()`s
  `@fortawesome/free-solid-svg-icons`; it is the only `addIconPacks` call site left
  (DoD grep). The pack stays out of the initial payload (`helicopter` = 0 in initial
  JS; lazy chunk 985.10 kB).
- **Session / nav / notification consolidation**: `session.service`, `nav.service`
  (single navigation tree shared by sidebar + drawer) and the shared
  `NotificationService` (`.az-notice` feed with auto-dismiss) replaced per-component
  duplicates; the shell grid lives in `src/app/layout/`.
- **Typing delta** (`grep -rc ': any' src/app` summed): **277 → 183** at prompt 04,
  **128** at release (further reduction in the 08/09 typing passes). Target ≤183 ✓.
- **Static-demo decision**: `*.service.core.ts` (HTTP) + `*.service.ts` (live subclass)
  + `*.service.static.ts` (hard-coded fixtures), swapped by `fileReplacements` in
  `production-static`/`development-static`; `environment.STATIC` drives the "Demo
  version with static content" banner; `app.component.static.ts` overrides
  `readExpirationDate()` so the demo never logs out. Kept as a supported build
  configuration, not a hack.

## 4. Design & accessibility (prompts 05, 06, 07 + 10)

- Theme adoption: `src/themes/` token layer (`--az-*`) wired in the `styles` array in
  the documented order; ~13 component CSS files tokenised; `.az-table` upstreamed
  frontend → theme → copied back. Evidence: computed-style + contrast probes
  **15/15 PASS** (05 §6), styles bundle carries `--az-primary` / `.az-table`
  (re-verified in the release build), screenshots in `prompts/screenshots/`.
- Accessibility outcomes: skip link → `#main` (visible focus, token colour), drawer
  `role="dialog"` + `aria-modal="true"` + Escape-closes, `aria-current` on breadcrumbs
  and the active locale, `aria-expanded` on nav accordions, tooltips via
  `aria-describedby`, notices announced in an **always-present** `aria-live="polite"`
  region (fixed at prompt 10), no horizontal scroll at 390/768/1024/1440.

## 5. Performance (prompt 08, re-verified at release)

| Artefact | Before | After |
|---|---|---|
| Initial total (en) | 1.27 MB raw / 185.21 kB transfer | 1.27 MB / 185.11 kB (release build) |
| `styles-*.css` | 706.26 kB | 706.27 kB |
| `main-*.js` | 530.87 kB | 530.34 kB |
| icon pack (lazy) | 985.10 kB | 985.10 kB |

Top lazy chunks (release build): icon chunk 985.10 kB, `chunk-*` 119.64 kB,
`view-runsheet` 101.96 kB, `timeline-master` 68.42 kB, `user-guide` 47.33 kB,
`processes` 45.92 kB, `profile-administration` 29.46 kB, `create-schedule` 25.10 kB.
Every route is `loadComponent`; budgets are measured: `initial` 1.4 MB warn / 1.7 MB
error, `anyComponentStyle` 3 kB warn / 4 kB error — **0 budget warnings, 0 errors**.
The payload is unchanged by design: prompts 03/04 already did the splitting; prompt
08 verified it, locked it with budgets, and added hidden-tab polling reduction +
profile-image CLS/lazy fix.

## 6. i18n & tests (prompt 09, re-run at release)

- **Tests**: `npm run test:ci` → **283/283 SUCCESS**, exit 0 (164 at prompt 08 → 283
  after the 09 coverage pass; notice-host spec updated at prompt 10, still green).
- **i18n**: `npm run extract-i18n` exit 0; `node scripts/i18n-diff.mjs` → source 694
  units vs **6 target catalogs** (nl/de/fr/es/pt/it) × 694 — **0 missing, 0 obsolete,
  0 empty**; the drift check runs in CI so a reworded `$localize` source silently
  unlinking translations turns the build red.
- **Translator hand-off**: the 10 prompt-06 shell units were written by hand as
  *proposed* translations and are flagged for translator review before release
  (`09-i18n-notes.md` §4.2, id list there); `scripts/i18n-add-missing.mjs` kept for audit.

## 7. Known issues & follow-ups

- **Live-backend session behaviour unverified**: no `../backend` reachable on
  `http://localhost:8000` during the release run, so countdown ticks, warning/danger
  thresholds, expiry modal + `/portal` redirect and logout cookie clearing were not
  exercised (stated, not faked — hardening notes §G).
- **DST edges**: RESOLVED in follow-up 11 — the scheduling-master blocking grid
  counts real elapsed minutes (`slotCount`) and the gantt header rows are
  calendar slices flexed by their real-minute width, so headers, items and the
  blocking grid share one axis across 23/25-hour days (specs over a detected
  DST changeover + a leap-day window). **Live-backend confirmation**: headless
  Chrome (Europe/Amsterdam) against the prod build + real `localhost:8000`
  backend renders the two-week window over Sun 25 Oct 2026 with that day shown
  exactly once at the 1500/1440 width ratio, every cell within 2 px of its
  real-minute proportion and header/item axes coincident — 16/16 geometry
  checks, 0 console errors (`screenshots/fe-live-gantt-today.png`,
  `screenshots/fe-live-gantt-dst.png`).
- **Dialog keyboard semantics**: all 15 overlays carry the B16 contract now
  (follow-up 11); still open from B15 — convert the 35 switch `(click)`
  handlers to `(change)`/`valueChanges` so keyboard toggles fire side effects.
- **Theme packaging**: promote `src/themes/` to an `@azura/theme` internal package
  (3-step contract already maps 1:1 — `src/themes/README.md`).
- **portal ↔ frontend shared component library** for the duplicated utilities.
- **Auth route guard**: the app relies on cookies + redirects, not guards; a guard
  route would centralise it.
- **OnPush** conversion of the 44 screen components; **`@defer`** on scheduling
  timelines after the EventEmitter decoupling; **karma builder** migration off the
  deprecated `@angular-devkit/build-angular:karma`.
- **snake_case/camelCase** inconsistency across services/templates: dedicated sweep.
- `@revolist/angular-datagrid` was already removed as unused in prompt 03 — no
  replacement work outstanding.
- CSP/HSTS headers: nginx-side task, out of scope for this repo.

## 8. How to verify this release yourself

```bash
cd /home/ronald/git/Azura-ELN/frontend && source .nenv/bin/activate
# A. matrix (all must exit 0)
npm run build                                   > /tmp/v-prod.log   2>&1; echo "prod=$?"
npx ng build --configuration production-static > /tmp/v-static.log 2>&1; echo "static=$?"
npx ng build --configuration development        > /tmp/v-dev.log    2>&1; echo "dev=$?"     # expect 0 NG0955
npm run test:ci                                 > /tmp/v-test.log   2>&1; echo "test=$?"
npm run extract-i18n                            > /tmp/v-i18n.log   2>&1; echo "i18n=$?"
node scripts/i18n-diff.mjs                      > /tmp/v-diff.log   2>&1; echo "diff=$?"
# A. artefacts
grep -ci budget /tmp/v-prod.log; find dist/frontend/browser -name index.html | wc -l
# B/C/D greps
grep -rn 'err\.error\.detail' src --include=*.ts | wc -l          # 0
grep -rn 'checked=' src/app --include=*.html | wc -l              # 0
grep -rn '#[0-9a-fA-F]\{3,8\}' src/app --include=*.css | wc -l    # 0
grep -rn ': any' src --include=*.ts | wc -l                       # 128 (<=183)
grep -rn 'innerHTML' src/app --include=*.html | wc -l             # 5 (reviewed)
```

Runtime proof: serve the static build (`node dist/frontend/server/en/server.mjs`,
port 4000) and walk `prompts/10-release-hardening-notes.md` §B with a headless
browser; screenshots land in `prompts/screenshots/`. Release-run result: **7/7 flows
PASS** (round 3, `PROBE3_EXIT=0`) — nav sweep, deep-route language switch, tools CRUD
with notices, runsheet filter/open/print, scheduling gantt + resource modal, offline
service-worker shell, and the a11y/responsive sweep.

---

*Release notes: committed on `upgrade/frontend-angular`; version bumped 1.34 → 1.35,
then → 1.36 with the post-release follow-up (`prompts/11-followup-dialog-a11y-and-blocking-notes.md`).
Matrix rounds 2–3 (post-hardening) results are in
`prompts/10-release-hardening-notes.md` §A (builds/tests/i18n) and §B (runtime flows,
7/7).*