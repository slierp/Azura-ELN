# Experiment-sheet states (`Header.state`) — the lifecycle, named

Written by prompt 12 §2 (Phase 5b). Before it, `state` was a bare integer: `0` here, `1`
there, `state__lte=1` in a filter, no name anywhere in the codebase, and `edit-header`
would store any of the 32767 values `PositiveSmallIntegerField` allows.

The names live in `runsheets/enums.py`; this file is the table they encode.

## 1. The three states

| Value | `HeaderState` | Meaning | Who may change it |
|---|---|---|---|
| 0 | `DRAFT` | The sheet is being laid out. The seven layout routes (`add-group`, `edit-groups`, `delete-group`, `add-step`, `edit-step`, `delete-step`, `move-step`) refuse it in any other state. | its owner, through `edit-header` |
| 1 | `ACTIVE` | The sheet is in the scheduler's queue: `scheduling/views.py` reads `Header.objects.filter(state=HeaderState.ACTIVE)` and `scheduling/utils.py` drops anything else. The layout is frozen. | its owner, through `edit-header` |
| 2 | `CLOSED` | The sheet is finished. It leaves the `get-headers` list (`state__lte=ACTIVE`) and the scheduler at the same moment. | its owner, through `edit-header` |

`STATE_DOMAIN = frozenset({0, 1, 2})`. Nothing else is a state; a row holding another
value is a legacy row the application refuses to reason about (see §4).

## 2. The transition table

`LEGAL_TRANSITIONS` in `runsheets/enums.py`, and the same table here:

| from \ to | DRAFT (0) | ACTIVE (1) | CLOSED (2) |
|---|---|---|---|
| **DRAFT (0)** | yes | yes | yes |
| **ACTIVE (1)** | **no** | yes | yes |
| **CLOSED (2)** | **no** | **no** | yes |

Every row is **reflexive on purpose**. `edit-header` sends the whole sheet, nine keys at a
time, so re-sending the state a sheet already has is an ordinary edit and must keep
answering 200 — `tests/test_runsheets_contract.py::test_edit_header_stamps_activation_date_only_on_the_way_into_active`
does exactly that, and it is why the same-state cell is legal rather than a no-op refusal.

The two refusals are the ones that matter:

* **`ACTIVE -> DRAFT`** would resurrect a sheet the scheduler has already read. Its steps
  may carry operator names and real start/stop times, and a draft sheet's layout is
  editable, so the run record and the layout could disagree with no trace.
* **`CLOSED -> *`** is how a retired sheet reappears in a list or a schedule.

## 3. What stamps `activation_date`

`edit-header` sets `activation_date = now` only on the way **into** ACTIVE, i.e. when the
body's state is ACTIVE and the stored state is not. Re-editing an ACTIVE sheet keeps the
original stamp and bumps `last_update`. Pinned by the contract test named above; the
comparison is now `form['state'] == HeaderState.ACTIVE and old_state != HeaderState.ACTIVE`
rather than `== 1 and old_state != 1`.

## 4. What `edit-header` refuses now

Two new 400s, both from `runsheets/views/headers.py`:

| Condition | Body | Before |
|---|---|---|
| body state outside `STATE_DOMAIN` (e.g. `5`, `"x"`, `null`) | `{"detail":"Unknown experiment sheet state!"}` | stored silently; `5` was accepted as "some state", a non-integer reached the column and answered 500 |
| a transition the table forbids | `{"detail":"Experiment sheet state transition is not allowed!"}` | stored silently |

A row whose *stored* state is unknown (a legacy value) is refused on **both** sides:
`state_is_known` fails and `transition_is_legal` returns False, so the sheet cannot be
moved by an edit that guesses at its meaning. Fixing such a row is a data migration with
the owner's decision, not a route's.

The refusals are new behaviour for a call that previously corrupted state, never for a
legal one, so no cell of `tests/test_runsheets_contract.py` moves — that suite stayed at
140 passing across the change.

## 5. Where each end reads the value

| End | Reads | File |
|---|---|---|
| create (single) | `state: HeaderState.DRAFT` | `runsheets/views/headers.py` |
| create (random batch) | `state: HeaderState.ACTIVE` — the batch exists for the scheduler | same |
| list filter | `state__lte=HeaderState.ACTIVE` | same (`GetHeadersView`) |
| layout guards | `state != HeaderState.DRAFT` → 400 | `runsheets/views/_base.py::require_draft`, used by `headers.py`, `groups.py`, `_legacy.py` |
| scheduler queue | `filter(state=HeaderState.ACTIVE)` | `scheduling/views.py` |
| scheduler worker | `header['state'].iat[0] == HeaderState.ACTIVE` | `scheduling/utils.py` |

## 6. What is *not* enforced, and why

* **The column is still an unconstrained `PositiveSmallIntegerField`.** A 3-value `CheckConstraint`
  would be the honest next step, but it needs a data migration over existing rows first and
  a decision about what a legacy row means — that is a schema proposal, not a guard.
* **Nothing transitions a sheet on its own.** No scheduler job closes a sheet whose steps are
  all finished; `CLOSED` is only ever written by a human through `edit-header`.
* **`state` is not part of the ownership model.** Re-assigning a sheet (`reassign-header`)
  does not touch it, and a reassigned ACTIVE sheet stays ACTIVE for its new owner.

## 7. Where this is pinned

`tests/test_runsheets_headers.py`:
`test_the_state_domain_and_the_transition_table_are_pinned` (the table itself),
`test_edit_header_refuses_a_state_the_app_has_no_name_for`,
`test_edit_header_refuses_forbidden_transitions` (parametrised over the three refusals),
`test_edit_header_still_answers_200_for_every_legal_transition` (parametrised over the four
legal ones), and `test_the_draft_guards_name_the_same_state_the_scheduler_filters_on`,
which ties the guard's enum to the state `edit-header` writes.
