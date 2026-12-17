# Schedule jobs — lifecycle, atomicity, mutual exclusion, integrity

> Prompt 17 (Phase 6c). Every claim below was checked against the checkout at the
> end of prompt 17; line numbers refer to that state. The HTTP contract is frozen —
> `tests/test_scheduling_contract.py` pins every status code and body shape quoted
> here, and `tests/test_scheduling_jobs.py` is the new evidence for the fixes.

## TL;DR

* **A failed run cannot destroy the previous schedule.** The write-back (delete of
  the replaced set + insert of the new set + settings bump) has been one
  `transaction.atomic()` since prompt 16 §9/C3; prompt 17 extended the same
  treatment to `clear-schedule`'s two DELETEs, `edit-priority-list`'s
  delete+inserts, and `run_update`'s `clear_all`/`clear_old` pair.
* **The recurring update could cancel a technician's started step** — the
  `include_ongoing` flag was collected by both callers and then ignored (a TODO in
  `run_update`). It is now honoured: with the flag False (the model default) a
  sheet with any ongoing step keeps out of the delete list entirely (§6).
* **A restricted session could prioritise — and read back — a sheet outside its
  prefix.** Information disclosure confirmed and fixed on both endpoints (§4).
* **`schedule_start` was `auto_now_add`**, so "start now = unchecked" silently
  discarded the user's chosen start. Fixed; the feature works (§5).
* **A crashed run cannot block future runs**: the prompt 15 advisory lock is
  session-level and releases itself when the holding connection dies (§3).

---

## 1. The job lifecycle

### 1.1 Endpoint table

All routes are staff-guarded (`check_authentication_staff`) except where noted.
"Concurrent" is what happens when the endpoint is called twice at once — the
question §1 of the prompt asks for per endpoint.

| endpoint | verb | writes | process | concurrent invocation |
|---|---|---|---|---|
| `get-schedule-creation-settings` | GET | nothing | none | read-only; last reader wins, no state to corrupt. Prefix-filtered for restricted sessions (§4). |
| `edit-priority-list` | PUT | replaces the whole `SchedulingPriorityItem` table (delete + inserts, **one transaction**) | none | last writer wins; the transaction means a failed replacement never leaves a half-empty list (§4). |
| `create-schedule` | PUT | settings row 1 (`ScheduleCreationSerializer`), then starts a `WorkerProcess` child | **starts** a run | second call refused: in-process `worker.is_alive()` **or** the cross-process probe `scheduler_run_in_progress()` → `APIException('Work on schedule is already ongoing!')` (500, pinned shape). The child's own fail-closed lock is the final authority (§3). |
| `stop-signal-scheduling` | GET | event-log row `'Scheduler stop signal received'` | **signals** this process's child(ren) | idempotent — setting an `mp.Event` twice is harmless; nothing running → plain 200 (preserved). |
| `clear-schedule` | PUT | DELETEs `ToolItem`/`WaitItem` per `clear_switch` (**one transaction**) | none | refused while a run is in progress (in-process guard **and** the lock probe, prompt 17 §3): `APIException('Work on schedule is ongoing!')`. |
| `get-recurring-update` | GET | nothing | none | read-only. |
| `edit-recurring-update` | PUT | `RecurringAutomaticUpdate` row 1 (`last_update` is `auto_now`) | none — the mule picks the row up within its 3-hour recheck loop | last writer wins; a bad `week_days` now schedules nothing instead of crashing the mule (§6). |
| `update-schedule` | PUT | starts an `UpdateProcess` child (which holds the lock for the **whole** update) | **starts** a run | same refusal shape as `create-schedule`; `clear_old` is forced to 0 here (`views.py::UpdateScheduleView`), so a manual update never clears old items. |
| `get-schedule-data` | GET | nothing (auth only — ordinary users included) | none | read-only. `select_related` added (§7); shows the **pre-run** schedule while a run is in progress (§1.2 Q3). |
| `get-event-log-data` | PUT | nothing (auth only) | none | read-only; `{'data', 'num_pages'}` envelope, out-of-range page → last page (both preserved, §7). |
| `clear-event-log-data` | GET | DELETEs every `SchedulingEventLog` row | none | one statement = atomic; a failing run's error row is either before the clear (gone) or after it (kept) — no lost-write window (§7). |

`edit-schedule-item`, `delete-schedule-item`, `add-schedule-item` and
`ical-feed` are also lifecycle members (per-item CRUD for owners/controllers,
the calendar feed); they are outside the prompt's list and unchanged except the
§7 exception narrowing.

### 1.2 The four questions

**Q1 — `create-schedule` vs `update-schedule`:** `UpdateProcess` **inherits**
`WorkerProcess` (`services.py:53`), so the algorithm exists exactly once.
`run_update()` computes *which* sheets to reschedule, then calls
`self.read_schedule_settings(form)` + `self.run_scheduling()`
(`services.py:330-331`) — the inherited worker entry point. The difference is the
input: `create-schedule` schedules everything on the priority list from a fresh
start; `update-schedule` first deletes old items (`clear_all`/`clear_old`) and
reschedules the sheets whose items expired, from the update date. No duplicated
scheduler code.

**Q2 — Who triggers `RecurringAutomaticUpdate`:** `scheduling/mule.py` — the
uwsgi mule (`mule = scheduling.mule:run` in `uwsgi/uwsgi.ini`), not an external
cron (nothing in the repo schedules it). The mule builds an APScheduler
`CronTrigger` job (`perform_update`) from the row's `week_days`/`update_time`,
plus a one-shot missed-update catch-up at startup. Misconfigured hosts fail:

* **mule not configured** → the feature never fires, silently. This is the only
  *silent* failure left, and it is a deployment fact, not code.
* `enable=True, week_days=0` → the old code built `day_of_week=''` and APScheduler
  raised `ValueError` out of `run()`'s only loop; uwsgi respawned the mule — an
  unbounded restart loop with no record. Now: logged warning, no job, loop
  survives (`mule.py:121-123`).
* `week_days > 127` → bits past Sunday; the day-name index raised `IndexError`
  (measured at 128). Same restart-loop fate. Now: logged error, no job
  (`mule.py:125-128`).
* masks shorter than seven chars (the default `31` gives five) → the
  missed-update check indexed `reverse_list[update_today.weekday()]` and died on
  **any Saturday or Sunday** — the feature silently stopped working on weekends.
  Fixed by padding to seven chars (`mule.py:138`).

**Q3 — State machine for "a run is in progress":** the PostgreSQL session
advisory lock (`scheduling/locks.py`, prompt 15 §3) is the state — there is no
run table and no status column. `scheduler_run_in_progress()` is the fail-open
probe the views use; the child's fail-closed acquisition is the authority.
`get-schedule-data` during a run shows the **pre-run** schedule: the write-back
is one atomic transaction at the end (`utils.py:~556-631`), so readers see either
the old or the new schedule, never a mix. **The UI cannot tell a run is
underway** — the response carries no flag (`time` is just the server clock); the
only signals are the refusal messages on `create-schedule`/`update-schedule`/
`clear-schedule`. Adding a flag would change the response shape — deferred to the
owner.

**Q4 — `SchedulingEventLog` writers:** five writers, all through
`SchedulingEventLogSerializer`:

| message | writer | when |
|---|---|---|
| `'Started'` | worker `run_scheduling` (`utils.py:425`) | every run that got the lock |
| run summary (settings + `runsheets` JSON + `run_time`) | worker write-back (`utils.py:645-666`) | successful completion |
| `'Error: <exception>'` | worker `run()` (`utils.py:356`) and `UpdateProcess.run()` (`services.py:133`) | any exception the child catches |
| `'Scheduler stop signal received'` | `shutdown()` (`utils.py:328`) | stop-signal endpoint |
| `SKIPPED_RUN_MESSAGE` | `log_run_skipped_by_lock()` (`utils.py:397`) | child could not take the lock |
| `'Scheduling categories: ...'` | `utils.py:1473` | category warnings mid-run |

Failures **are** logged, with one honest exception: a hard kill (OOM, SIGKILL,
`--harakiri`) dies before any handler runs, so no row appears — but the lock
releases itself (§3) and the schedule is untouched (atomic write-back), so the
observable state stays consistent.

---

## 2. Atomicity — a failed run must not leave a half schedule

**2.1 `replace_existing` swap.** Already correct before prompt 17 (prompt 16
§9/C3): items are computed **first**, then in one `transaction.atomic()` the
replaced set is deleted and the new set bulk-created, followed by the single
`last_update` bump (`utils.py:~556-631`). A failure anywhere in the run leaves
the previous schedule byte-intact. Prompt 17 added the test that proves it:
write-back failure mid-transaction keeps the old items
(`tests/test_scheduling_jobs.py::test_failed_write_back_keeps_previous_schedule`).

**2.2 Replacement eligibility.** The prompt's `exclude(A, B)` defect
(`NOT (A AND B)` semantics) was already fixed in prompt 16: the worker loads
existing items with `filter(step_id__header_id__in=..., user_booking=False)`.
`user_booking=True` rows are therefore invisible to every delete in the write
back, `run_update`, and both `clear_all` paths. Proven by
`test_user_booking_survives_reschedule`: a manual booking inside a re-scheduled
sheet survives the run untouched.

**2.3 `clear-schedule`.** Per `clear_switch` (`views.py::ClearScheduleView`):

* `0` — **everything**, user bookings included (documented design: the body's
  `include_user_bookings` flag only gates switch 1);
* `1` — upcoming (`start__gte=now`) and/or past (`stop__lte=now`), user bookings
  only when `include_user_bookings`;
* `2` — all items of one runsheet **code**, user bookings included.

The two DELETEs are now one `transaction.atomic()` — previously a failure
between them could leave tools cleared and waits not. Refused while a run is in
progress (in-process guard + lock probe).

**2.4 `clear_old`.** "Old" = `start <= now - clear_old days`
(`services.py:~287-295`). A misconfigured value cannot delete the whole
schedule: the cutoff is bounded by the value itself, and `clear_old=0` (the
manual `update-schedule` form) means "off". The destructive combination
`clear_all + clear_old` is guarded: once `clear_all` has run, `clear_old` is
restricted to `user_booking=False` — otherwise the pair wiped every manual
booking older than the cutoff while rescheduling only scheduled sheets
(`services.py:267-295`). Both deletes share one transaction.

---

## 3. Mutual exclusion and signalling

| scenario | mechanism | outcome |
|---|---|---|
| two `create-schedule` | `worker.is_alive()` + `scheduler_run_in_progress()` + child's fail-closed lock | second refused with the pinned `'Work on schedule is already ongoing!'`; never both |
| `create-schedule` while `update-schedule` runs | `UpdateProcess.run()` holds the lock for the **whole** update (`services.py:107-144`), not just the write-back; `run_scheduling` reuses a pre-held lock (`_scheduler_lock`) | the create child fails fast, logs `SKIPPED_RUN_MESSAGE`, returns |
| `clear-schedule` during a run | lock probe in the view | refused `'Work on schedule is ongoing!'` |
| `stop-signal-scheduling` mid-run | `mp.Event` polled per interval | run terminates **consistently**: the write-back is atomic, so the schedule is either the previous one or the intervals processed so far — never partial rows; `'Scheduler stop signal received'` is logged |
| `stop-signal-scheduling`, nothing running | no children alive | plain 200 (preserved; pinned by the contract matrix) |
| scheduler dies (OOM, `--harakiri`, segfault) | session-level advisory lock releases with the connection | **no stale lock** — the next run starts; no TTL or heartbeat needed (`locks.py` docstring; pinned by `test_lock_releases_when_holder_dies`) |

The stop signal only reaches a child **this process** started (`self.exit` is an
inherited `mp.Event`); a run started in another uwsgi worker cannot be signalled
from here. The advisory lock is what fences the run across processes; the stop
signal is cooperative stop within one process. That asymmetry is by design and
documented at `views.py::StopSignalView`.

---

## 4. Priority list — uniqueness, CASCADE, and the disclosure

**4.1 Duplicate `order`/`header_id`.** Before migration `0002` nothing stopped
two rows sharing an `order` (then the scheduler's `order_by('order')` tie-break
was the database's choice — **not deterministic**), or one header holding two
slots. Both are now `UniqueConstraint`s (`SchedulingPriorityItem.Meta`), and
`migrations/0002_jobs_integrity.py` deduplicates first: keep the lowest
`(order, id)` per header, then the lowest `id` per duplicated order, then add
the constraints. `edit-priority-list` also rejects duplicate ids in the body
(pinned 400) and replaces the list atomically (§1.1).

**4.2 `header_id` CASCADE.** Deleting a runsheet removes its priority row.
**Intended** — the row has no meaning without the sheet, and the consumers
(`create-schedule`, `run_update`) read `order_by('order')` and never assume
contiguous orders, so gaps left by a cascade are handled. No change.

**4.3 Disclosure verdict — YES, it existed.** A restricted session
(`res=True, acc=0b001`) could `PUT` any header id into `edit-priority-list` and
read every active sheet's `id/code/prefix/name` back through
`get-schedule-creation-settings` — including sheets outside its prefix — and
could *schedule* them (the priority list feeds the scheduler verbatim). Fixed:

* `get-schedule-creation-settings` filters `headers` and `priority_list` by
  `get_prefix_list(payload['acc'])` when `res` is set (`views.py:170-181`);
* `edit-priority-list` refuses any id outside the prefix with
  `AuthenticationFailed('Access denied because of experiment sheet prefix!')` —
  the same vocabulary as prompt 12's `require_prefix_allowed`
  (`views.py:250-254`).

**Residual gap, reported:** prompt 09's *category*-level restriction is a
separate mechanism enforced on the runsheets read paths; the scheduling views
cannot check it without a category walk, so a restricted-by-category sheet whose
prefix *is* visible remains visible here. Prefix is the claim-based restriction
this app can enforce; category would need the shared mixin (deferred).

**4.4 `strict_prioritization` ordering.** The scheduler consumes
`selected_ids` in the stored `order` (`create-schedule` builds the form from
`order_by('order')`; `run_update` puts priority-list sheets first, then by
`priority`/`activation_date`). With the unique `order` constraint the stored
order is total and deterministic — the endpoint's order is the scheduler's order.

---

## 5. Settings validation — what each bad value did, and what happens now

| field | worker behaviour **before** | now |
|---|---|---|
| `start_time == end_time` + `business_block=True` | `process_resources` does `between_time(start, end)` on equal bounds → **every interval disabled**: an empty schedule with no error | convention documented and enforced: equal bounds mean "no restriction"; the view forces `business_block=False` for the combination (`views.py:323-324`) and `read_schedule_settings` agrees (`business_block_enable` requires `start != end`). Not rejected — the fixture itself relies on the convention |
| `schedule_duration` | any `PositiveSmallInt`; a 365-day duration multiplies every load array (`intervals × resources`): measured **35,040 intervals, ~185 MB RSS** for one run | serializer ceiling `max_value=366` (1 day above the measured blow-up point), `min_value=1`; clear API error |
| `week_days` | `0` → all flags False → empty schedule, no error; `>127` → bits past Sunday, undefined day mapping | serializer `1..127`; `0` rejected at the API (the model/mule keep `0` valid as "no days" — the worker test `test_weekday_bit_order_matches_convert_weekdays` pins the bit order, and the mule no-ops, §6) |
| `schedule_start` | **`auto_now_add=True`** → `pre_save` overwrote any supplied value on every save: a user who unchecked "start now" could not choose a start — the feature **did not work at all** | `default=timezone.now`; the serializer declares it writable; `create-schedule` passes it through. Feature works; pinned by `test_schedule_start_writable_on_create` |
| `strict_prioritization`, `replace_existing` | plain bools | confirmed: the worker re-reads the **same settings row** through `read_schedule_settings` on every run (fresh query, no cached copy) |

---

## 6. `RecurringAutomaticUpdate`

* **`week_days=0` default.** An admin enabling the update without setting days
  gets a logged no-op and **no** job — not an unexpected full clear (§1.2 Q2).
* **The missed-update catch-up (`check_updates`, the boot/deploy path).** Three
  rules, now all three real: (1) the week-day mask gates it — `reverse_list`
  holds one *character* per day, so the old `if not reverse_list[day]:` was dead
  code (`'0'` is a non-empty string, hence truthy) and the catch-up ran on days
  the mask excludes, i.e. a Mon–Fri update (`week_days=31` → `'1111100'`) could
  reschedule on a Saturday; (2) only a moment that has **already passed** can
  have been missed — the old code compared `last_run` (the previous run) with
  today's planned time regardless of the wall clock, so a deploy at 01:00 with
  the update planned for 03:00 fired immediately, hours early, and with an
  `update_date` in the future, which makes `run_update` count items that have
  not finished yet as "should be finished"; (3) the ten-minute grace stays, so a
  restart minutes after a successful run does not run it twice. Pinned by
  `test_mule_catch_up_skips_a_day_the_week_day_mask_excludes`,
  `test_mule_catch_up_skips_until_the_planned_moment_has_passed`,
  `test_mule_catch_up_fires_on_a_planned_day_after_the_planned_time` and
  `test_mule_catch_up_leaves_a_day_already_covered_alone`.
* **`clear_all` + `clear_old` precedence:** `clear_all` first (every non-user
  item gone, every scheduled sheet rescheduled), then `clear_old`; with
  `clear_all` set, `clear_old` is restricted to non-user items (§2.4). The two
  deletes share one transaction.
* **`include_ongoing` — could a recurring update cancel a started step?**
  **Yes, before prompt 17.** "Ongoing" = `operator_start` set, `operator_stop`
  empty; the flag was collected by both callers and ignored (the TODO in
  `run_update`), so any update after a step's stop time passed rescheduled the
  sheet and deleted the technician's in-progress booking. Now the guard is
  **sheet-level**: with the flag False a sheet with *any* ongoing step keeps out
  of `to_be_deleted` entirely — dropping only the ongoing step's row would still
  reschedule the sheet and destroy the work in progress
  (`services.py:238-256`). With `True` the old behaviour stands, by explicit
  admin choice. Pinned both ways by
  `test_recurring_update_respects_include_ongoing`.
* **`last_update` vs `last_run`.** `last_update` is `auto_now`: a manual save of
  the row bumps it too, so it cannot distinguish "ran" from "edited". Added
  `last_run` (nullable) — stamped **only after a successful child start** in
  both `perform_update` and `perform_delayed_update`
  (`mule.py:59, 89`); the missed-update check reads `last_run or last_update`
  (rows written before the field existed keep today's semantics until the first
  run stamps them).
* **The mule could not be imported at all.** `mule.py` imported
  `JobLookupError` from `apscheduler.exceptions` — a module that exists only in
  APScheduler 4.x. The pinned `apscheduler==3.11.3` (`requirements.txt`) has no
  such module, so `import scheduling.mule` raised `ModuleNotFoundError` and the
  uwsgi mule died at startup: the recurring update **never fired**, silently —
  the exact failure class §1.2 Q2 warns about, caused by code rather than by a
  misconfigured host. Fixed to `apscheduler.jobstores.base.JobLookupError`,
  where every 3.x release defines it (`schedulers.base` re-exports it).
* **Trigger proof:** `test_recurring_update_fires_and_changes_schedule` builds
  the exact form the mule's `perform_delayed_update` builds from the row and
  runs `UpdateProcess.run()` in-process; it asserts the expired fixture
  schedule is replaced with a fresh one anchored at the update date. The anchor
  is pinned *after* the last frozen stop and to a morning hour: an anchor on
  `datetime.now()` run in the evening cannot fit every step into the interval
  grid, and unscheduled steps are filtered away at itemization — the test would
  pass in the morning and fail in the evening. The `update_now=True` cron path
  is covered robustly by the `include_ongoing` test above.

---

## 7. Hygiene, queries, races

* **`print()` → logger.** All 14 (`utils.py` 10, `services.py` 4) go to
  `azura.scheduling` — the same stream the lock, the mule and the tests use.
  `scheduling/` is now print-free (the only `print(` left in the app are the
  four commented-out `#print(...)` lines and this session's own comment). The
  DoD's repo-wide-zero gate applies to the **last** app prompt, not this one;
  the prints that remain repo-wide are `tests/test_settings.py`'s `@@marker@@`
  subprocess protocol and `scripts/schema_diff.py`'s CLI report — both outside
  `scheduling`'s scope.
* **Bare `except:` narrowed** — ~33 in `views.py`, plus `services.py`, `mule.py`
  (6) and `utils.py`. Two error tuples are defined locally in `views.py`
  (`AUTH_ERRORS`, `LOOKUP_ERRORS`; precedent: `resources/views.py` — importing
  `runsheets.views` would re-export every view through its `__init__`).
  **Status-code change, flagged:** a database error during a lookup now answers
  500 instead of the route's 404/401 wording — that mislabelling was the defect.
  For every input the contract pins, the status and body are unchanged.
* **Pagination envelope.** `get-event-log-data` returns `{'data', 'num_pages'}`
  — the same shape `runsheets/views/headers.py` uses — and an out-of-range page
  still delivers the last page (both preserved; pinned).
* **`select_related`.** `get-schedule-data` now loads
  `step_id__header_id` (+ `object_id` for tool items) per queryset — the N+1
  prompt 15 quantified (C4) is gone; response shape unchanged.
* **Event-log races.** `clear-event-log-data` is a single DELETE (atomic by
  itself): a failing run's error row is either before the clear (gone) or after
  it (kept) — there is no interleaving window, so no transaction was added.
  The serializer's trim-to-41-rows insert is inside `transaction.atomic()`
  (`serializers.py`), so a concurrent clear can never observe a half-trimmed log.

---

## 8. Deferred to the owner

* **Run-in-progress flag on `get-schedule-data`** — would change the response
  shape; the UI currently has no way to know a run is underway (§1.2 Q3).
* **Category-level restriction in scheduling views** — needs the prompt 09
  mixin; prefix restriction is what this app can enforce claim-wise (§4.3).
* **Cross-process stop signal** — stopping a run started in another uwsgi worker
  would need a shared signal (the lock table or a DB flag); today's `mp.Event`
  is per-process by design (§3).
