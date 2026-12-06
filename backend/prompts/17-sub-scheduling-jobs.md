# 17 — Phase 6c: Schedule jobs — create, update, clear, recurring, priority

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Prompts 15-16 must be complete first: one scheduler process, cross-process lock, deterministic
algorithm. **On the current Linux checkout none of that exists yet** (fresh clone of v1.34,
2026-12-06 — `00-CONTEXT.md` §9): verify before starting; if prompts 01-16 have not been run
here, run them first. Scope: `scheduling/views.py` job endpoints, `scheduling/services.py`
(`UpdateProcess`), `scheduling/mule.py`.

## 0. Ground rules

- Shell is **bash** on Linux (POSIX conventions; no PowerShell). Where an exit code matters,
  append `; echo "exit=$?"` to the command and read it back. Non-zero means it failed, however
  tidy the output looks.
- The repo path is `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`). No spaces —
  paths do not need quoting. Activate the venv with `source .venv/bin/activate` if you prefer,
  but calling `.venv/bin/python` directly is equally fine.
- Output over ~40 lines: `> .tmp/X.log 2>&1` then read the file. `mkdir -p .tmp` first;
  `rm -rf .tmp` last.
- **Ask me before:** `git push`/`reset`/`clean`; non-scratch DB; any `rm -rf` outside `.tmp`;
  new runtime dependency; changing any URL path, verb, or response field.
- **The HTTP API contract is frozen.**
- Read before you write. Plan, implement, verify with real output.

## 1. Task 1 — Map the job lifecycle before changing anything

Write `docs/schedule-jobs.md`. For each endpoint — `get-schedule-creation-settings`,
`edit-priority-list`, `create-schedule`, `stop-signal-scheduling`, `clear-schedule`,
`get-recurring-update`, `edit-recurring-update`, `update-schedule`, `get-schedule-data`,
`get-event-log-data`, `clear-event-log-data` — record: verb, guard, what it writes, whether it starts or
signals a process, what it returns, and **what it does if called twice concurrently**.

Then answer these, with evidence:
1. What distinguishes `create-schedule` from `update-schedule`? `services.py::UpdateProcess` versus
   `utils.py::WorkerProcess` — do they duplicate the algorithm, or does one call the other?
2. Who triggers `RecurringAutomaticUpdate`? Find the caller. If nothing in this repo triggers it, the
   feature depends on an external cron or on `mule.py` — determine which, and say how a misconfigured host
   fails silently.
3. Is there a state machine for "a schedule run is in progress"? What does `get-schedule-data` show during
   a run, and can the UI tell that a run is underway?
4. `SchedulingEventLog` — written by whom, when, and is it written on **failure** as well as success?
   If a run dies and nothing is logged, operators have nothing to look at.

## 2. Task 2 — Atomicity: a failed run must not leave a half schedule

`replace_existing = True` means "replace any existing schedule item; disable to add only new ones".

Determine and fix:
1. When `replace_existing` is true, are the old items **deleted before** the new ones are computed or
   written? If deletion happens first and the run then fails, the user has lost the previous schedule and
   gained nothing. Restructure so the swap is atomic: compute, then in one `transaction.atomic()` delete the
   replaced set and insert the new set.
2. Which items are eligible for replacement? `scheduling/utils.py:615-618` loads existing items excluding
   `step_id__header_id__id__in=self.selected_ids, user_booking=False` — check that filter carefully.
   `exclude(A, B)` is **`NOT (A AND B)`**, not `NOT A AND NOT B`. Verify that `user_booking=True` items are
   protected exactly as intended and that no user's manual booking is ever silently deleted. Write the test
   that proves it: a `user_booking=True` item inside a re-scheduled runsheet must survive.
3. `clear-schedule` — what exactly does it delete, does it respect `user_booking`, and is it atomic?
4. `clear_old` on `RecurringAutomaticUpdate` — what is "old", and can a misconfigured value delete the
   whole schedule?

Report every multi-write path you wrapped in `transaction.atomic()`, and every one you could not wrap
without changing behaviour.

## 3. Task 3 — Job mutual exclusion and signalling

Using the lock from prompt 15, make the following correct, each with a test:
- two `create-schedule` calls: the second is refused (or queued) with today's response shape, never both;
- `create-schedule` while `update-schedule` is running: they must not interleave;
- `clear-schedule` while a run is in progress — currently likely to delete rows the run is about to write;
- `stop-signal-scheduling` during a run: sets the exit flag, and the run must terminate and **roll back or
  complete consistently**, not leave partial items. State which, and make `get-event-log-data` record it;
- `stop-signal-scheduling` when nothing is running: today's behaviour must be preserved;
- a scheduler process that **dies** (exception, OOM, `--harakiri`): the lock must not stay held forever.
  Use a TTL or a heartbeat so a crashed run cannot block all future runs.

## 4. Task 4 — `edit-priority-list` and `SchedulingPriorityItem`

`SchedulingPriorityItem` is FK `header_id` + `order` (0 = highest), with **no uniqueness constraint on
`order`**. `scheduling/utils.py` reads priority from `self.selected_ids` order.

Report and fix:
1. Can two headers share the same `order`? If so, which wins in the scheduler, and is that deterministic?
   Add `UniqueConstraint(fields=['order'], name=...)` or `['header_id']` — determine which is correct from
   how the list is consumed, and deduplicate before the migration.
2. `header_id` FK is `on_delete=CASCADE`, so deleting a runsheet silently removes it from the priority
   list. Confirm that is intended and that gaps in `order` are handled.
3. Can a user prioritise a runsheet they cannot see? Cross-check against prompt 09's category restriction
   and prompt 12's prefix restriction. **If a restricted user can place a restricted runsheet in the
   priority list and thereby learn its title or code via `get-schedule-creation-settings`, that is an
   information disclosure — report it prominently.**
4. `strict_prioritization` + priority list: verify the ordering the scheduler applies is the order the
   endpoint stores.
## 5. Task 5 — Settings validation

`ScheduleCreationSettings` is read by the worker and trusted completely. Add validation on write and
report what the worker does today with each bad value:

- **`start_time` / `end_time`** both default `'00:00'`, and `business_block=True` "locks all resources
  outside business hours". What happens when `business_block=True` and both are `00:00`?
  `process_resources:679` does `intervals_df.between_time(start, end, inclusive="left")` — with equal
  bounds this can disable **every** interval, so the scheduler produces an empty schedule with no error.
  Reject that combination, or document the convention that means "no restriction".
- **`schedule_duration`** default 1, PositiveSmallInt. What is an unreasonable value? A large duration
  multiplies `create_intervals` and every load array is `intervals × resources`. Find the memory blow-up
  point empirically and set a documented maximum with a clear error.
- **`week_days`** default 31 = all five weekdays; **0** means no days. Reject 0, or explain it.
- **`schedule_start_now` vs `schedule_start`** — `schedule_start` is `auto_now_add=True` (prompt 15), so a
  user who unchecks "start now" cannot actually choose a start. Determine what the worker uses when
  `schedule_start_now=False` and report whether the feature works at all.
- `strict_prioritization` and `replace_existing` are plain bools — fine, but confirm the worker reads both
  from the same settings row it validated, and not from a cached copy.

## 6. Task 6 — `RecurringAutomaticUpdate`

- `week_days` defaults to **0** (`ScheduleCreationSettings` defaults to 31). So the default is "no days" —
  with `enable=False` that is harmless, but confirm an admin enabling it without setting days gets a no-op
  and not an unexpected full clear.
- `clear_all` combined with `clear_old`: what happens if both are set? Report the precedence, and guard the
  destructive combination.
- `include_ongoing` — what counts as ongoing, and can a recurring update **cancel a step a technician has
  already started**? That is the most damaging failure mode in this file. If it can, block it.
- `last_update` is `auto_now`, but the comment says it tracks the last recurring automatic update — a
  manual save of the row also bumps it, so it cannot distinguish "ran" from "edited". Add a separate field
  or make the semantics honest; report which.
- Prove the trigger works: a test that fires the recurring update and asserts the schedule changed as
  configured.

## 7. Task 7 — Hygiene

- Remove every `print()`; narrow every `except:` in `views.py` and `services.py`. Several of these turn a
  database error into "authentication failed" — separate the two and flag any status-code change.
- `get-schedule-data` uses `Paginator` with `PageNotAnInteger` / `EmptyPage` — verify the envelope shape is
  identical to the pagination used by other apps, and that an out-of-range page returns today's shape.
- Add `select_related('step_id__header_id', 'object_id')` wherever the `AbstractItem` properties are
  serialised — this is the N+1 prompt 15 quantified.
- Wrap `get-event-log-data` reads in nothing (they are read-only), but do wrap `clear-event-log-data` and
  confirm clearing the event log cannot race a failing run that is trying to write its error.

## 8. Tests

`tests/test_scheduling_jobs.py`: concurrent `create-schedule`; `create` + `update` interleaving;
`clear-schedule` during a run; `stop-signal` mid-run leaves a consistent schedule and logs; `stop-signal`
with nothing running; crashed-run lock expiry lets a new run start; `user_booking=True` items survive a
re-schedule; priority uniqueness; restricted user cannot prioritise or read a hidden runsheet; every
§5 validation accept/reject; the recurring-update trigger.

## 9. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest tests/test_scheduling_contract.py tests/test_scheduling_jobs.py -q > .tmp/pytest-jobs.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -rnE '^\s*print\(' --include='*.py' --exclude-dir=.venv .; echo "exit=$?"

`print()` must now be **zero across the whole repo** if this is the last app prompt.

## 10. Report format

1. `docs/schedule-jobs.md` condensed — especially "what happens on concurrent invocation" per endpoint.
2. **Whether a failed run can destroy the previous schedule**, and what you changed.
3. Whether `user_booking=True` items are safe, with the test output.
4. Who triggers the recurring update, and how a misconfigured host fails.
5. **Whether a recurring update can cancel an already-started step.**
6. The priority-list disclosure verdict.
7. Each §5 validation and what the worker did with the bad value before.
8. Lock behaviour on a crashed run.
9. Query improvements on `get-schedule-data`.
10. Contract decisions deferred to me, and full pytest output.
