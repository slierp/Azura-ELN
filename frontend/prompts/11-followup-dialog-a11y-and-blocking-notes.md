# Prompt 11 (follow-up) — Dialog A11y (B16) + Blocking-Grid Fixes (B13 + new defect)

Working document for the post-release follow-up after `10-release-report.md`.
Everything here traces to a command output or a spec name; logs live in
`/tmp/v-*.log` (dev2 / test3 / static2 / i18n2 / diff2 / prod4).

## A. B16 — the 15 hand-rolled modals now share one dialog contract

The B16 inventory in `03-audit-notes.md` stayed open through the release
("Suggested next prompt" in the report). Shipped here as
`src/app/ui/dialog/dialog.directive.ts` — `AppDialogDirective` — applied to
**all 15 `.modal-background` overlay sites across 8 templates**; the session
overlay in `app.component.html` already carried `role="alertdialog"` (prompt 06).

Contract while a dialog is open (directive-provided, CDK `FocusTrapFactory` —
same providers pattern as the prompt-06 drawer, which CDK 22 does not
root-provide):

- `role="dialog"` + `aria-modal="true"` (+ `tabindex="-1"`);
- named by `[appDialogLabel]`, else auto-`aria-labelledby` from the first
  `.modal-card-title` / `<p>` inside the dialog;
- Escape closes — but only the **topmost** open dialog (module-level stack),
  so the booking editor stacked over the fullscreen grid unwinds one layer at
  a time. The directive emits `appDialogEscape`; each site binds its existing
  close handler, so per-site close semantics (`cancelConfirm`,
  `cancelConfirmDelete`, `clear_show_toggle = false`, `cancelEdit`,
  `endClickSelect`, `resetResourceSelection`, `modal_mode_off`) are unchanged;
- CDK focus trap: focus moves into the dialog on open (first tabbable, else
  the dialog itself) and back to the opener on close; body scroll lock while
  open, released on close/destroy;
- SSR-safe (focus/scroll browser-guarded). A closed dialog sets **no**
  attributes, so prerendered markup is unchanged from prompt 10's.

Two usage shapes matching the two families:

| Family | Usage | Sites |
|---|---|---|
| `@if`-wrapped dialogs | `appDialog (appDialogEscape)="…"` (directive exists only while open) | backups `confirm_restore`; groups `confirm_delete`; edit-schedule `clear_show_toggle` + `edit_enabled`; edit-schedule-timeline ×2; make-booking `position_selected`; make-booking-timeline; view-schedule `resource_selected` — **9** |
| class-toggled fullscreen overlays (element always exists) | `[appDialog]="modal_active" (appDialogEscape)="modal_mode_off()" [appDialogLabel]="navfields.fullscreen"` | view-timeline; view-schedule; make-booking; make-booking-timeline; edit-schedule; edit-schedule-timeline — **6** |

Component `imports[]` updated in the 8 hosts: backups, groups, edit-schedule,
edit-schedule-timeline, make-booking, make-booking-timeline, view-schedule,
view-timeline.

Verification: `dialog.directive.spec.ts` — 7 specs: no semantics while closed;
contract + focus capture + scroll lock; explicit `appDialogLabel`; auto label
from `.modal-card-title`; topmost-only Escape with two stacked dialogs;
Escape ignored while closed; contract removed + focus/scroll restored on
close. `npm run test:ci` → **292/292 SUCCESS** (`/tmp/v-test3.log`,
TEST_EXIT=0).

Not done here (deliberate): keyboard *activation* semantics of the switches
(B15 follow-up idea "convert `(click)` → `(change)`"). The prompt-03 audit
verified the handler families converge with the native toggle +
`DefaultValueAccessor`, and keyboard Space on a checkbox *does* fire `click`,
so the conversion is speculative churn over 35 reviewed sites — left out;
not a defect.

## B. `createBlockingItems()` — DST slot grid + stale-cursor defect

`scheduling/scheduling-master/scheduling-master.component.ts`:

1. **B13 (scheduling-master half — FIXED here)**: the slot count was
   `1 + schedule_duration * 24 * 4`, a wall-clock count. Around a DST boundary
   the real span is 23 or 25 hours, so the blocking array ended one hour short
   of (or past) the range end and no longer matched the gantt's
   real-minute viewport axis. Now computed by the exported helper
   `slotCount(rangeStart, rangeEnd) = 1 + round(diff('minutes') / 15)` — real
   elapsed minutes, exactly what the TODO asked for ("no of intervals should
   increase/decrease in case of daylight saving time change").
2. **New defect found in this review (FIXED)**: the per-resource availability
   loop reused `intervalStart` **without rewinding it** — the settings loop
   above left it at the end of the range, so every resource after the first
   had its `week_days` / business-hours blocking evaluated an entire window
   late (e.g. a Friday window read as Saturday). The loop now rewinds
   `intervalStart = rangeStart` per resource (the item-creation loop below
   already reset its own cursor per element — the intended pattern).
3. **B13 (gantt half — stays RECORDED)**: the two-week-view duplicate column
   around the changeover is header-slot/CSS arithmetic in `gantt-chart`
   spanning four view modes; a DST-aware rework needs the dayjs timezone
   plugin plus visual sign-off. The raw TODO comment was replaced with a
   KNOWN LIMITATION block pointing at `03-audit-notes.md` §B13 so the comment
   is not the only artefact. Cosmetic impact only (no data loss).

Verification (`scheduling-master.component.spec.ts`, new suite):

- `slotCount` unit spec: 25-hour span → 101 slots, 23-hour → 93, zero-length
  → 1, day-based spans equal the minute-diff invariant — timezone-independent
  by construction.
- Grid spec over a Friday→Sunday window (2 days, Mon–Fri + 08:00–18:00):
  grid length equals `slotCount(rangeStart, rangeEnd)`; Friday 09:00 slot free,
  Saturday 09:00 slot blocked; **two identical resources produce identical
  grids** — this spec fails on the old code (second grid evaluated from
  Sunday), passes on the new.

## C. Gates (this follow-up)

| Gate | Result |
|---|---|
| `npx ng build --configuration development` | EXIT 0, **0 × NG0955**, 0 errors (`/tmp/v-dev2.log`) |
| `npm run test:ci` | **292/292 SUCCESS**, exit 0 (`/tmp/v-test3.log`) |
| `npx ng build --configuration production-static` | EXIT 0 (`/tmp/v-static2.log`) |
| `npm run extract-i18n` + `node scripts/i18n-diff.mjs` | exit 0, 0 missing / 0 obsolete / 0 empty (`/tmp/v-i18n2.log`, `/tmp/v-diff2.log`) |
| `npm run build` (prerender) | EXIT 0; 168 `index.html` (24 routes × 7 locales); 0 budget warnings (`/tmp/v-prod4.log`) |

`environment.VERSION` bumped **1.35 → 1.36**.

No new user-facing strings: `[appDialogLabel]` reuses the existing
`$localize`d `navfields.fullscreen`; catalogs unchanged (diff gate green).

## D. Gantt header DST fix (B13 second half) + leap-year proof

`getDatesBetweenTwoDates()` in `gantt-chart/gantt-chart.component.ts` stepped
by a fixed number of *real* minutes (`timeFramePeriod`: 60/1440) while the
labels came from *calendar* formats, merging repeats via `colspan`. A 25-hour
DST day produced two steps inside one calendar day → duplicated (and
double-wide) "30 Oct" column, and every later day boundary drifted off
midnight — while the item axis (`itemMetaCal`) already used real minutes, so
items stayed correct and only the header lied.

Fix (design: calendar slices + real-minute widths):

- Granularity now comes from the format token itself (`'HH'` → hours,
  `'DD ddd'`/`'ddd DD MMM'` → calendar days, `'MMM YYYY'` → calendar months);
  cursor advances with dayjs `add(1,'hour'|'day'|'month')` — inherently
  DST- and leap-safe; no clamping (months always iterate from `startOf('month')`).
- Each cell clips `[cursor, cursor+1 unit]` to the viewport and stores the
  slice's **real elapsed minutes** in the new `HeaderDetails.spanMinutes`.
- The `colspan`-merge logic is gone (no cell ever needs merging).
- The header `<table>` in all six scheduling templates becomes a flex row:
  each cell `flex-grow: spanMinutes`, so boundaries land exactly on the
  real-minutes axis the items use; `.time-sch-header-*` classes added to the
  shared `gantt-chart.component.css` (10em row-label mirrors
  `.time-sch-section`; 1px separators preserved). Body spacer `<td>` loops are
  unchanged.
- Consistent truncation is kept: `viewport.end = endOf('day')` is 1 ms short of
  midnight, so the last slice reads 1439 minutes — and the per-row span sums
  equal `currentPeriodMinuteDiff` exactly (asserted in specs).

Leap years (user question this session): safe **by construction** — every
cursor uses dayjs calendar arithmetic (`add(1,'day'|'month')`,
`add(n-1,'days').endOf('day')`), loops terminate at `viewport.end`, and spans
are real-minute diffs; there is no fixed days-in-month or 365-day constant in
the gantt path (same for `slotCount` in scheduling-master). 29 Feb is an
ordinary 24-hour column; the new spec over 26 Feb → 10 Mar 2024 pins it:
14 distinct day columns including "29 Thu", February's month cell spans all
four remaining days (5760 real minutes), and both rows sum to the viewport.

Verification (`gantt-chart.component.spec.ts`, 5 specs incl. the four new):
two-week DST-free window (one column per day, widths, row sums); DST 1-day
view (one hour column per *real* hour, single day column of 23/25 h);
two-week window over a **runtime-detected** DST changeover (portable to any
browser timezone, `pending()` where no DST exists — it runs on this CET
machine): changeover cell spans its real 1380/1500 minutes and every cell
boundary maps back to its calendar day on the item axis; leap window as above.

Live-backend runtime pass (after this commit): the real prod dist served with a
temporary nginx-style `/backend/api → localhost:8000/api` proxy + a temporary
admin/two-resources fixture (created and deleted via the Django shell).
Headless Chrome (Europe/Amsterdam) logged in, opened
`/en/schedules/schedule/.`, waited for `get-schedule-data`, zoomed to the
two-week period (drag + wheel), and stepped prev to the window containing
**Sun 25 Oct 2026**: 16/16 geometry checks (labels, month cells, real-minute
proportional widths ≤2 px, DST width ratio 1500/1440, header/item axis
coincidence ≤2 px) with 0 console errors; evidence in
`screenshots/fe-live-gantt-today.png` / `screenshots/fe-live-gantt-dst.png`.
Note for future runs (CORRECTED by prompt 12 §Verified facts — the original
sentence here claimed the dev backend "serves no CORS headers", which is
wrong): in dev mode the app does call `http://localhost:8000/api` directly
(`isDevMode()` in `core/api-client.ts`), but the dev flavour's CORS list is
already correct — an `OPTIONS` preflight with `Origin: http://localhost:4200`
answers `access-control-allow-origin: http://localhost:4200` +
`access-control-allow-credentials: true` (`dev.py`, list from
`AZURA_CORS_ALLOWED_ORIGINS`; re-measured by `e2e/doctor.mjs` whenever a
backend is up). Browser-side dev testing therefore needs no proxy and no
header injection against the dev backend. The same-origin/`/backend/api`
caveat only holds for a **prod** `dist` served without the nginx
`/backend/api` proxy — that path is exercised proxy-first by
`npm run e2e:prod` (prompt 12 §F).

