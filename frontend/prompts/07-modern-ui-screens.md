# Prompt 07 — Modern UI, Screen by Screen

## Objective
Restyle every route onto the prompt-06 shell and the prompt-05 tokens, area by area, in
behaviour-preserving increments. **No new features, no API changes.** Each cluster below is
its own commit (or PR) with the build gate green and a screenshot.

Screens are enumerated by route (`src/app/app.routes.ts`):

| Area | Routes → components |
|---|---|
| Shared | `/` main · `profile-settings` · `profile-gallery` (list-profiles) · `profile-administration` · `global-settings` · `user-guide[/:id]` · `data-reporting` · `profile-backups` · `messages` · `**` error |
| Resources ("facilities") | `facilities-overview` (list-resources) · `categories-recipes` (processes → categories + recipes) · `materials` (samples) · `equipment` (tools) · `operators` · `qualifications` · `facilities/backups` |
| Runsheets ("experiments") | `sheets[/:id]` (list-runsheets) · `new-sheet` · `sheet/:id` (view-runsheet + header/steps/step/child-edit-step/parent-step) · `experiments/backups` |
| Scheduling | `create-schedule` · `automated-updates` · `schedule[/:id]` (scheduling-master + view/edit-schedule + make-booking + gantt-chart) · `timeline[/:id]` (timeline-master + view/edit-timeline + make-booking-timeline) · `event-log` |

## A. Shared patterns to establish first (then reuse everywhere)
1. **Data table**: one `.az-table` (prompt 05) markup recipe — sticky header, muted column
   titles, row hover, right-aligned numerics, `--az-radius` container, horizontal scroll
   wrapper on narrow viewports, `.az-skeleton` rows while loading, `EmptyStateComponent` for
   `[]`. 22 templates render tables; convert them to this one recipe.
2. **Toolbar row**: page actions (add / refresh / hide-inactive / export) in the shell's
   actions slot — primary action `.az-btn-primary`, secondary plain buttons, destructive
   `.az-notice-danger`-consistent styling, icon + label (icon-only only on mobile),
   `[disabled]` bound to the prompt-04 `RefreshGuardService`.
3. **Inline edit rows** (this app edits rows in place): wrap each editing row in a
   `.az-card`-styled sub-panel with a labelled field grid (`.az-field-label` + `.az-divider`),
   instead of the current wall of `control has-icons-left` + `field has-addons`.
4. **Form validation feedback**: `.az-notice .az-notice-danger .az-notice-sm` under the
   offending field (never a full-width banner), plus `aria-invalid` + `aria-describedby`.
5. **Dialogs**: all 16 modals on `.az-dialog` (prompt 03 B16 + prompt 05), with a shared
   `ConfirmDialogComponent` for the recurring "delete X?" flows.
6. **Switches/checkbox groups**: the `.az-switch` component (35 sites) and `.az-checklist`
   for multi-select lists (days of the week, category flags).
7. **Status pills**: `active` / `inactive`, booking states, backup states → one `.az-pill`
   family (success/warning/danger/muted) so status colour means the same thing everywhere.

## B. Resources area (CRUD-heavy, mostly identical shapes)
`tools` (equipment), `samples` (materials), `operators`, `qualifications` are four
near-clones of the same pattern (add-form + list + per-row edit + confirm-delete +
`hide_inactive` + `enable_refresh` cooldown).
- Convert all four to the A-patterns, and while doing so let them share small presentational
  pieces (`<app-crud-toolbar>`, `<app-week-days-picker>`, `<app-time-range>`) — the day/time
  pickers are copy-pasted between `tools` and `operators`
  (`week_days_checkboxes`, `day_names`, `limitTimeInput()`).
- `list-resources` (facilities overview) is a search page: make the search field the
  protagonist (autofocus, clear button, result count, `.az-table` results), with
  `EmptyStateComponent` when nothing matches.
- `processes` → `categories` + `recipes`: a two-pane master/detail (category tree left,
  recipe detail right) using `.az-card` panels; collapse to stacked cards on mobile. This is
  the app's most complex edit flow — keep every field, including the 8 boolean category flags
  rendered as `.az-switch`es.
- `facilities/backups` + `experiments/backups` are thin wrappers around
  `shared/backups/backups.component.ts` (276 lines) — restyle that **one** component and both
  routes follow; only their `backup_type` and header differ.

## C. Runsheets area
- `list-runsheets` (255 lines) has localStorage-persisted filters
  (`page_size`, `filter_state`, `filter_age`, `filter_user`): present them as a filter bar
  with pills + a page-size select, keep the persistence keys exactly as-is (they survive
  upgrades today), and show the active filter set in the empty state.
- `new-sheet`: a single focused form card, step-by-step affordance, no page-wide banner.
- `sheet/:id` (`view-runsheet` 290 lines + `header` 355-line template + `steps` 367 +
  `step` 378 + `parent-step` 225 with the `@revolist` grid + `notes`): this is the product's
  heart and its densest screen.
  - Establish a clear hierarchy: sheet header card (id, state, dates, owner, actions), then
    the step list as a card per step with a compact meta row and expandable detail.
  - The `@revolist` grid inside `parent-step`: do **not** rewrite it; put it in a bordered
    `.az-card`, give it a min-height so it does not collapse, and theme its container/header
    via its own class overrides (keep its own stylesheet loading intact — note in the notes
    file what had to be overridden and why).
  - Print output matters here (the `@media print` rules and `.noprint` exist): verify a sheet
    still prints as a usable document after the restyle.


## D. Scheduling area (the hardest visuals — keep them legible)
- `scheduling-master` (402 lines) hosts tabs per schedule plus `view-schedule` /
  `edit-schedule` (595-line template) / `make-booking` (428) / `gantt-chart` (539 lines of
  home-grown grid): give tabs real tab semantics (`role="tablist"`, arrow-key navigation,
  `aria-selected`), and keep the URL-driven tab ids intact (`/schedules/schedule/:id/.`).
- Gantt/timeline: tokenise every colour (`--az-primary` for bookings, `--az-surface-alt` for
  the grid, `--az-border` hairlines, `--az-warning` for conflicts), keep the current
  drag-and-drop behaviour (`@angular/cdk/drag-drop` is already used in `create-schedule` and
  `edit-schedule`), and make the time axis readable: sticky day/hour header, DST boundaries
  handled per prompt 03 B13, a "now" indicator in `--az-danger`.
- `create-schedule` / `automatic-update` / `event-log`: a stepped card flow
  (`.az-divider` between steps), a `.az-table` for the log with a status-pill column and a
  sticky filter row; long-running progress uses the notice system, not ad-hoc `setTimeout`
  text.
- Booking dialogs (`make-booking`, `make-booking-timeline`, `edit-schedule-timeline`):
  `.az-dialog` with a form grid, conflicts as `.az-notice-danger`, primary action disabled
  while a request is in flight.

## E. Shared screens
- `profile-settings` / `profile-administration` (584-line template, 450-line class) /
  `global-settings` (228): grouped `.az-card` sections (identity, security, notifications, …)
  with a sticky save bar; password/2FA flows get their own notice states; the profile-picture
  uploader becomes a drop-zone card. Keep every privilege gate from prompt 03 B11.
- `list-profiles` (gallery): card grid with avatar, name and role pill; keyboard selectable.
- `messages`: list + compose as a two-pane layout (stacked on mobile); `ngx-linky` keeps
  links clickable — do not remove it here.
- `user-guide` (**1235-line template**): split into a section nav + content cards
  (`.az-card` per topic, `.az-links` for cross-references). Restyle only — do not rewrite the
  text, and keep every `$localize` unit (ids are hashed from the text).
- `data-reporting`: filter card + results `.az-table` + totals row; export in the actions
  slot; keep the `document.createElement('a')` download logic (guarded in prompt 03 B1).
- `error`: themed card, human message, back action.

## F. Cross-cutting rules for every screen
- Delete per-page `<div class="notification …">` blocks in favour of `NoticeHostComponent`.
- Replace `hero is-link` / `has-background-dark` / `is-light` page wrappers with `PageShell`
  + `.az-surface` (the prompt-05 greps must keep falling).
- Loading = `.az-skeleton`; empty = `EmptyStateComponent`; never a blank table.
- Every list gets a stable `track` in `@for` (`track item.id`) — no index tracking on
  mutable lists.
- All labels/placeholders keep coming from the `*.enums.ts` `$localize` objects; no new
  hardcoded strings and no message-text edits.
- Screen-level a11y pass each time: one `h1` per page (from the shell header), labels bound to
  inputs, focus returned correctly after a dialog closes, 390 px width usable.

## Verification (per cluster, not just at the end)
```bash
source .nenv/bin/activate && npx ng serve --configuration development-static > /tmp/fe-serve.log 2>&1 &
CHROME=~/.cache/puppeteer/chrome/linux-159.0.8154.112/chrome-linux64/chrome
# one screenshot per route touched (the static config needs no backend):
"$CHROME" --headless --disable-gpu --screenshot=/tmp/route-tools-1440.png --window-size=1440,900 \
  "http://localhost:4200/facilities/equipment/."
```
The console must be clean (no `NG0…` warnings), and the same route at 390 px must not scroll
horizontally.

## Definition of Done
- Every route in the table renders on the new shell, with 1440 + 390 screenshots of one
  representative screen per cluster referenced in `prompts/07-screens-notes.md`.
- `grep -ro 'has-background-dark' src/app --include=*.html | wc -l` → 0;
  `grep -rn 'notification is-' src/app --include=*.html | wc -l` → 0;
  `grep -rn 'hero is-link' src/app --include=*.html | wc -l` → 0.
- The revolist grid still works (`/experiments/sheet/<n>/.` in the static build, add a parent
  step); booking drag-and-drop still works; a sheet still prints.
- `npm run build` + `npx ng build --configuration production-static` exit 0;
  `npm run extract-i18n` reports **no new and no obsolete** units (proof no string drifted).
