# Prompt 13 notes — locale-aware date & time fields

Companion to the "Invalid date" fix in `982d7406`. Measured 2027-01-02 on
Chrome-for-Testing 159, `.nenv` node, Angular 22.3.

## 1. Why the native controls had to go

Global settings offer two clock/date conventions — **24h D/M/Y** (`en-GB`) and
**12h M/D/Y** (`en-US`). Every time and date input in the app was a native
`<input type="time">` or `<input type="datetime-local">`, i.e. rendered with the
*browser's* locale, not the session's. A British operator on a US-configured
browser saw `12/25/2026 02:30 PM` where the schedule meant `25/12/2026 14:30`,
and vice versa.

Three levers were tested against a live page before giving up on the native
control; **none** changed its field order or clock:

1. `lang="en-GB"` on the `<input>` itself.
2. `<html lang="en-GB">` for the whole document.
3. CDP `Emulation.setLocaleOverride('en-GB')` (the lever the e2e harness has).

MDN states the same: the display format of these input types follows the
browser/OS locale and is not author-controlled. That closed the "just set an
attribute" option — the format is not a style, it is a rendering decision the
page never gets told about.

This is also the shape of the original bug: `Global settings` displayed
`Invalid date` because a value produced under one convention was parsed under
another. Commit `982d7406` fixed the *display* half; the *input* half needed
controls the app owns.

## 2. Decision: app-controlled text fields, unchanged model

Replaced the native controls with two `ControlValueAccessor`s that render in the
session locale while keeping **the exact model strings** the native control
used:

| component | selector | model | replaces |
| --- | --- | --- | --- |
| `TimeFieldComponent` | `app-time-field` | `'HH:mm'` | `<input type="time">` |
| `DatetimeFieldComponent` | `app-datetime-field` | `'YYYY-MM-DDTHH:mm'` | `<input type="datetime-local">` |

Because the model is untouched, nothing downstream changed: no service, no
`convertToUTCDateTime()`, no `limitDateTimeInputStartEnd()`, no backend. The
19 replacements are template-level swaps plus one `imports` entry per host.

Options that were rejected: shipping two builds with a per-locale `lang`
(useless per §1), a CDK/Material datepicker (pulls a theming surface and its own
locale plumbing into 9 screens for one field), and keeping native inputs with a
warning label (leaves the misread possible, which is the bug).

## 3. What landed

**`src/app/core/locale-datetime.ts`** — all parsing/formatting, no DOM:

- time: `parseTimeText` (accepts `14:30`, `2:5pm`, `235`), `timeMinutesToModel`,
  `formatTimeMinutes(minutes, locale)`
- date: `dateDisplayPattern` (placeholder template + `dmy` order),
  `formatDateParts`, `parseDateText` (locale order *or* ISO, day-first or
  month-first by the locale's pattern)
- combined: `parseDateTimeText` (a bare date keeps the clock the field had),
  `parseDateTimeModel`, `buildDateTimeModel`, `shiftDateTime`
- calendar: `firstDayOfWeekIndex` (Monday for `en-GB`, Sunday for `en-US`),
  `monthGrid`, `weekdayLabels`, `monthLabel`, `dayLabel`

**`src/app/ui/time-field/`**, **`src/app/ui/datetime-field/`** — inputs
`locale` (override, default = session), `step`, `min`/`max` (time only),
`ariaLabel`, `size`; output `change`; CVA in both directions.

`datetime-field` adds an `Intl`-labelled month popover: click the field or
Alt+ArrowDown, month chevrons, click a day. Month and weekday names come from
`Intl`, so all seven locale builds stay translated **without new translation
units** — nothing to add to the i18n pipeline.

## 4. Contracts the host code depends on

- **`change` fires on blur/step, never per keystroke** — the same moment the
  native control fired it. That is what keeps the existing rounders
  (`limitTimeInput`, `formatDateTimeInput`, `limitDateInput1hour`) correct; a
  per-keystroke emit would have them fight the user mid-typing.
- **Invalid text is rejected, not swallowed**: the field flags
  `aria-invalid`/`is-danger` and restores the previous display on blur, so the
  form control never receives junk the UTC converters would choke on.
- `RequiredValidator` matches the custom element, so `required` on
  `<app-time-field>` keeps working (verified in the specs; these are the repo's
  first two CVAs).
- **`syncInput()`**: Angular's `[value]` binding writes only when the bound
  string *changes*. Restoring a rejected value after a keystroke therefore needs
  an explicit `input.value = …`, otherwise the bad text stays on screen. Both
  components have this one-liner with a comment.

## 5. The popover cannot be `position: absolute`

The first version anchored the calendar `absolute` to the field, and that is
wrong here: Bulma gives `.modal-card-body` `overflow: auto`, and the booking and
edit dialogs live in exactly such a body — an absolute popover is clipped by it
or stretches it into a second scrollbar.

The popover is now `position: fixed` and `place()` computes viewport coordinates
from `getBoundingClientRect()`, flipping above the input when the bottom of the
screen is too close, clamped to 8px margins. `window` is touched only from
interaction handlers, so prerendering is unaffected.

Two facts measured while wiring the dismiss logic:

1. **`@HostListener` has no capture modifier.** `document:scroll.capture`
   registers a *bubble-phase* listener — the spec stayed red until `.capture`
   was dropped, proving the suffix is silently ignored.
2. A scroll inside a scroller such as `.modal-card-body` does **not** bubble, so
   no ordinary `window`/`document` listener ever sees it either.

Hence the dismiss listeners are added by hand in `setOpen()` — `document` scroll
with `capture: true`, plus `window:resize` — and removed again when the popover
closes and in `ngOnDestroy`. The spec covers all three cases, including a
non-bubbling scroll dispatched from a nested element.

## 6. Integration and verification

- 19 native inputs replaced across 9 templates (`tools`, `recipes`,
  `create-schedule`, `automatic-update`, `make-booking`(+timeline),
  `edit-schedule`(+timeline), runsheet `header`); 9 host `imports` arrays
  updated; dead `input.time-max-width` / `input.datetime-max-width` rules
  removed from `create-schedule.component.css` and
  `automatic-update.component.css`. `grep` finds no native control left in
  `src/` outside doc comments.
- `tsc --noEmit -p tsconfig.app.json`: clean. `ng build`: success, 376 s.
- Specs: `locale-datetime` 19, `time-field` 9, `datetime-field` 16; **full unit
  suite 346 SUCCESS** (302 before this work).
- `e2e/suites/write-scheduling.mjs`: `setDatetimeField()` types the ISO value
  into `app-datetime-field[formcontrolname=…] input`, dispatches `input` then
  `blur` — blur is the commit, matching the manual `updateOn: 'blur'` path the
  suite already uses for `code`/`previous_id`. Open/closed probes now target the
  host element.
- Live run 2027-01-02 (`e2e:up` → `e2e:live --suite=write:scheduling` →
  `e2e:down`): **16/16 PASS** in 30 s on the throwaway DB `azura_fe_e2e_21985`.
  Booking create/edit/delete each double-verified in PostgreSQL through the new
  fields, including the `stop<=start` rejection that leaves the dialog open, and
  the three `api-hygiene` checks (no console errors, no `/api/` 4xx-5xx, no NG0*).
  Note the suite id is `write:scheduling`, not `write-scheduling`.
- Untouched and still green: the `982d7406` display fix in
  `global-settings.component.ts` and its spec; `VERSION` stays `1.4`.

## 7. Known limits

- The popover has no roving keyboard focus: chevrons and day buttons are
  Tab-reachable, but arrows step minutes in the input instead of moving through
  days. Native pickers do more; this is the deliberate trade for locale control,
  and the input stays fully usable without the calendar.
- `time-field` has no dropdown; typing and arrow-stepping only.
- The calendar closes on scroll rather than tracking the field, which would mean
  repositioning on every frame.

## 8. Follow-up bug: `NG01203` on Operators → Edit settings

Reported after the swap: opening the settings panel of an Operator failed with
`NG01203: No value accessor for form control name: 'start_time'` and the two time
fields never appeared.

`OperatorsComponent` does not own a template: it points at
`templateUrl: '../tools/tools.component.html'` and overrides the enums. A
standalone component resolves a template's tags against **its own** `imports`,
not the ones of the class it extends, so the `TimeFieldComponent` that was added
to `ToolsComponent` was missing here. `app-time-field` became an unknown element,
`FormControlName` found no accessor, and the field threw.

Why nothing caught it earlier:

- `formControlName="start_time"` is a plain attribute and `(change)` is a DOM
  event, so the template still **compiled** — the failure is runtime-only.
- The panel is behind `@if(customization)`, and the Operators spec was a
  "should create" stub that never entered customization mode.

Fix: `TimeFieldComponent` added to the Operators `imports` with a comment naming
the shared-template coupling. Audited the same trap app-wide: of the nine
templates touched, exactly one is borrowed (`operators.component.ts`); the other
two subclass pairs (`make-booking-timeline`, `edit-schedule-timeline`) declare
their own templates and import what they use.

`operators.component.spec.ts` is now a real smoke spec (HTTP-backed inventory
load) that clicks the row's Edit settings button, asserts the two
`app-time-field`s render `08:30` / `16:30`, and that typing `9:05 am` commits
`09:05` to the form. Removing the import makes it fail with the reported
`NG01203` verbatim — the guard bites. Full unit suite: **348 SUCCESS**.


