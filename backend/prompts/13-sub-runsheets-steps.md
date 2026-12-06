# 13 — Phase 5c: Steps, notes, and the step/worker write race

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Prompt 12 must be complete first and `runsheets/views/` must be a package by then. **On the
current Linux checkout it is not** (fresh clone of v1.34, 2026-12-06 — `00-CONTEXT.md` §9):
verify before starting; if prompts 01-12 have not been run here, run them first. This prompt
covers `AddStepView`,
`EditStepView`, `StartStopStepView`, `CancelStartView`, `DeleteStep`, `MoveStepView`, `AddNoteView`,
`DeleteNoteView`, `GetRunsheetData` → `views/steps.py`, `views/notes.py`, `views/data.py`.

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

## 1. Task 1 — `json.loads()` on a `JSONField`

`runsheets/views.py:998` and `:1042` do `json.loads(step_instance.notes)`, but `notes` is a
`JSONField`, which Django already deserialises into a Python object. `json.loads(<dict>)` raises
`TypeError`.

Determine which is true and fix accordingly:
- the path is **dead** — say so and prove it with coverage;
- `notes` actually stores a double-encoded JSON **string**, in which case every writer is
  double-encoding; fix writer and reader together and add a migration normalising existing rows; or
- the path is reachable and raising 500s today.

Report the verdict with evidence before changing anything. Then run the same check on every other
`JSONField`: `Header.filenames`, `Step.stop_groups`, `Step.custom_settings`,
`ProcessRecipe.custom_settings`.

## 2. Task 2 — `previous_id` is an ordinal, not a FK, and the scheduler depends on `0`

`Step.previous_id` is `PositiveSmallIntegerField(blank=True, null=True)`. **Not** a FK — it is a
1-based ordinal within the runsheet, and `scheduling/utils_mixin.py:362,439` treats **`previous_id == 0`
as "this is the first step"**. `scheduling/utils.py:813` loads steps with `.order_by('previous_id')`.

1. **`NULL` is not `0`.** `NULL == 0` is false, so a step with `previous_id = NULL` is treated as a
   continuation of something that does not exist. Determine whether `NULL` can occur, what the scheduler
   then does, and make the representation consistent — `0` for first step, non-null always. Include a
   migration rewriting existing `NULL`s and report how many it found.
2. **`move-step` must renumber the whole chain** and keep every `dependency_needed` link valid. Wrap in
   `transaction.atomic()` with `select_for_update()` on the runsheet's steps; test a concurrent pair.
3. `delete-step` must renumber too. A dangling `previous_id` makes the scheduler apply the wrong
   dependency — a wrong-schedule bug that looks like a scheduler defect.
4. Make the invariant checkable: within a header, `previous_id` is unique and in range. Propose the
   constraint; if it needs a schema change, present the migration.

## 3. Task 3 — Write-time validation the scheduler assumes

`scheduling/utils.py:862-866` collapses capability/user-toggle pairs:

```python
steps['tool_needed']       = steps['tool']              & steps['tool_needed']
steps['operator_needed']   = steps['operator']          & steps['operator_needed']
steps['dependency_needed'] = steps['dependency']        & steps['dependency_needed']
steps['chain_needed']      = steps['chain']             & steps['chain_needed']
```

Both operands must be non-null booleans or the result is `None`, which then breaks the truth tests in
`utils_mixin.py`. Add write-time validation so an inconsistent pair cannot be stored, plus a migration
reporting existing bad rows.

Also validate on write:
- **`process_category`** must name an existing `ProcessCategory` **the caller may see** (the prompt-09 leak
  through a different door) and must be active;
- **`process_recipe`** must exist and belong to that category;
- **`selection_method`** in `0..5` — `process_runsheets` handles only those; out of range falls through to
  "all groups", silently scheduling every sample;
- **`batch_size`**: nullable here, and the scheduler computes `amount / batch_size`. `0` gives `inf`, which
  `fillna(0)` does **not** catch; `None` gives `NaN`. Enforce `>= 1` and report existing `0`/`NULL` rows;
- the four `*_needed` flags must be `False` whenever their capability twin is `False`;
- `chain_needed` vs `utils_mixin.py:121-122`, which **disables chaining entirely unless
  `strict_prioritization` is on** — a user who enables chain on a step gets nothing. Report the mismatch.

## 4. Task 4 — The step/worker concurrent-write race

`startstop-step` and `cancelstart-step` write `operator_start`, `operator_stop`, `stop_groups`, `state`.
The scheduling worker independently writes `start`, `stop` and item rows for the same steps.

Determine and report:
- is there **any** locking between them? If both can write the same `Step` concurrently, one silently
  clobbers the other;
- whether `operator_stop` non-length is the only thing stopping the scheduler re-scheduling a stopped
  step — `scheduling/utils.py:1003` sets `duration = 0` when it has length. A race between "user stops"
  and "worker schedules" can produce a schedule entry for a stopped step;
- the minimum correct fix. A `select_for_update()` on the `Header` row for the duration of scheduling
  writes, or an optimistic version column on `Step`, both work. State which you chose and why, and add a
  test that forces the interleaving.

This is the most likely source of "the schedule is sometimes wrong and we cannot reproduce it".
## 5. Task 5 — Notes, and `GetRunsheetData`

- `AddNoteView` / `DeleteNoteView` mutate `Step.notes`. Make the read-modify-write atomic
  (`select_for_update()` on the step, or an atomic `JSONField` update) — two users adding notes at once
  currently lose one of them.
- `GetRunsheetData` is the endpoint the runsheet editor is built on. Before touching anything, write a
  test capturing its **full response structure** against a fixture with several headers, groups and
  steps — nested keys, list ordering, and the exact representation of null dates. That test is the safety
  net for both this prompt and prompt 14.
- Then add `select_related` / `prefetch_related` for `header_id` and anything else fetched per row, and
  report query counts before and after.

## 6. Task 6 — Split and hygiene

Move step views into `views/steps.py`, note views into `views/notes.py`, `GetRunsheetData` into
`views/data.py`, with `views/__init__.py` re-exporting every name `urls.py` imports. **Run the contract
suite immediately after the move, before any functional change**, so a broken re-export is distinguishable
from a behaviour change.

Then: remove `print()`, narrow `except:` (flag any status-code change rather than shipping it), and
replace bare integer comparisons on `state` with the enum from prompt 12.

## 7. Tests

`tests/test_runsheets_steps.py`:
- the response-structure snapshot for `GetRunsheetData`, taken **before** any change;
- `previous_id`: NULL handling, first-step semantics, `move-step` renumbering, concurrent moves,
  `delete-step` renumbering;
- each §3 validation rule, both accept and reject;
- restricted-category rejection: `user_b` cannot add a step whose `process_category` is `Locked`;
- the forced user-stop-versus-schedule interleaving from §4;
- two concurrent `add-note` calls preserve both notes;
- `json.loads` fix: whatever the verdict was, a regression test for that exact case.

## 8. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py makemigrations --check --dry-run; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest tests/test_runsheets_contract.py tests/test_runsheets_steps.py -q > .tmp/pytest-steps.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -rnE 'json\.loads\((step|header|obj|instance)' --include='*.py' --exclude-dir=.venv .; echo "exit=$?"

Contract suite green throughout, new suite green, whole suite green. The last command's remaining hits
must each be justified in the report.

## 9. Report format

1. **The `json.loads` verdict**, with evidence.
2. **The step/worker race verdict** and the fix chosen.
3. `previous_id`: how many `NULL`s found, what the scheduler did with them, and the new invariant.
4. Every validation added, with the count of existing rows that violated it.
5. The `chain_needed` / `strict_prioritization` mismatch, stated plainly.
6. `GetRunsheetData` query counts before/after, and confirmation the response structure is unchanged.
7. What moved where in the split.
8. Contract decisions deferred to me.
9. pytest output.
