# 08 — Phase 4a: `resources` survey and contract

You are working on the Azura ELN Django backend at `/home/ronald/git/Azura-ELN/backend` (`~/git/Azura-ELN/backend`) — Linux host, bash, Python 3.14.4 in `.venv`; see `00-CONTEXT.md` §2 for the full environment facts.
Phase 3 must be complete first. Do only the survey/harness work — the access-control fix is prompt
09, the CRUD fixes are prompt 10. **On the current Linux checkout none of that exists yet**
(fresh clone of v1.34, 2026-12-06 — `00-CONTEXT.md` §9): verify before starting; if prompts
01-07 have not been run here, run them first.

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

| File | Lines |
|---|---|
| `resources/views.py` | 739 |
| `resources/services.py` | 344 (backup — prompt 06) |
| `resources/assistant.py` | 252 (backup restore worker — prompt 06) |
| `resources/serializers.py` | 114 |
| `resources/models.py` | 77 |
| `resources/urls.py` | 43 (32 routes: 24 API + 8 backup) |

### Models

- **`SampleType`** — UUID pk, `name` (16, unique), `active`, `unit` (8), `specification` (64),
  `previous_id` PositiveSmallInt.
- **`ProcessCategory`** — UUID pk, **`parent_id` self-FK (null, CASCADE)**, `previous_id`, `name`
  (16, unique), `active`, capability flags `operator`, `tool`, `groups`, `dependency`, `time`,
  `chain`; plus `restrict_access` bool and `runsheet_access` PositiveIntegerField.
- **`ProcessRecipe`** — FK `category_id`, `name`, `active`, `time_fixed` / `time_per_batch`
  DurationField, `batch_size` PositiveSmallInt(default 1), `customization` bool, `custom_settings`
  **JSONField**, `same_day_needed` bool, `protocol` TextField(8192). Model comment: *"backup DOES
  NOT restore original pk"*.
- **`Tool`** — UUID pk, `name` unique, `previous_id`, `active`, `specification`,
  `availability_set` bool, `start_time` / `end_time` TimeField(default `'00:00'`), **`week_days`
  PositiveSmallIntegerField(null=True)**, `object_type` PositiveSmallInt (0 = tool, 1 = operator),
  `area`.
- **`ToolQualification`** — FK `category_id`, FK `object_id` → `Tool`, plus `@property object_type`
  reading `self.object_id.object_type`.
- `BackupInternal` / `BackupExternal` / `BackupEventLog` — prompt 06.

`previous_id` is an **app-maintained ordering column**, not Django's `order_with_respect_to`. Every
list and edit endpoint must keep it consistent — a recurring bug source. Map it.

## 2. Task 1 — Endpoint contract

Write `docs/api/resources.md`, one row per route in `resources/urls.py`:

| Path | Verb | Guard | Request body | Response shape | Notes |

`views.py:8` imports `check_authentication`, `check_authentication_staff`, `authentication_failed`
from `shared.views`. For each view record exactly which guards run. Several read endpoints are
**`put`** — deliberate, must not change.

Record per endpoint whether a write returns **the full refreshed list** (many do — see
`CreateSampleTypeView` L46-48) or a bare success object. That difference is contract.

## 3. Task 2 — `previous_id` ordering model

For every model with `previous_id`, report:
- which endpoints read it, and in what order they return,
- which endpoints write it, and whether that write is inside `transaction.atomic()`,
- what happens on a **concurrent** create of the same `name`,
- whether `previous_id` can be left duplicated or gapped, and whether anything depends on
  contiguity,
- whether `delete` renumbers, and what a gap does to frontend ordering.

Write `docs/previous-id.md`. Do not change behaviour yet — prompt 10 does.
## 4. Task 3 — Contract test harness for `resources`

Add `tests/test_resources_contract.py`, mirroring `tests/test_shared_contract.py`:
- one case per route: unauthenticated → assert today's exact status and body keys;
- one case per route: ordinary user → assert today's status;
- one case per route: staff → assert today's status.

Then build **the fixture set prompt 09 depends on** and put it in `tests/conftest.py` so it is
reusable:

- a three-level category tree `Root` → `Child` → `Grandchild`, plus a second tree `Other`;
- users: `user_open` (`restrict_access=False`, `runsheet_access=0`), `user_a`
  (`restrict_access=True`, `runsheet_access=0b01` — bit 0 only), `user_b`
  (`restrict_access=True`, `runsheet_access=0b10` — bit 1 only);
- categories: `Root` with `restrict_access=True` and `runsheet_access=0b01` (so `user_a` may see
  it, `user_b` may not), and `Locked` with `restrict_access=True` and `runsheet_access=0b100`
  (bit 2 — visible to **neither** fixture user);
- `Child` and `Grandchild` with `restrict_access=False`, hanging under `Root`, so the cascade is
  what is being tested;
- `ProcessRecipe` and `ToolQualification` rows attached to `Root`, `Child` and `Grandchild`, so
  prompt 09 can test whether hiding a category also hides its children's recipes and
  qualifications.

The bitmask convention: `runsheet_access` is an integer read as bits, bit 0 ↔ `'A'` — see
`get_prefix_list` at `resources/views.py:10-24`. State the values you used in the report.

## 5. Task 4 — Findings to report, not fix

One or two lines each, with file:line:
- every `except:` in `resources/views.py` and what it can swallow,
- every write endpoint missing `transaction.atomic()`,
- every N+1: a queryset iterated in Python then re-iterated, or FK access in a loop without
  `select_related`,
- every `print()`,
- every place `custom_settings` is assumed to be a list, a dict, or non-null,
- whether `Tool.week_days` being nullable breaks any endpoint,
- whether the `ToolQualification.object_type` property causes an N+1 in list serialisation —
  `self.object_id.object_type` is one query per row, so it almost certainly does.

## 6. Definition of done

    cd ~/git/Azura-ELN/backend && .venv/bin/python manage.py check; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest tests/test_resources_contract.py -q > .tmp/pytest-res.log 2>&1; echo "exit=$?"
    cd ~/git/Azura-ELN/backend && .venv/bin/python -m pytest -q; echo "exit=$?"

All green, and the category fixtures must be usable by prompt 09 without modification.

## 7. Report format

1. `docs/api/resources.md` — paste the table.
2. Which read endpoints are `put`, and which writes return a full refreshed list.
3. `docs/previous-id.md` condensed, with the concurrency verdict.
4. The §5 findings list, each with file:line.
5. The fixtures you created, with exact bitmask values, so I can reason about prompt 09.
6. pytest output.
