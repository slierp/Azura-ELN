# 12 — Phase 5b: Header and group lifecycle

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Prompt 11 must be complete first. **On the current Linux checkout its output does not exist yet**
(fresh clone of v1.34, 2026-12-06 — `00-CONTEXT.md` §9): verify before starting; if prompts 01-11
have not been run here, run them first. This prompt covers `CreateHeaderView`, `CreateRandomHeadersView`, `GetHeadersView`,
`UpdateSingleHeader`, `EditHeader`, `DeleteHeader`, `ReassignHeader`, `AddGroupView`, `EditGroupsView`,
`DeleteGroupView`, `GetRunsheetData` — and splits those into `views/headers.py` and `views/groups.py`
per `docs/runsheets-split-plan.md`.

Steps (`add-step`, `edit-step`, …) are prompt 13. Utilization is prompt 14.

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

## 1. Task 1 — `Header.code` allocation is race-prone

`code` is `PositiveIntegerField(unique=True)`. Find how `CreateHeaderView` and
`CreateRandomHeadersView` pick the next code. If it is `max(code) + 1` or similar, then two concurrent
creates raise **`IntegrityError` → HTTP 500**, and the frontend has no way to tell that apart from a
real failure.

Fix with whichever of these you can justify, and say why:
- `transaction.atomic()` + `select_for_update()` on the current maximum,
- a retry loop around `IntegrityError` (correct, simple, and does not serialise all creates), or
- a dedicated Postgres sequence.

Requirements either way:
- no 500s under concurrency — prove it with a test that fires N concurrent creates and asserts N
  distinct codes and zero 500s,
- codes are never reused after a delete unless that is deliberately intended,
- `CreateRandomHeadersView` must be **bulk-atomic**: partial creation of a random batch is worse than no
  creation.

Also report: what is the intended code format, is it user-visible and sortable, and is there an
exhaustion ceiling?

## 2. Task 2 — The `state` machine is undocumented

`state` is `PositiveSmallIntegerField(default=0)` and is compared to **bare integers** throughout,
including in the scheduler: `scheduling/utils.py:838` does `if not header['state'].iat[0] == 1:` to skip
inactive runsheets.

Produce `docs/runsheet-states.md`: every value, its meaning, which endpoints can set it, which
transitions are legal, and which transitions are currently reachable but nonsensical (e.g. going from
completed back to active, or deleting an active scheduled runsheet).

Then add a Python `IntEnum` (e.g. `HeaderState`) in `runsheets/models.py` or a new `runsheets/enums.py`,
replace every bare comparison in the apps with the named constant, and **add a check that rejects
illegal transitions**. Report any transition the current code permits that you believe is a bug, and
whether blocking it changes what the frontend can do.

## 3. Task 3 — Prefix-based access control on runsheets

`Header`, `Group` and `Step` each carry `prefix = CharField(max_length=1, default='A')`, and `Group`'s
comment says *"for access restriction"*. Users carry `restrict_access` / `runsheet_access` (bitmask, bit 0
↔ `'A'`), and `resources/views.py:10-24` has `get_prefix_list`.

Report and fix:
1. Does `GetHeadersView` filter by the caller's prefix access? **If not, any authenticated user can list
   every runsheet including restricted ones** — that would be the headline finding of this prompt.
2. Is `get_prefix_list` duplicated inside `runsheets/`, or imported from `resources.views`? Either is a
   smell; consolidate into one shared helper (put it in `shared/utils.py`) and have both apps use it.
   Preserve prompt 09's >32-bit and `alphabet[i]` overflow guards.
3. `Header.prefix`, `Group.prefix` and `Step.prefix` are three copies of the same value. Verify they are
   always consistent, and whether an endpoint lets a user change `prefix` on a header — which would let
   them move a restricted runsheet into an unrestricted prefix. **If that is possible, it is an
   authorisation bypass; fix it and flag it prominently.**
4. `ReassignHeader` changes the owning `name`. Verify it is staff-guarded and that reassignment cannot be
   used to launder a runsheet past the prefix restriction.
## 4. Task 4 — Groups

`Group`'s model comment says *"order in database is order in groups"* — so **row insertion order is
load-bearing**, and `scheduling/utils.py::process_runsheets` transposes the group rows into columns and
uses `groups.sum(axis=1)` as the sample `amount`. That means group order determines which group is which,
and the frontend depends on it.

Report and fix:
1. **Explicit ordering.** Relying on unordered `SELECT` returning insertion order is not guaranteed by
   PostgreSQL. Add a deterministic ordering (`ordering` on the model, or an explicit index column) that
   reproduces today's observed order, and verify with a test over many rows. If you add a column, it is a
   schema change — present the migration and wait for approval.
2. `sample_type` is a `CharField(max_length=8)`, **not** a FK to `SampleType`. So deleting a sample type
   leaves groups referencing a name that no longer exists, and the scheduler then has no matching sample.
   Report every consequence, and whether `delete-sampletype` guards against it (coordinate with prompt 10).
3. `label` is `CharField(max_length=3)`; confirm uniqueness within a header is enforced — the scheduler
   and frontend both key on labels.
4. `EditGroupsView` appears to replace a whole group set. Make that **atomic**: delete-and-reinsert inside
   one `transaction.atomic()`, so a failure cannot leave a header with no groups.
5. `DeleteGroupView` — deleting a group must reconcile `Step.selected_groups` (a 64-bit bitmask keyed to
   group positions) and `Step.stop_groups`. **Deleting group 2 of 4 shifts every later group's bit**, so
   every step's `selected_groups` must be rewritten or the bit must be reserved. Determine what happens
   today — a silent mis-selection of samples is a serious data-integrity bug.

## 5. Task 5 — Transactions and N+1

- `create-header` writes the header and then its groups. Wrap in `transaction.atomic()`.
- `delete-header` CASCADEs groups, steps, and their scheduling items. Confirm what is removed, in what
  order, and that an **active scheduled** runsheet cannot be silently deleted out from under the
  scheduler.
- `GetHeadersView` and `GetRunsheetData`: add `select_related` / `prefetch_related` so groups and steps
  are not fetched per header. Report query counts before and after for 50 headers × 5 groups × 20 steps.
- Preserve the exact response ordering the frontend depends on. `prefetch_related` does not change
  queryset order, but nested `.all()` calls do — assert ordering in tests **before** you optimise, so you
  can prove you did not change it.

## 6. Task 6 — Split and hygiene

Move the header and group views into `runsheets/views/headers.py` and `views/groups.py` with a
`views/__init__.py` re-exporting every name `urls.py` imports. Remove `print()`, narrow `except:` (flag
any change in status code rather than shipping it), and replace the sentinel `'None'` default on
`Header.name` with something honest — report first, since the string `'None'` may be compared literally
somewhere.

## 7. Tests

`tests/test_runsheets_headers.py`: concurrent code allocation; state-transition rejection; prefix
filtering for `user_a` / `user_b` / `user_open` from the prompt-08 fixtures; prefix-change and
reassign bypass attempts; atomic group replacement under injected failure; group-deletion bitmask
reconciliation; ordering stability over 200 rows.

## 8. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest tests/test_runsheets_contract.py tests/test_runsheets_headers.py -q > .tmp/pytest-rsh.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && grep -nE '^\s*print\(' runsheets/views/*.py 2>/dev/null; echo "exit=$?"

The contract suite must stay green **throughout** the split — run it immediately after the move, before
making any functional change, so a broken re-export is caught separately from a behaviour change.

## 9. Report format

1. **Does `GetHeadersView` restrict by prefix, and can `prefix` be changed to escape a restriction?**
2. The `Header.code` strategy chosen and the concurrency test output.
3. `docs/runsheet-states.md` condensed, plus transitions you now block and why.
4. Group ordering verdict, and the `selected_groups` reindexing verdict.
5. Query counts before/after.
6. What moved where in the split, and proof `urls.py` still resolves every name.
7. Contract decisions deferred to me.
8. pytest output.
