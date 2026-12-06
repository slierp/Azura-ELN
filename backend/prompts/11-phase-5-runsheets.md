# 11 — Phase 5a: `runsheets` survey, contract, and the 1,288-line `views.py`

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Phases 0-4 must be complete first. This prompt is survey + harness + a split plan. The real fixes
are 12, 13, 14. **On the current Linux checkout none of that exists yet** (fresh clone of v1.34,
2026-12-06 — `00-CONTEXT.md` §9): verify before starting; if prompts 01-10 have not been run
here, run them first.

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

## 1. The app

`views.py` 1288 · `services.py` 312 (backup, prompt 06) · `assistant.py` 214 · `utils.py` 200 ·
`serializers.py` 123 · `models.py` 103 · `urls.py` 38 (**20 API routes + 8 backup routes**).

Routes: `create-header`, `create-random-headers`, `get-headers`, `update-header`, `edit-header`,
`delete-header`, `add-group`, `edit-groups`, `delete-group`, `add-step`, `edit-step`,
`startstop-step`, `cancelstart-step`, `add-note`, `delete-note`, `delete-step`, `move-step`,
`get-runsheet-data`, `reassign-header`, `get-utilization-data`.

### Models (`runsheets/models.py`)

`AbstractHeader` → `Header`; `AbstractGroup` → `Group`; `AbstractStep` → `Step`. All three abstract,
each with a concrete subclass that adds nothing.

**`Header`**: UUID pk; `code` PositiveIntegerField **unique**; `prefix` CharField(1) default `'A'`;
`title`(32), `budget_code`(32, blank), `description` Text(1024, blank), `involved`(32, blank);
`created`, `last_update`, `earliest_date`, `completion_date`, `activation_date` — all
`DateTimeField(blank=True)` with the `auto_now*` variants **commented out**; `priority`
PositiveSmallInt default 1; `state` PositiveSmallInt default 0; `name` CharField(4) default `'None'`
(the owning user code); `filenames` **JSONField**.

**`Group`**: FK `header_id`; `label`(3); `description`(16, blank); `sample_type`(8, blank); `size`
PositiveSmallInt default 1; `prefix` CharField(1) — comment says *"for access restriction"*. Model
comment: *"order in database is order in groups"*.

**`Step`**: FK `header_id`; `previous_id` PositiveSmallInt null; **`process_category = name =
models.CharField(blank=True, max_length=16)`** (see §3); `process_recipe`(16); `tool`, `tool_needed`,
`operator`, `operator_needed`, `groups` bools; `selection_method` PositiveSmallInt; `selected_groups`
**PositiveBigIntegerField** (64-bit group bitmask); `start`, `stop` DateTimeField(blank=True);
`operator_start`, `operator_stop` CharField(4, blank); `notes` **JSONField**; `time_fixed`,
`time_per_batch` DurationField; `time` bool + `time_delta` DurationField + `time_delta_sign` bool;
`batch_size` PositiveSmallInt **null=True**; `customization`, `customization_needed` bools;
`custom_settings` JSONField; `same_day_needed` bool; `dependency`, `dependency_needed`, `chain`,
`chain_needed` bools; `stop_groups` JSONField; `prefix` CharField(1); `protocol` Text(8192).

Also note `models.CharField.register_lookup(Length, 'length')` at `models.py:5-6` — a **global
monkeypatch of Django's `CharField` at import time**. Find what uses `__length` lookups and report
whether it is still needed.

## 2. Task 1 — Contract

Write `docs/api/runsheets.md`, one row per route: path, verb, guards, request body, response shape,
and **which other apps' data it returns**. `get-runsheet-data` is the big one — document it exactly,
including the ordering guarantees the frontend relies on.

Then add `tests/test_runsheets_contract.py` mirroring the earlier contract suites: every route,
unauthenticated / ordinary user / staff, asserting today's exact status codes and body keys.

## 3. Task 2 — `Step` almost certainly has a stray `name` column

> **Update (measured on the old Windows host — 00-CONTEXT §6.3 C22):** the prediction below
> turned out to be **FALSE**. `Step` has **no** `name` column: `Field.set_attributes_from_name`
> does `self.name = self.name or name`, so the field keeps its first binding
> (`process_category`). The chained assignment is a readability defect, not a schema defect.
> Re-verify on this checkout and keep the guard test
> `test_step_has_no_stray_name_column_defect_c22_is_false`; the migration path below is then
> moot and only the cleanup of the chained assignment is worth proposing.

`models.py:52` is not a comment, it is a chained assignment:

```python
process_category = name = models.CharField(blank=True, max_length=16)
```

That binds **both** `process_category` and `name` in the class body, so Django's metaclass sees two
fields and the `Step` table should have **two** CharField(16) columns. Confirm this by introspecting
the generated schema in `azura_scratch` (`manage.py inspectdb` or an `information_schema` query) and
report the definitive answer.

Then:
- grep the entire repo for reads/writes of `Step.name` or `step['name']` — note that `Header.name` is a
  legitimate field and `scheduling/utils.py` copies `header['name']` into the step frame, so grep
  results need care;
- if nothing uses the column, write `docs/step-name-column.md` describing the migration that removes
  it, and **wait for my approval** — dropping a column is irreversible;
- if something does use it, document which, and whether it is correct.
## 4. Task 3 — `blank=True` without `null=True` on every date

`Header.created`, `last_update`, `earliest_date`, `completion_date`, `activation_date` and
`Step.start`, `stop` are all `DateTimeField(blank=True)` with the `auto_now*` arguments commented out.
`blank` only relaxes **form/serializer** validation — the column stays `NOT NULL` and the field has **no
default**. So a save that does not supply a value hits an `IntegrityError`, or DRF coerces to
`datetime.min`, depending on the path.

Do this:
1. For each of those seven fields, determine **what actually gets written today** when the client omits
   it, and prove it with a test rather than reasoning about it.
2. Report whether any of them can end up as `0001-01-01` or similar sentinel dates, and what that does
   to `earliest_date` in the scheduler (`scheduling/utils.py` compares `earliest_date <= interval`) and
   to `GetUtilizationData` ranges. A sentinel `0001-01-01` `earliest_date` makes a step schedulable
   immediately, which may be silently changing behaviour today.
3. Propose the correct schema — `null=True` plus explicit `auto_now`/`auto_now_add` where intended — and
   write the **data migration that normalises sentinel values to `NULL`** as part of it. Present the
   plan; **wait for my approval** before applying, because it changes what the API returns for those keys.

## 5. Task 4 — Split plan for `views.py` (1,288 lines)

Do **not** split it in this prompt. Produce `docs/runsheets-split-plan.md` instead, showing the target
layout and proving it preserves the contract:

```
runsheets/views/
    __init__.py          # re-export every view class name imported by urls.py
    headers.py           # CreateHeaderView, CreateRandomHeadersView, GetHeadersView,
                         # UpdateSingleHeader, EditHeader, DeleteHeader, ReassignHeader
    groups.py            # AddGroupView, EditGroupsView, DeleteGroupView
    steps.py             # AddStepView, EditStepView, StartStopStepView, DeleteStep,
                         # MoveStepView, CancelStartView
    notes.py             # AddNoteView, DeleteNoteView
    data.py              # GetRunsheetData
    utilization.py       # GetUtilizationData
```

The plan must state:
- every name `urls.py` imports (it imports from `from .views import ...`) and how each still resolves,
- the shared helpers currently at module scope in `views.py` and where each goes,
- which helpers are imported by **other apps** — grep for `from runsheets.views import` and
  `runsheets.views.` across `shared`, `resources` and `scheduling`, and list them. If another app
  depends on something in here, that constrains the layout; report it before you commit to a shape.

The actual split happens in prompt 12, 13 and 14 as each area is worked on — one area per prompt, so
each split is reviewed in isolation.

## 6. Task 5 — Findings to report, not fix

One line each, with file:line:
- every `except:`,
- every multi-write view lacking `transaction.atomic()`,
- every `print()`,
- every N+1 — `get-runsheet-data` almost certainly queries groups and steps per header,
- every `json.loads(...)` applied to a value that is already a `JSONField` (`views.py:998` and `:1042`
  are `json.loads(step_instance.notes)` — flag these and determine whether the field actually holds a
  JSON **string** rather than JSON),
- every place `Step.batch_size` being `None` is assumed to be a number,
- every place `state` is compared to a bare integer with no named constant,
- whether `CreateRandomHeadersView` is authenticated, and what it does. If it can mass-create headers
  with weak guards, that is the first line of your report.

## 7. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest tests/test_runsheets_contract.py -q > .tmp/pytest-rs.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q; echo "exit=$?"

All green. `docs/api/runsheets.md`, `docs/runsheets-split-plan.md`, `docs/step-name-column.md` exist.
No application behaviour changed in this prompt.

## 8. Report format

1. **Is `CreateRandomHeadersView` authenticated, and what does it create?** — first line.
2. `docs/api/runsheets.md` — the table.
3. **The `Step.name` verdict**, with the introspected column list quoted.
4. The seven date fields: what gets written when omitted, proven by test.
5. The split plan, plus any cross-app dependency on `runsheets.views` that constrains it.
6. The §6 findings list with file:line.
7. pytest output.
