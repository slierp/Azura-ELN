# 14 — Phase 5d: Utilization report, pandas misuse, `GroupsWorker`

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Prompts 11-13 must be complete first. **On the current Linux checkout their output does not
exist yet** (fresh clone of v1.34, 2026-12-06 — `00-CONTEXT.md` §9): verify before starting; if
prompts 01-13 have not been run here, run them first. Scope: `runsheets/utils.py` (200 lines),
`GetUtilizationData`, and `GroupsWorker` — then `views/utilization.py`.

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
- **The HTTP API contract is frozen.** Here that includes the **exact CSV bytes** — column order, headers,
  separators, line endings, and how durations render.
- Read before you write. Plan, implement, verify with real output.

## 1. Task 0 — Snapshot the CSV before touching anything

`process_utilization_data` ends with `return all_steps.to_csv(index=False)`, so the endpoint returns CSV
text. **Generate a golden file now**: a fixture covering a normal step, a step with empty `budget_code`, a
step with empty and non-empty `stop_groups`, a multi-day duration, a step whose owner code is numeric
(e.g. `1234`), and a category name containing a comma and a quote. Save the exact bytes to
`tests/golden/utilization.csv` and assert byte equality thereafter.

Watch for:
- **Line endings.** `to_csv` with no path uses `os.linesep`. The old Windows host produced `\r\n`
  bytes; **this host is Linux, so `os.linesep` is `\n`** (00-CONTEXT §6.3 C27) and a golden file
  generated here will differ byte-wise from any produced on Windows. Pin `lineterminator`
  explicitly so output is OS-independent. Confirm the byte sequence with a hex dump before and
  after.
- **Duration rendering** — `stop - start` is a pandas `Timedelta`; pin its exact text form.
- **Numeric-looking owner codes.** `:61` says *"without to_dict 'name' is converted to int for some
  godawful reason"* — that is pandas dtype inference mangling `Header.name`. Prove it with the
  numeric-owner fixture and pin the fixed behaviour.

## 2. Task 1 — Silent data loss in the sample-amount calculation

`utils.py:72-82`:

```python
try:
    for index in range(len(steps)):
        stop_groups = steps['stop_groups'].iat[index]
        if stop_groups:
            groups = pd.read_json(stop_groups)
            if len(groups):
                steps['amount'].iat[index] = groups['size'].sum()
except:
    pass
```

One bare `except: pass` wrapping the **whole loop**. If row 3 raises, rows 3..N silently keep
`amount = 0`. The report understates sample volume with no error and no log — and it feeds utilisation
and cost reporting.

Fix: per-row `try`, an explicit exception type, a `logger.warning` naming the step, and a count of failed
rows in your report. Never silently zero a number in a report.

Also:
- **`pd.read_json(stop_groups)`** — `stop_groups` is a `JSONField`. `GroupsWorker.process_groups_data`
  (`:200`) returns `json.dumps(...)`, so the column most likely holds a JSON **string inside a JSON
  column**. Determine ground truth and coordinate with prompt 13's `notes` verdict — same bug class, must
  resolve the same way. Do not paper over it with `dtype=object`.
- `steps['amount'].iat[index] = ...` — assignment into a possibly-int column from a float sum. Run the
  suite with `SettingWithCopyWarning` escalated to an error and report what surfaces.

## 3. Task 2 — Timezone resolution crashes and corrupts zones

`obtain_timezone` (`:129-149`):

```python
globe_area = globe_areas[global_settings.globe_area]
for timezone in timezones:
    split = timezone.split('/')
    if split[0] == globe_area:
        area_timezones.append(split[1])
zone = area_timezones[global_settings.timezone];
self.timezone_frontend = globe_area + '/' + zone
```

1. **Zones with two slashes break it.** Any entry like `America/Argentina/Buenos_Aires` gives
   `split[1] == 'Argentina'`, and the reconstruction becomes `America/Argentina` — **not a valid zone**,
   so `ZoneInfo(...)` raises and the endpoint 500s. Check `scheduling/data.py` for such entries and fix by
   matching the area prefix while keeping the **whole remainder**, not just `split[1]`.
2. `globe_area` and `.timezone` are unvalidated `PositiveSmallIntegerField`s. Out of range →
   **`IndexError`**, and the surrounding `try/except` covers only `Globals.objects.get`, so the
   `IndexError` is uncaught → 500. Add bounds checking with a clear fallback and a log line.
3. The `except:` fallback silently uses `'Europe/Amsterdam'`. Make it an explicit setting and log it —
   silently shifting a report's timezone is how you get a report nobody trusts.
4. `timezones` / `globe_areas` are **imported from `scheduling/data.py` into `runsheets`** — a
   cross-app dependency in the wrong direction. Move them to a neutral location (`shared/data.py`) and
   re-export. Deriving them from `zoneinfo.available_timezones()` instead of a hand-maintained list is
   worth considering, but **the frontend sends these values as indices**, so it would change the contract.
   Proposal only.
## 4. Task 3 — Request validation and date range

- Every key is read directly: `form_data['year']`, `['month']`, `['include_all']`, `['category']`,
  `['recipe']`, `['code']`, `['author']`, `['title']`, `['amount']`, `['duration']`, `['tool']`,
  `['operator']`. A missing key is a **`KeyError` → 500**; `month=13` is a `ValueError` → 500. Add a
  serializer validating all of it and returning the existing error envelope shape.
- `stop` is the last day at `23:59:59` with **microseconds 0**, filtered `stop__lte=stop`. A step ending
  `23:59:59.500000` is **excluded**. Prefer a half-open range `< next_month_start` and verify the boundary
  against the golden file for a step at exactly `23:59:59`.
- Steps **spanning** the month boundary are excluded entirely rather than apportioned. State whether that
  is intended; do not change it without my approval.
- `exclude(operator_start__exact='').exclude(operator_stop__exact='')` — verify both columns are
  `NOT NULL`, because `__exact=''` does not match NULL and NULL rows would be silently dropped.
- **Access control:** the report returns `Owner`, `Budget code`, `Title` for every matching step. Does
  `GetUtilizationData` apply the caller's prefix restriction? If not, a restricted user can read budget
  codes and owners for runsheets they cannot see — a disclosure through the reporting side door. If the
  fix changes the CSV for restricted users, flag it as a contract decision rather than shipping it.

## 5. Task 4 — `GroupsWorker` disagrees with the scheduler

`GroupsWorker.process_groups_data` (`:151-200`) is the app's second implementation of group selection,
and it must agree with `scheduling/utils.py::process_runsheets`. Check these specifically:

1. `if method <= 3:` then `if method == 1 or (method == 2 and i%2 == 0) or (method == 3 and i%2 == 1)`.
   For `method == 0`, **no flag is ever set**, so `process_groups_data` returns `[]`. But
   `process_runsheets` treats `selection_method == 0` as *"all groups"*. Determine the ground truth from
   the frontend's usage, and make the two agree. This is a real "the UI shows nothing but everything was
   scheduled" class of bug.
2. `flags_list[j] = True` where `j` comes from enumerating the bitmask — if `selected_groups` has a bit
   set at or beyond `len(groups)`, that is an **`IndexError`**. Guard it.
3. `method == 4` range logic mirrors `process_runsheets:926-945` and shares its off-by-one: the loop sets
   `range(first, last)`, so the **last selected group is excluded**. Verify both copies behave identically
   and report whether that is intended; a fix must be applied to both, and changes what gets scheduled.
4. `groups[i].label` inside a loop over a queryset is one query per row for `description`,
   `sample_type`, `size` — it is not, but confirm there is no lazy reload; then extract the shared
   selection logic into **one** function used by both `GroupsWorker` and the scheduler, so they can never
   drift again. That consolidation is the point of this task.

## 6. Task 5 — Performance and hygiene

- The per-header Python loop (`:51-84`) re-filters `steps_query` and `headers_query` N times in pandas.
  Replace with a single `merge` on `header_id`, and prove the golden file is byte-identical afterwards.
- Report wall-clock before and after for ~5,000 steps.
- Move `GetUtilizationData` and the worker into `views/utilization.py` / a `runsheets/utilization.py`,
  keeping `urls.py` resolution intact.
- Remove `print()`, narrow `except:`, and drop the no-op
  `headers_query = headers_query.rename(columns={'name': 'name'})` at `:46`.

## 7. Tests

`tests/test_runsheets_utilization.py`: golden-file byte equality; `month=0`/`month=13`/missing keys →
handled, not 500; out-of-range `globe_area` / `timezone` → handled; a two-slash timezone resolves to a
real zone; a step at exactly `23:59:59` and one at `23:59:59.5`; a failure in row 3 of the amount loop
leaves other rows correct and logs; `GroupsWorker` parity with the scheduler for every `method` 0-5;
`selected_groups` bits beyond the group count.

## 8. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest tests/test_runsheets_contract.py tests/test_runsheets_utilization.py -q > .tmp/pytest-util.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && hexdump -C tests/golden/utilization.csv | head -6; echo "exit=$?"

The golden CSV must be byte-identical before and after the pandas rewrite. If it cannot be, stop and
explain the difference rather than regenerating the golden file.

## 9. Report format

1. Golden-file byte comparison, including the line-ending verdict.
2. The `stop_groups` / `notes` double-decode verdict (coordinated with prompt 13).
3. The silent-zero fix and how many rows it was hiding.
4. The two-slash timezone verdict — which entries in `data.py` are affected.
5. **The `GroupsWorker` vs scheduler parity table** for `method` 0-5, and what you consolidated.
6. Whether utilization respects prefix restrictions.
7. Wall-clock and query improvements.
8. Contract decisions deferred to me.
9. pytest output.
