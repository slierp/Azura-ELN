"""`Header.state` — the experiment-sheet lifecycle (prompt 12 §2).

Before this module the lifecycle existed only as bare integers scattered over two apps
(defect **F8** in `docs/api/runsheets.md` §11) and as one comment. This is the single
readable statement of what the values mean, which endpoints may write them, and which
transitions the backend accepts. `docs/runsheet-states.md` is the prose version with the
measurements behind every claim.

What the code actually does with each value:

| Value | Written by | Read by |
|---|---|---|
| `DRAFT` (0) | `create-header` (always, including a copy), `create-header` copy path forces it | the seven layout routes refuse anything else (`Experiment sheet is not in draft mode!`) |
| `ACTIVE` (1) | `edit-header` (the client's doing), `create-random-headers` | the scheduler: `scheduling/views.py:87 filter(state=1)`, `scheduling/utils.py:848` |
| `CLOSED` (2) | nothing in this backend; only `edit-header` can put it there | `get-headers filter_state` drops `state > 1` |

`CLOSED` is the name for "the sheet is out of the scheduler's and the draft editor's
way". The backend never assigns it: the frontend does, through `edit-header`. Any value
above 1 behaves identically today (`state__lte=1` and `state=1` treat them the same),
which is a hole rather than a feature — see `STATE_DOMAIN` and
`docs/runsheet-states.md` §4.
"""

from enum import IntEnum


class HeaderState(IntEnum):
    DRAFT = 0     # editable layout: groups, steps, order
    ACTIVE = 1    # in the scheduler's hands; layout frozen
    CLOSED = 2    # retired: hidden by the list's state filter, never scheduled


#: The only values a client may name in `edit-header`. `PositiveSmallIntegerField`
#: accepts up to 32767, and every value above 1 already behaves like `CLOSED`, so an
#: unvalidated write silently creates a state the code has no name for.
STATE_DOMAIN = frozenset(int(state) for state in HeaderState)

#: Which states each state may become. Reflexive on purpose: `edit-header` receives the
#: whole sheet, so a body whose `state` equals the stored `state` is an ordinary edit,
#: not a transition, and must keep answering 200 (contract pin,
#: `test_edit_header_stamps_activation_date_only_on_the_way_into_active`).
#:
# `ACTIVE -> DRAFT` and `CLOSED -> anything` are refused; `docs/runsheet-states.md` §3
# gives the reason and the one-line revert for each, because both are decisions the
# frontend can feel.
LEGAL_TRANSITIONS = {
    HeaderState.DRAFT: frozenset({HeaderState.DRAFT, HeaderState.ACTIVE,
                                   HeaderState.CLOSED}),
    HeaderState.ACTIVE: frozenset({HeaderState.ACTIVE, HeaderState.CLOSED}),
    HeaderState.CLOSED: frozenset({HeaderState.CLOSED}),
}


def state_is_known(value):
    """True when `value` is one of the states this app has a name and a behaviour for."""
    try:
        return int(value) in STATE_DOMAIN
    except (TypeError, ValueError):
        return False


def transition_is_legal(old_state, new_state):
    """True when a sheet in `old_state` may be moved to `new_state`.

    Unknown on either side is illegal, including an `old_state` that a legacy row holds
    (e.g. a hand-written `state = 7`): the caller refuses rather than inventing a rule
    for a state it cannot name.
    """
    if not state_is_known(old_state) or not state_is_known(new_state):
        return False

    return int(new_state) in LEGAL_TRANSITIONS[HeaderState(int(old_state))]
