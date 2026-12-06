# 15 — Phase 6a: Scheduling architecture, worker lifecycle, contract harness

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Phases 0-5 must be complete first. This prompt maps the subsystem, fixes the process-lifecycle problem, and builds the
harness. **On the current Linux checkout none of that exists yet** (fresh clone of v1.34, 2026-12-06 —
`00-CONTEXT.md` §9): verify before starting; if prompts 01-14 have not been run here, run them
first. Algorithm fixes are 16; job/transaction fixes are 17; items and the feed are 18.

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
- **Plain Python is the supported path.** Keep `ct.*` annotations valid as uncompiled Python.
- Read before you write. Plan, implement, verify with real output.

## 1. The app

`utils.py` 1640 (largest file in the repo) · `views.py` 687 · `utils_mixin.py` 655 · `data.py` 462
(static `globe_areas` + `timezones`) · `services.py` 245 · `mule.py` 153 · `serializers.py` 85 ·
`urls.py` 24 (**14 routes + `ical-feed`**).

Routes: `get-schedule-creation-settings`, `edit-priority-list`, `create-schedule`,
`stop-signal-scheduling`, `clear-schedule`, `edit-schedule-item`, `delete-schedule-item`,
`add-schedule-item`, `get-recurring-update`, `edit-recurring-update`, `update-schedule`,
`get-schedule-data`, `get-event-log-data`, `clear-event-log-data`, `ical-feed`.

### Models (`scheduling/models.py`)

- **`ScheduleCreationSettings`** (id=1): `start_time`/`end_time` TimeField default `'00:00'`, `week_days`
  default 31, `schedule_duration` default 1, `last_update` auto_now, `schedule_start_now` default True,
  **`schedule_start` DateTimeField(auto_now_add=True)**, `strict_prioritization`, `business_block` default
  True, `replace_existing` default True.
- **`RecurringAutomaticUpdate`**: `update_time`, `week_days`, `include_ongoing`, `clear_all`, `clear_old`
  default 1, `enable`, `last_update`.
- **`SchedulingEventLog`**: a settings snapshot + `runsheets` JSONField + `message`.
- **`SchedulingPriorityItem`**: FK `header_id`, `order` (0 = highest).
- **`AbstractItem`** → **`ToolItem`** (FK `step_id`, FK `object_id`→`Tool`, `block`) and **`WaitItem`**
  (`object_type` default 2). Common: `user_id` UUID nullable, `start`, `stop`, `user_booking`. Five
  `@property` (`name`, `prefix`, `code`, `header_id`, `previous_id`) traverse `step_id.header_id`.

## 2. Task 1 — The module-level side effects (must fix)

`scheduling/views.py:28-35`, verbatim:

```python
try: # create cache of feed password
    globals_instance = Globals.objects.get(pk=1)
    cache.set('feed_password', globals_instance.ical_password)
except:
    pass

worker = WorkerProcess() # shared single worker for scheduling
updater = UpdateProcess() # shared single worker for updating the schedule
```

This runs **at import of `scheduling.views`**, which happens during URL loading in every process:
1. a DB query at import, before the DB is guaranteed reachable,
2. the feed password is cached **once at process start** — change `ical_password` in `Globals` and running
   processes keep accepting the old one until restart,
3. a `WorkerProcess` (`mp.Process` subclass) and an `UpdateProcess` are constructed per process.

Replace all three with lazy accessors: `cache.get('feed_password')` → on miss read `Globals` and cache
with an explicit short TTL. Report what the cache is actually protecting before changing it.

## 3. Task 2 — One scheduler, not two

Read `scheduling/mule.py` (153 lines) and `uwsgi/uwsgi.ini`, then answer definitively:

- Is the scheduler meant to run as a **uwsgi mule**, as an **in-process `multiprocessing.Process`**, or
  both?
- With N uwsgi workers, how many `WorkerProcess` objects exist, and how many can be `start()`ed?
- Can a mule **and** an in-process worker schedule the same runsheets twice?
- What happens to a running child when uwsgi recycles a worker, on `--harakiri`, and on graceful reload?
  Are children orphaned?
- Is there **any** cross-process mutual exclusion? Grep for `Lock`, `Semaphore`, `Manager`,
  `select_for_update`, `cache.add`, `pg_advisory_lock`.

Then design and implement a **single, defensible entry point**:
- exactly one scheduler process, elected or configured — never both;
- a **cross-process lock** (`pg_try_advisory_lock`, or `cache.add()` with TTL) held for the duration of a
  run, so a second invocation fails fast with the existing response shape;
- the in-process singleton replaced by an accessor that refuses to start a second instance;
- clean shutdown: the existing `shutdown()` / `self.exit` event must actually terminate the child, and
  `mule.py` must handle uwsgi shutdown signals.

If the right answer is "scheduling only runs in the mule", say so and show what you removed. If it needs
a dependency (Celery, `django-tasks`), **propose it, do not add it.**

## 4. Task 3 — Contract harness

`tests/test_scheduling_contract.py`: every route in `scheduling/urls.py`, unauthenticated / ordinary /
staff, asserting today's status codes and body keys. **`ical-feed` needs its own treatment** — it is
`EventFeed()`, not `.as_view()`; determine how it authenticates (prompt 18 fixes it) and capture today's
behaviour for a missing, wrong, and correct password.

Add a **deterministic scheduling fixture** in `conftest.py` that 16 and 17 both use: fixed tools and
operators with qualifications, three categories, two runsheets with known step graphs, a
`ScheduleCreationSettings` row, and a frozen `start_date`. Pin `random.seed` and `DELAY_SEED` so results
reproduce. Assert the resulting schedule **as data**, not as a snapshot of internals.
## 5. Task 4 — Map the dead code before deleting it

`scheduling/utils.py` is 1,640 lines of which roughly **497 (32%) are inside `"""..."""` string
literals** — commented-out pre-Cython duplicates of the methods that now live in `utils_mixin.py`. The
literal blocks are at lines **1048-1240, 1262-1305, 1307-1411, 1413-1502, 1504-1573**. There are also
commented-out `@profile` / `@typechecked` decorators and the `typeguard` block at 6-28 and 61-69.

Do not delete anything yet. Produce `docs/scheduling-map.md` containing:
1. which of `WorkerProcess`'s methods are **live** and which are shadowed by the `WorkerProcessMixIn`
   versions in `utils_mixin.py` — `WorkerProcess(mp.Process, WorkerProcessMixIn)` (`utils.py:58`), so
   MRO decides. **State the MRO and prove it with `WorkerProcess.process_step.__module__` and qualname.**
2. for each dead block, the mixin method that replaced it, and **any behavioural difference between the
   two** — a commented-out old implementation is a free record of an intended change, and if the two
   differ you have just found either a bug or an unfinished migration. Report each difference.
3. which `typeguard` / profiler references remain as imports, and whether `typeguard` is a required
   dependency or already dead.

Only then delete the dead blocks, in **one commit with no other change**, so the deletion is reviewable
and revertable in isolation. Confirm `utils.py` line count before and after.

## 6. Task 5 — Findings to report, not fix

One line each, with file:line. Prompt 16 and 17 will act on these.

- `scheduling/models.py:83-97` — `AbstractItem.save()` and `delete()` each do
  `ScheduleCreationSettings.objects.get(pk=1).save(update_fields=['last_update'])` inside
  `try/except: pass`. So **every single item row written or deleted issues an extra SELECT and an UPDATE**.
  A scheduling run writes thousands of rows. Quantify it: report the extra query count for the fixture.
- The five `@property` on `AbstractItem` plus `object_type`, `tool_name`, `area` on `ToolItem` each
  traverse `step_id.header_id` or `object_id` — N+1 in every item serialisation. Report the query count
  for `get-schedule-data` on the fixture.
- `ScheduleCreationSettings.schedule_start` is `auto_now_add=True` — **it can never be set from the API.**
  If `schedule_start_now=False`, what start date does the worker actually use, and can a user choose one?
- `SchedulingPriorityItem.order` is not unique — can two headers share an order value, and what then?
- `WaitItem.object_type` is a stored field defaulting to 2 while `ToolItem.object_type` is a property —
  confirm nothing compares them naively.
- `week_days` default **31** in `ScheduleCreationSettings` but **0** in `RecurringAutomaticUpdate`.
  31 = all five weekdays, 0 = **no days**. Is `RecurringAutomaticUpdate` therefore disabled by default in
  a way that looks enabled?
- every `except:` in `views.py`, `utils.py`, `services.py`, `mule.py`,
- every `print()`,
- every non-atomic multi-write view.

## 7. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -c "import scheduling.views, scheduling.utils, scheduling.services, scheduling.mule; print('SCHED IMPORTS OK')"; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest tests/test_scheduling_contract.py -q > .tmp/pytest-sch.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && wc -l scheduling/*.py; echo "exit=$?"

Importing `scheduling.views` must perform **no DB queries** — prove it with
`django.test.utils.CaptureQueriesContext` around a fresh `importlib.reload`.

## 8. Report format

1. **The scheduler entry-point verdict**: mule or in-process, how many instances today, and what you
   changed so only one can run.
2. Proof that importing `scheduling.views` issues zero queries.
3. `docs/scheduling-map.md`: the MRO, the live/dead table, and **every behavioural difference between each
   dead block and its mixin replacement** — this is the most valuable part of the prompt.
4. Query counts: `AbstractItem.save()` overhead, and `get-schedule-data` N+1.
5. The `schedule_start` / `week_days` default verdicts.
6. Whether `typeguard` is still a real dependency.
7. The §6 findings list with file:line.
8. pytest output and the file line counts before/after.
