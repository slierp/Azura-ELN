# 10 — Phase 4c: `resources` CRUD, referential integrity, `previous_id`

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Prompts 08 and 09 must be complete first; `docs/api/resources.md` and `docs/previous-id.md` must
exist. **On the current Linux checkout they do not yet** (fresh clone of v1.34, 2026-12-06 —
`00-CONTEXT.md` §9): verify before starting; if the earlier prompts have not been run here, run
them first.

## 0. Ground rules

- Shell is **bash** on Linux (POSIX conventions; no PowerShell). Where an exit code matters,
  append `; echo "exit=$?"` to the command and read it back. Non-zero means it failed, however
  tidy the output looks.
- The repo path is `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`). No spaces —
  paths do not need quoting. The `.venv` is **already active** in the shell (`VIRTUAL_ENV` set,
  `.venv/bin` first on `PATH`), so never run `source .venv/bin/activate` — `python`, `pip` and
  `pytest` resolve into it, and `.venv/bin/python` (used throughout below) is equally fine.
- Output over ~40 lines: `> .tmp/X.log 2>&1` then read the file. `mkdir -p .tmp` first;
  `rm -rf .tmp` last.
- **Ask me before:** `git push`/`reset`/`clean`; non-scratch DB; any `rm -rf` outside `.tmp`;
  new runtime dependency; changing any URL path, verb, or response field.
- **The HTTP API contract is frozen.**
- Read before you write. Plan, implement, verify with real output.

## 1. Task 1 — Cascade deletes are destructive and unguarded

`ProcessCategory.parent_id` is `ForeignKey('self', on_delete=models.CASCADE)`. **Deleting a parent
deletes the entire subtree**, plus every `ProcessRecipe` and `ToolQualification` hanging off any of
them. `Tool` deletion CASCADEs to its `ToolQualification` rows silently.

1. Write a test proving what `delete-processcategory` does to a 3-level tree today. Paste it.
2. Make `DeleteProcessCategoryView` refuse when the category has children **or** recipes **or**
   qualifications, unless the request explicitly asks for a cascade. **Whether to add that flag is my
   decision — propose it and default to refusing.** Report the refusal response shape and confirm it
   matches the error envelope the frontend already parses.
3. Guard `Tool` deletion: warn if qualifications would be lost.
4. Report every other `on_delete=CASCADE` in `resources/models.py` and what it can take down.

## 2. Task 2 — Uniqueness semantics

- `SampleType.name`, `ProcessCategory.name` and `Tool.name` are `unique=True`. In PostgreSQL that is
  **case-sensitive**, so `Tool` and `tool` both insert. `shared.User` already uses
  `UniqueConstraint(Lower('name'), Lower('email'))` for exactly this reason. Decide per model whether
  case-insensitive uniqueness is intended; if so add the same `Lower()` constraint **plus a data
  migration that detects and reports existing collisions** rather than silently failing.
- **`Tool.name` is globally unique across tools *and* operators**, because both live in the `Tool`
  table discriminated by `object_type`. So `create-operator` cannot reuse a tool's name. Confirm this
  is intended; if not, the fix is a conditional unique constraint on `(name, object_type)` — a schema
  change, so **propose it, do not implement it.**
- **`ToolQualification` has no uniqueness constraint at all.** Duplicate `(category_id, object_id)`
  rows are possible, and `scheduling/utils.py::get_qualified_resources` would then return the same
  resource twice, perturbing resource selection. Verify duplicates can be created through
  `add-qualification`, then add a `UniqueConstraint` **with a data migration that deduplicates first**.
  Report the duplicate count found in `azura_scratch`.

## 3. Task 3 — `previous_id` integrity

From `docs/previous-id.md`, fix:
- renumbering writes inside `transaction.atomic()` with `select_for_update()` on the affected rows, so
  concurrent edits cannot produce duplicate or lost positions;
- delete must renumber, atomically with the delete;
- reject a request that would create a **cycle** in `ProcessCategory` — a category cannot be its own
  ancestor. Today the self-FK allows it, and prompt 09 had to defend against the resulting hang.

Tests: concurrent create, concurrent reorder, delete-and-renumber, rejected cycle.

## 4. Task 4 — Field validation that silently corrupts scheduling

These feed the scheduler; bad values are the worst class of bug because the symptom shows up elsewhere.

- **`Tool.week_days`** is `PositiveSmallIntegerField(null=True)`. `scheduling/utils.py::convert_weekdays`
  does `bin(week_days)` → **`TypeError` on `None`**. And `0` means *no days selected*, making the
  resource permanently unavailable. So `None` and `0` mean opposite things and neither is validated.
  Pick the semantics (`None` = unrestricted is the sane reading), enforce it, and make the scheduler
  agree. Report the choice — it changes which resources get scheduled.
- **`Tool.start_time` / `end_time`** default to `'00:00'`; `process_resource_availability` treats
  `start_time == end_time` as "no restriction". Reject a partially-set pair (e.g. `09:00`/`00:00`),
  which currently means *no restriction* rather than *ends at midnight*.
- **`ProcessRecipe.batch_size`** defaults to 1 but **allows 0**. In the scheduler `amount / batch_size`
  yields `inf`, not `NaN`, so the existing `fillna(0)` guard never fires and duration is nonsense. Add
  `MinValueValidator(1)` **and** a defensive scheduler guard (coordinate with prompt 17), plus a
  migration-time check for existing `batch_size = 0` rows.
- **`ProcessRecipe.custom_settings`** is a `JSONField`; the model comment says *"empty list does not work
  in angular"*. Find every reader and report the exact shape each expects — list, dict, or null — then
  add a validator enforcing one shape without breaking existing rows.
- `ProcessRecipe.protocol` is `TextField(max_length=8192)`; confirm the limit is enforced on write.
## 5. Task 5 — Endpoint hygiene

- Wrap every multi-write endpoint in `transaction.atomic()`. List each one you touched.
- `raise APIException(str(serializer.errors))` is the standard error path — it turns DRF's structured
  errors into a **Python repr string**. Preserve it (contract), but report the number of call sites
  and what a structured version would look like, as a proposal.
- Remove every `print()`, replacing with the `azura` logger.
- Narrow every `except:` in `resources/views.py`; where narrowing would change a status code, list it
  as a contract decision instead of shipping it.
- Add `select_related` / `prefetch_related` where prompt 08 found N+1s, and fix the
  `ToolQualification.object_type` property N+1 with an annotation or `prefetch_related('object_id')`.
  Report query counts before and after for a realistic dataset.

## 6. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest tests/test_resources_crud.py -q > .tmp/pytest-crud.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -nE '^\s*print\(' resources/views.py; echo "exit=$?"

New tests green, whole suite green, `print()` gone. Any schema change must ship with a migration that
runs clean against a copy of data containing duplicates and a `batch_size = 0` row.

## 7. Report format

1. What a cascade delete does today, with the test output.
2. Uniqueness decisions per model, and the `ToolQualification` duplicate count found.
3. `previous_id` concurrency fixes and their tests.
4. **The `week_days` semantics decision and its scheduling consequence** — call this out, it can
   change results in production.
5. Every validator added, and how existing bad rows were handled.
6. Endpoints now inside `transaction.atomic()`.
7. Query-count improvements.
8. Contract decisions you deferred to me.
9. pytest output.
