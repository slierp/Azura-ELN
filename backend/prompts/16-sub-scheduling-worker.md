# 16 — Phase 6b: Scheduler algorithm — crashes, off-by-ones, determinism, speed

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Prompts 15 must be complete first: dead code deleted, single scheduler entry point, deterministic
fixture in place. **On the current Linux checkout none of that exists yet** (fresh clone of
v1.34, 2026-12-06 — `00-CONTEXT.md` §9): verify before starting; if prompts 01-15 have not been
run here, run them first. Scope: `scheduling/utils.py` and `scheduling/utils_mixin.py`.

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
- **Plain Python is the supported path.** `ct.*` annotations must stay valid as uncompiled Python and must
  not change behaviour when uncompiled. Never "improve" an annotation at the cost of plain execution.
- Every algorithm change needs a test showing the schedule before and after. **A changed schedule is a
  user-visible change** — flag each one.
- Read before you write. Plan, implement, verify with real output.

## 1. Task 1 — `step_columns.index(...)` in the inner loop

`utils_mixin.py` calls `self.step_columns.index('block')`, `.index('time_remaining')`,
`.index('earliest_date')`, `.index('tool_needed')`, … **repeatedly inside the per-step, per-interval
loop** — `_process_step` alone does it ~15 times per step, and it is called once per step per interval.
`list.index` is O(columns), so this is the dominant cost of the whole scheduler.

Fix: build a `column_index: dict[str, int]` **once** (e.g. `self.col = {name: i for i, name in enumerate(self.all_steps.columns)}`)
and use `self.col['block']`. Same for `check_chain_availability`, `check_dependencies`,
`schedule_interval_for_step`. Report wall-clock before and after on the fixture and on a 500-step scale-up.

## 2. Task 2 — Index crashes and off-by-ones in the mixin

### 2.1 Bare `[0]` on possibly-empty `np.where` results

`utils_mixin.py:302`:

```python
resource_lock_index = np.where(resource_lock[:,1] == first_index)[0][0]
```

If `first_index` is not present in `resource_lock[:,1]` this is an **`IndexError`** inside the hot loop,
which kills the whole scheduling run. The same pattern is at **:607, :611, :639, :643**
(`tool_lock` / `operator_lock` lookups in `_schedule_interval_for_step`).

For each: guard the empty case, and decide what it means. Note that `resource_lock` is built from
`tool_lock.to_numpy()` where column 1 is the resource UUID — so the lookup should always succeed unless a
resource disappeared between `process_resources` and the run. Log and fail **that specific step**, not the
run. Add a test that removes a resource mid-run.

### 2.2 The block/unblock off-by-one

`utils_mixin.py:227` and `:254`:

```python
self.all_steps_np[step_index + 1 : last_step_in_sheet, self.step_columns.index('block')] = True   # then False
```

where `last_step_in_sheet` is itself `np.where(...)[-1][-1]` — the **index of** the last step of the
sheet. A Python slice excludes the stop index, so **the last step of every sheet is never blocked and
never unblocked.** Determine the intent and fix the slice to `step_index + 1 : last_step_in_sheet + 1` if
inclusive was meant — but verify with a test first, because "it has always worked" may mean the intent was
exclusive. Show the schedule difference for a 4-step sheet where the first step cannot be scheduled until
late.

Also note `:219-220` computes `last_step_in_sheet` as `all_steps_np.shape[0] - 1` under
`strict_prioritization` and as a `np.where` otherwise — **two different semantics for the same variable**.
Explain why, and whether `shape[0] - 1` is correct when multiple runsheets are present.

### 2.3 Exact timedelta equality for completion

`:629`: `if step['time_remaining'] == timedelta(minutes=0):` — completion detection by exact equality.
Combined with `:127`'s float `np.ceil`, a step can end with `time_remaining` slightly above zero and never
be marked complete, or overshoot below zero and never equal zero. Change to `<= timedelta(0)`, and clamp.
Test with a duration that is not an exact multiple of the interval.

### 2.4 Interval count from float division

`:127`:

```python
_no_intervals_step = np.ceil(step_values[... 'time_remaining'] / self.time_interval).item()
no_intervals_step = int(_no_intervals_step)
```

Dividing timedeltas yields a float; `np.ceil` on a value that should be exactly `4.0` but computes as
`4.0000000001` yields `5`. **Convert the whole pipeline to integer minutes.** That is the durable fix:
convert `duration`, `time_interval` and `time_remaining` to int minutes once at load, do arithmetic in
ints, and convert back only when writing timestamps. Report how many fixture steps change count.

## 3. Task 3 — Hard-coded 15-minute rounding

`scheduling/utils.py:1007`: `all_steps['duration'] = all_steps['duration'].dt.ceil('15 min')`.

Find where `self.time_interval` / `self.time_interval_int` comes from (`create_intervals`, `utils.py:548`)
and whether the interval is user-configurable. If it is, **the rounding is hard-coded to a value that may
not match the interval** — a 10-minute interval would still round durations to 15 minutes, silently
producing schedules that do not tile the interval grid. Fix the rounding to use the configured interval,
and report every case where the schedule changes.
## 4. Task 4 — `get_category_tree` and `get_qualified_resources` (`utils.py:1577-1634`)

```python
def get_category_tree(self,category_name: str) -> list[uuid.UUID]:
    tree = []
    df = self.categories.copy()
    category_search_result = df.loc[df['name'] == category_name,'id']
    if not len(category_search_result):
        return tree
    category_id = category_search_result.item()
    tree.append(category_id)
    index = 0
    while not self.exit.is_set():
        parent_id = df.loc[df['id'] == category_id,'parent_id'].item()
        index += 1
        if index >= 100: break
        if parent_id:
            tree.append(parent_id); category_id = parent_id; continue
        else: break
    return tree
```

Fix each, with a test:

1. **`self.categories.copy()` per step** — `process_runsheets:1016` maps this over every step, so the whole
   category frame is copied once per step. The function only reads; drop the copy.
2. **`.item()` raises `ValueError` when more than one row matches.** Possible if a rename races a write or
   the unique constraint is relaxed. Resolve by id where possible, else fail **that step** with a clear log.
3. **Silently returns `[]` when the category name is unknown.** A step whose `process_category` names a
   missing or renamed category gets **no qualified tools and no qualified operators** and is silently never
   scheduled — the user sees "the scheduler ignores this step" with no diagnostic. Log a warning naming the
   step and bad category, and record it in `SchedulingEventLog.message`.
4. **`index >= 100` is a cycle detector disguised as a sanity check.** Replace with an explicit `seen` set
   and log the cycle.
5. `parent_id` truthiness: if the column ever holds `NaN` instead of `None`, `if parent_id:` is **`True` for
   `NaN`** and the walk misbehaves. `parent_id` was renamed from `parent_id_id` at `:608` — verify the dtype
   and normalise nulls explicitly.
6. `get_qualified_resources` filters `self.qualifications` on every call and appends **without dedup** — a
   resource qualified on both a category and its parent appears twice. Deduplicate preserving order, and
   report whether duplicates currently affect resource choice.

## 5. Task 5 — Resource selection is effectively arbitrary

`utils_mixin.py:296-300`:

```python
available = resources_ids_np[comparison_all]
available_and_qualified = np.intersect1d(available, qualified_resources_np)
if len(available_and_qualified):
    first_index = available_and_qualified[0]
```

`np.intersect1d` **returns sorted values**, so the chosen resource is the **lexicographically smallest
UUID** — not the first qualified, and not any operator-facing ordering. UUID4 order is arbitrary, so which
tool a lab gets depends on random bytes.

Report this plainly, then:
1. Determine the intended ordering. `Tool.previous_id` exists and is the obvious candidate. If
   `previous_id` then `name` is intended, order the qualified list deterministically and select the first
   **available** one, instead of intersecting into a sorted set.
2. Make the choice **stable and documented** either way. A scheduler that moves work between identical tools
   for no reason is indistinguishable from a bug to a user.
3. Show a before/after assignment table for a fixture with three interchangeable qualified tools.
4. This **will change production schedules.** Flag it prominently and gate it behind a setting defaulting to
   today's behaviour until I approve the switch.
## 6. Task 6 — Duration and amount arithmetic (`process_runsheets`, `utils.py:802-1046`)

Fix each, with a test and a before/after schedule:

1. `:957-959` `no_batches = amount / batch_size` → `fillna(0)` → `np.ceil`. `batch_size == 0` gives
   **`inf`, not `NaN`**, so `fillna` never catches it and duration becomes `inf`. `batch_size` is nullable
   on `Step`. Guard explicitly and log the step. (Prompt 10 adds the write-side validator.)
2. `:996, :1003` `all_steps['operator_stop'].str.len()` — the `.str` accessor on a column whose dtype
   depends on whether the DB returned only empty strings. On numeric inference it raises or yields `NaN`,
   and then `stopped_steps_selector` is wrong, so **stopped steps get scheduled or running steps get
   zeroed**. Replace with a null-safe comparison; prove it with an all-empty and a mixed fixture.
3. `:994-1000` masks derived from one subset applied to another
   (`zero_duration_steps[incomplete_steps_selector]`) — works only while the indices happen to align and
   raises `IndexingError` otherwise. Rewrite as one combined mask.
4. `:862-866` `steps['tool'] & steps['tool_needed']` on nullable booleans yields `None`; the mixin treats
   `None` as false in some places and raises in others. Normalise all four pairs to concrete bools, and
   report how many fixture rows needed it.
5. `:962-963` `.replace({False: -1, True: 1})` and `.replace({False: 0, True: 1})` on bool columns depend
   on dtype inference. Verify the result is int and correct on a mixed frame.
6. `:870-876` `steps.join(header)` then `steps['prefix'].values[:] = steps.at[0,'prefix']` — the join
   already broadcasts, so the writes are redundant and fragile if `header` ever has >1 row. Verify it is
   exactly one row and simplify.
7. `:883` `pd.concat([groups]*len(steps))` allocates the whole group block per step — 500 steps × 64 groups
   is the largest allocation in the run. Use repeat/tile; report memory.
8. `:903-948` the `flags_list` nested Python loop plus `pd.DataFrame(flags_list)` and `groups[~flags_df] = 0`
   is O(steps × groups) in Python. Vectorise using the `selected_groups` bitmask; report timing.
9. **`:926-945` `selection_method == 4` sets `range(first, last)`** — same off-by-one as `GroupsWorker`
   (prompt 14). Fix both or neither and tell me; a half-fixed pair is worse than a consistently wrong one.
## 7. Task 7 — `process_resource_availability` (`utils.py:738-799`)

1. `availability_set` is bound at `:743` inside `if len(resources):` but referenced at `:777`. Today the
   control flow makes that safe; it is one edit away from `UnboundLocalError`. Restructure.
2. `relevant_resources` is reused across the weekday pass and the business-hours pass without reset — same
   class of latent bug.
3. Both loops are `while (not self.exit.is_set())` with manual `index += 1` / `continue` / `break`
   (`:753-770`, `:783-797`) instead of `for` loops with a periodic cancellation check. Rewrite as `for`
   loops that still honour the flag; the current form is easy to get wrong.
4. `resource_load_max.loc[~selected_days, resource_id] = 0` and
   `resource_load_max.loc[~resource_load_max.index.isin(time_selection.index), resource_id] = 0` — the
   `isin` form is O(n·m). Use a boolean array on the index; report timing.
5. `intervals_df` (`:672-686`) computes `isoweekday` by mapping a Python function over the index; use
   `index.dayofweek`. **Verify the weekday bit order matches `convert_weekdays` and `self.week_day_flags`
   exactly** — an off-by-one here silently shifts every schedule by a day. Write a test asserting the
   mapping for all seven days.
6. `:704, :708` `object_id in list(tool_load_max.keys())` builds a list per item row. Hoist into a set.
7. `:629-634` `items['start'].fillna(pd.Timestamp("19900101")).map(pd.to_datetime)` then a per-row
   `datetime.fromtimestamp(x.timestamp(), ZoneInfo(self.timezone_frontend))` lambda. Constructing a
   `ZoneInfo` per row is wasteful, and naive-vs-aware handling here is fragile. Use
   `pd.DatetimeIndex.tz_convert` once. Verify DST-boundary behaviour with a test.

## 8. Task 8 — Determinism and cancellation

- Find the `DELAY_SEED` random delay. Confirm a run with the same inputs and seed produces
  **byte-identical** item rows; add that test. If it does not, find the nondeterminism — most likely `set`
  iteration over UUIDs, or the `np.intersect1d` behaviour from Task 5.
- Every loop checking `self.exit.is_set()` must check often enough that `stop-signal-scheduling` returns
  within a bounded time. Report worst-case stop latency per phase: `create_intervals`, `process_resources`,
  `process_runsheets`, the interval loop.
- `raise Exception("No time intervals available…")` and `raise Exception('No steps available for
  scheduling!')` are bare `Exception`s the caller must translate. Introduce specific exception types so
  views report the right thing to the user instead of a generic failure.

## 9. Task 9 — Write-back

Read `run_scheduling` (`utils.py:298-548`) and report:
- how computed results reach the database — per-row `.save()`, or `bulk_create`? Given
  `AbstractItem.save()`'s extra query (prompt 15 §6), per-row writes are the single biggest cost after the
  algorithm itself. Convert to `bulk_create` / `bulk_update`, then move the `last_update` bump out of the
  model into a single statement after the batch.
- whether the whole write is inside one transaction, and how long that transaction is held — a long
  transaction here blocks the UI endpoints that write the same tables (prompt 13 §4).
- whether a partially-written schedule can be observed by `get-schedule-data` while a run is in progress.
  If yes, that is a user-visible inconsistency; propose the fix (write to a staging set then swap, or
  version the schedule) without implementing it.

## 10. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest tests/test_scheduling_worker.py -q > .tmp/pytest-w.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && wc -l scheduling/utils*.py; echo "exit=$?"

The deterministic fixture must produce a schedule asserted step-by-step, and two consecutive runs must be
identical.

## 11. Report format

1. **Every change that alters a produced schedule**, with the schedule diff. I need this to brief users —
   do not bury it.
2. Wall-clock and memory before/after for the `step_columns` dict, the `flags_list` vectorisation, and the
   `isin` replacements.
3. The block/unblock off-by-one verdict, with evidence.
4. The `operator_stop.str.len()` dtype verdict.
5. The resource-selection change and its setting gate.
6. The weekday bit-order proof.
7. Worst-case stop latency per phase.
8. The write-back verdict: row count, query count, transaction duration.
9. Changes deferred as contract-affecting.
10. pytest output and final line counts.


