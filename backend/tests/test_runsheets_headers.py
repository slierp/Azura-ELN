"""Prompt 12 §7: the behaviour prompt 12 **deliberately changes**.

`tests/test_runsheets_contract.py` is the net frozen in prompt 11 and it is not edited
here: it pins what `runsheets` answered before this prompt, and this file pins what it
answers now. Between them the two files are the change, which is the point of the
contract - a prompt may move a cell only by editing the contract deliberately, in its own
commit, with the reason written down.

The defects this file names come from prompt 12 §1-§6:

* §1  `Header.code` was allocated with `max(code) + 1` and no transaction, so a second
      concurrent create took a unique violation through the view (**F1**, HTTP 500).
* §2  `Header.state` was a bare integer on both ends of the wire, and `edit-header`
      accepted any of the 32767 values `PositiveSmallIntegerField` allows (**F8/C1**).
* §3.3 `create-header`'s `code_copy` read any sheet in the database, including one whose
      prefix the caller may not read, and left the copy's groups and steps carrying the
      **source** prefix (C12's sibling, and a prefix exfiltration channel).
* §4  `Group` ordering was a comment and three `order_by('id')` call sites, and
      `edit-groups` wrote group N of N+1 without a transaction (**F7**).
* §5  nothing in the app ran in a transaction, so a failure half-way through `create-header`
      left a sheet with half its layout (**C3**).
* §6  every guard was a bare `except:` (**F16**).

What is *not* tested here, and why:

* A real two-thread race against PostgreSQL. Inside a pytest transaction each thread gets
  its own connection and the outer transaction is per-thread, so the interleaving is not
  reproducible; the collision is **injected** at the exact point the race produces it
  (between the `MAX(code)` read and the `INSERT`), which is the same failure the threads
  produce, deterministically.
* The Cython extension list in `cython/setup.py`: no test pins it and the suite does not
  compile it (00-CONTEXT §5). It stays a manual checklist item.
"""

import json
from datetime import datetime, UTC
from typing import ClassVar

import pytest
from django.db import connection
from django.test import override_settings

API = "/api/"

# shared/views.py::authentication_failed and the refusals the header routes share.
AUTH_FAILED_BODY = '{"detail":["Login credentials expired or not accepted! Please log out and in again!"]}'
PREFIX_BODY = '{"detail":"Access denied because of experiment sheet prefix!"}'
NOT_OWNER_BODY = '{"detail":"Not owner of experiment sheet!"}'
DRAFT_BODY = '{"detail":"Experiment sheet is not in draft mode!"}'
UNKNOWN_STATE_BODY = '{"detail":"Unknown experiment sheet state!"}'
BAD_TRANSITION_BODY = '{"detail":"Experiment sheet state transition is not allowed!"}'
NO_STEPS_BODY = '{"detail":"No steps to copy! Create at least one step first."}'  # prompt 25 §4
HTML500 = "HTML500"

NOW = datetime(2026, 1, 15, 10, 30, tzinfo=UTC)
SENTINEL = datetime(1990, 1, 1, tzinfo=UTC)


def make_header(code=1, owner="opn", prefix="A", state=0, **overrides):
    """A `Header` row, mirroring the contract suite's helper.

    The five date columns are `blank=True` but neither nullable nor defaulted, so every
    row has to carry them.
    """
    from runsheets.models import Header

    fields = {
        "code": code,
        "title": f"title{code}",
        "prefix": prefix,
        "name": owner,
        "state": state,
        "created": NOW,
        "last_update": NOW,
        "earliest_date": NOW,
        "completion_date": NOW,
        "activation_date": NOW,
        "filenames": {},
    }
    fields.update(overrides)
    return Header.objects.create(**fields)


def make_step(header, previous_id=0, **overrides):
    from runsheets.models import Step

    fields = {
        "header_id": header,
        "previous_id": previous_id,
        "process_category": "cat",
        "process_recipe": "rec",
        "prefix": header.prefix,
        "start": SENTINEL,
        "stop": SENTINEL,
    }
    fields.update(overrides)
    return Step.objects.create(**fields)


def put_json(client, route, body):
    return client.put(API + route, data=json.dumps(body), content_type="application/json")


def post_json(client, route, body):
    return client.post(API + route, data=json.dumps(body), content_type="application/json")


def body_of(response):
    return response.content.decode("utf-8", "replace")


def marker_of(response):
    """`HTML500` for Django's error page, else the exact body."""
    text = body_of(response)
    if response.status_code == 500 and ("Server Error (500)" in text or "<!DOCTYPE" in text):
        return HTML500
    return text


# The nine keys `edit-header` indexes without a guard: a test that wants to reach the
# state machine has to send all of them or it measures the KeyError instead (§12 there).
EDIT_HEADER_BODY = {
    "title": "t",
    "budget_code": "b",
    "description": "<b>d</b>",
    "involved": "i",
    "earliest_date": "2026-03-01T08:00",
    "completion_date": "2026-03-05T16:00",
    "priority": 2,
    "state": 0,
    "filenames": {},
}


def edit_body(header, **overrides):
    return dict(EDIT_HEADER_BODY, id=str(header.id), **overrides)


class ExplodingSerializer:
    """A serializer stand-in that validates and then fails on the way to the database."""

    data: ClassVar[dict] = {}

    def is_valid(self):
        return True

    def save(self):
        raise RuntimeError("simulated database failure")


# --------------------------------------------------------------------------------------
# §1 - allocating `Header.code`.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_create_header_retries_after_losing_the_code_race(resource_users, client_for, monkeypatch):
    """The race that used to answer 500 now answers 200 with the next code (F1).

    The collision is injected where the race produces it: a row claiming the code
    `next_header_code()` just handed out, committed before the view's `INSERT`. That is
    what the second thread's `INSERT` meets, and it is the only version of this test that
    is not a coin toss.
    """
    from runsheets.models import Header
    from runsheets.views import headers as headers_module

    real_serializer = headers_module.HeaderCreationSerializer
    injected = []

    def racing_serializer(*args, **kwargs):
        """A serializer that loses the race at the one place a race can be lost.

        `validate_unique` passes (nobody holds the code yet), then somebody else's row
        lands, then the `INSERT` meets it - which is exactly the interleaving two threads
        produce, and the only point at which the retry can be exercised. Injecting earlier
        (at the `MAX(code)` read, or before `is_valid()`) would be caught by validation and
        never reach the database at all.
        """
        serializer = real_serializer(*args, **kwargs)
        real_save = serializer.save

        def save_after_the_race(**save_kwargs):
            if not injected:
                injected.append(serializer.initial_data["code"])
                make_header(code=serializer.initial_data["code"], owner="opn")
            return real_save(**save_kwargs)

        serializer.save = save_after_the_race
        return serializer

    monkeypatch.setattr(headers_module, "HeaderCreationSerializer", racing_serializer)
    client = client_for(resource_users["user_open"])
    response = put_json(client, "create-header", {"code_copy": 0, "copy_notes": False, "title": "raced", "prefix": "A"})

    assert response.status_code == 200, body_of(response)[:300]
    # The retry re-reads the maximum *after* the rollback, and the injected row rolled
    # back with the lost transaction, so code 1 is free again and gets reused. In a real
    # race the winner's row is committed and the retry takes the next code; what matters
    # is that neither request 500s and no sheet is lost.
    assert body_of(response) == "1"
    assert Header.objects.filter(code=1).count() == 1
    assert Header.objects.filter(title="raced").count() == 1, "the retry wrote nothing"


def test_only_a_code_collision_is_retried():
    """A different unique violation must surface, not be retried into a wrong message."""
    from django.db import IntegrityError

    from runsheets.views import _base

    def with_constraint(name):
        cause = type("UniqueViolation", (Exception,), {})()
        cause.constraint = name
        error = IntegrityError("duplicate key value violates unique constraint")
        error.__cause__ = cause
        return error

    assert _base._is_code_collision(with_constraint("runsheets_header_code_key")) is True
    assert _base._is_code_collision(with_constraint("runsheets_header_pkey")) is False
    # a driver that reports no constraint name: the race is the likelier cause, so retry
    assert _base._is_code_collision(IntegrityError("boom")) is True


@pytest.mark.django_db
def test_create_header_copy_is_one_transaction(resource_users, client_for, monkeypatch):
    """§5/§1: a failure while copying the layout leaves no sheet behind (C3).

    The copy path writes the sheet, then its groups, then its steps. A failure in the
    middle used to commit the sheet with half a layout, and nothing in the app could
    repair it: `delete-header` refuses a sheet with finished steps and the orphan is not
    listed anywhere the user can find.
    """
    from runsheets.models import Group, Header
    from runsheets.views import headers as headers_module

    original = make_header(code=10, owner="opn", state=1, title="original")
    Group.objects.create(header_id=original, label="A", size=5)
    Group.objects.create(header_id=original, label="B", size=7)

    monkeypatch.setattr(headers_module, "GroupSerializer", lambda *a, **k: ExplodingSerializer())
    client = client_for(resource_users["user_open"])
    response = put_json(client, "create-header", {"code_copy": 10, "copy_notes": False, "title": "copy", "prefix": "A"})

    assert response.status_code == 500, body_of(response)[:300]
    assert Header.objects.filter(code=11).count() == 0, "the sheet survived its own failure"
    assert Header.objects.filter(code=10).count() == 1
    assert Group.objects.filter(header_id=original).count() == 2


@pytest.mark.django_db
def test_a_failed_random_batch_leaves_no_sheets_at_all(resource_users, client_for, settings, monkeypatch):
    """§5: the batch is one transaction, so a failure half-way leaves nothing behind.

    Prompt 25 §4 added a refusal for an empty `Step` table BEFORE the batch, so this
    test plants one step to copy: the batch must run far enough to meet the exploding
    `StepSerializer` inside the retried transaction, which is what §5 is about. Before
    prompt 25 it passed by accident - the empty table crashed the batch earlier still.
    """
    from runsheets.models import Header
    from runsheets.views import headers as headers_module

    settings.DEBUG = True
    source = make_header(code=0, owner="opn", state=1)
    make_step(source, previous_id=0)
    monkeypatch.setattr(headers_module, "StepSerializer", lambda *a, **k: ExplodingSerializer())

    client = client_for(resource_users["user_open"], spr=True)
    response = put_json(client, "create-random-headers", 10)

    assert response.status_code == 500, body_of(response)[:300]
    assert Header.objects.exclude(code=0).count() == 0, "a half-written batch was committed"


@pytest.mark.django_db
def test_create_random_headers_starts_every_sheet_active(resource_users, client_for, settings):
    """§2: the batch is for the scheduler, so it writes `HeaderState.ACTIVE`, not `1`."""
    from runsheets.enums import HeaderState
    from runsheets.models import Header

    settings.DEBUG = True
    # the batch copies existing steps, so it needs one to copy: see the defect pin below
    make_step(make_header(code=0, owner="opn", state=1), previous_id=0)
    client = client_for(resource_users["user_open"], spr=True)
    response = put_json(client, "create-random-headers", 3)

    assert response.status_code == 200, body_of(response)[:300]
    codes = sorted(header.code for header in Header.objects.exclude(code=0))
    assert codes == [1, 2, 3], codes
    assert set(Header.objects.exclude(code=0).values_list("state", flat=True)) == {int(HeaderState.ACTIVE)}
    # the scheduler's own read of the table agrees with what the batch wrote
    assert Header.objects.filter(state=HeaderState.ACTIVE).count() == 4


@pytest.mark.django_db
@override_settings(DEBUG=True)
def test_create_random_headers_refuses_when_there_are_no_steps_to_copy(resource_users, client_for):
    """Prompt 25 §4 fixed the HTML-500 crash prompt 12 pinned here.

    The batch used to run `random.randint(0, len(steps)-1)` on an empty `Step` table:
    `randint(0, -1)` -> `ValueError: empty range` -> Django's HTML 500, and only 52 of
    53 calls crashed, which is what an "intermittent bug" report looks like. The route
    now refuses BEFORE the first header is written: **400** `{"detail": ...}` via
    `ParseError`. The frozen contract does not move - the route is superuser- and
    `DEBUG`-gated, so the cells an external client can observe are still the 403s and
    the 500 `Not in debug mode!` pinned at tests/test_runsheets_contract.py:418 - and
    the decision is recorded in docs/api/runsheets.md §3.1 and docs/ledger.md §5.10.
    """
    from runsheets.models import Header

    client = client_for(resource_users["user_open"], spr=True)
    response = put_json(client, "create-random-headers", 3)

    assert (response.status_code, body_of(response)) == (400, NO_STEPS_BODY)
    assert Header.objects.count() == 0, "the refusal wrote headers anyway"


@pytest.mark.django_db
@override_settings(DEBUG=True)
def test_create_random_headers_succeeds_with_exactly_one_step_to_copy(resource_users, client_for, monkeypatch):
    """Prompt 25 §4, the other side of the refusal: one step is enough, the feature still runs.

    `random.randint(0, len(steps)-1)` was already legal with exactly one row -
    `randint(0, 0)` - so the batch must copy that step, not refuse. The module's
    `random` is seeded to make the copy count deterministic (unseeded, a sheet can
    legitimately draw zero steps); the assertions hold for this seed by construction.
    """
    import random

    from runsheets.models import Header, Step
    from runsheets.views import headers as headers_module

    source = make_header(code=0, owner="opn", state=1)
    make_step(source, previous_id=0)
    monkeypatch.setattr(headers_module, "random", random.Random(20261218))

    client = client_for(resource_users["user_open"], spr=True)
    response = put_json(client, "create-random-headers", 3)

    assert response.status_code == 200, body_of(response)[:300]
    codes = sorted(header.code for header in Header.objects.exclude(code=0))
    assert codes == [1, 2, 3], codes
    # the source sheet keeps exactly its own step; nothing was copied onto it
    assert Step.objects.filter(header_id=source).count() == 1
    copies = Step.objects.exclude(header_id=source)
    assert copies.count() >= 1, "the batch ran but copied no steps from a non-empty table"
    new_header_ids = set(Header.objects.exclude(code=0).values_list("id", flat=True))
    assert set(copies.values_list("header_id", flat=True)) <= new_header_ids


# --------------------------------------------------------------------------------------
# §2 - `Header.state`: the domain, the table, and the two refusals.
# --------------------------------------------------------------------------------------


def test_the_state_domain_and_the_transition_table_are_pinned():
    """The table in `docs/runsheet-states.md` is this table, and vice versa."""
    from runsheets.enums import HeaderState, LEGAL_TRANSITIONS, STATE_DOMAIN, state_is_known, transition_is_legal

    assert [int(state) for state in HeaderState] == [0, 1, 2]
    assert frozenset({0, 1, 2}) == STATE_DOMAIN
    assert {
        HeaderState.DRAFT: frozenset({0, 1, 2}),
        HeaderState.ACTIVE: frozenset({1, 2}),
        HeaderState.CLOSED: frozenset({2}),
    } == LEGAL_TRANSITIONS
    # reflexive on purpose: `edit-header` sends the whole sheet, so re-sending the stored
    # state is an ordinary edit and must keep answering 200 (contract §12)
    for state in HeaderState:
        assert transition_is_legal(state, state) is True
    assert transition_is_legal(HeaderState.DRAFT, HeaderState.ACTIVE) is True
    assert transition_is_legal(HeaderState.DRAFT, HeaderState.CLOSED) is True
    assert transition_is_legal(HeaderState.ACTIVE, HeaderState.CLOSED) is True
    assert transition_is_legal(HeaderState.ACTIVE, HeaderState.DRAFT) is False
    assert transition_is_legal(HeaderState.CLOSED, HeaderState.ACTIVE) is False
    # a legacy row holding a state nobody named is refused rather than guessed at
    assert transition_is_legal(7, HeaderState.DRAFT) is False
    assert state_is_known(7) is False
    assert state_is_known("1") is True
    assert state_is_known(None) is False


@pytest.mark.django_db
def test_edit_header_refuses_a_state_the_app_has_no_name_for(resource_users, client_for):
    """`state: 5` used to be stored: `PositiveSmallIntegerField` allows 32767 values.

    Nothing reads 5 as anything but "not ACTIVE", so the sheet silently left the list and
    the scheduler at once. The column still accepts it; the route does not.
    """

    header = make_header(code=90, owner="opn", state=0)
    client = client_for(resource_users["user_open"])

    response = post_json(client, "edit-header", edit_body(header, state=5))

    assert (response.status_code, body_of(response)) == (400, UNKNOWN_STATE_BODY)
    header.refresh_from_db()
    assert header.state == 0, "the refused write reached the database"


@pytest.mark.django_db
@pytest.mark.parametrize("from_state,to_state", [(1, 0), (2, 0), (2, 1)])
def test_edit_header_refuses_forbidden_transitions(resource_users, client_for, from_state, to_state):
    """`ACTIVE -> DRAFT` resurrects a sheet the scheduler has read; `CLOSED -> *` does too."""

    header = make_header(code=91, owner="opn", state=from_state)
    client = client_for(resource_users["user_open"])

    response = post_json(client, "edit-header", edit_body(header, state=to_state))

    assert (response.status_code, body_of(response)) == (400, BAD_TRANSITION_BODY)
    header.refresh_from_db()
    assert header.state == from_state


@pytest.mark.django_db
@pytest.mark.parametrize("from_state,to_state", [(0, 1), (0, 2), (1, 1), (1, 2)])
def test_edit_header_still_answers_200_for_every_legal_transition(resource_users, client_for, from_state, to_state):
    """The refusals are new behaviour for calls that corrupted state, never for legal ones."""
    header = make_header(code=92, owner="opn", state=from_state)
    client = client_for(resource_users["user_open"])

    response = post_json(client, "edit-header", edit_body(header, state=to_state))

    assert response.status_code == 200, body_of(response)[:300]
    header.refresh_from_db()
    assert header.state == to_state


@pytest.mark.django_db
def test_the_draft_guards_name_the_same_state_the_scheduler_filters_on(resource_users, client_for):
    """§2: one enum, read by both ends - `edit-header` writes it, the layout routes gate on it."""
    from runsheets.enums import HeaderState

    header = make_header(code=93, owner="opn", state=0)
    client = client_for(resource_users["user_open"])
    body = {"header_id": str(header.id), "label": "n", "size": 1}

    assert post_json(client, "add-group", body).status_code == 200

    post_json(client, "edit-header", edit_body(header, state=HeaderState.ACTIVE))
    refused = post_json(client, "add-group", body)

    assert (refused.status_code, body_of(refused)) == (400, DRAFT_BODY)


# --------------------------------------------------------------------------------------
# §3.3 - the source of a copy, and the prefixes a copy carries.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_copying_from_a_prefix_the_caller_may_not_read_is_refused(resource_users, client_for):
    """`code_copy` was a read of any sheet in the database (prompt 12 §3.3).

    The destination check is unchanged; the source now has to clear the same list. A
    caller whose claim allows A and C may not copy a sheet that lives in B.
    """
    from runsheets.models import Header

    source = make_header(code=30, owner="opn", prefix="B", state=1)
    client = client_for(resource_users["user_open"], res=True, acc=0b101)  # A and C

    response = put_json(
        client, "create-header", {"code_copy": 30, "copy_notes": False, "title": "exfil", "prefix": "C"}
    )

    assert (response.status_code, body_of(response)) == (403, PREFIX_BODY)
    assert Header.objects.filter(code=31).count() == 0, "the refused copy was made anyway"
    assert source.title == "title30"


@pytest.mark.django_db
def test_a_copy_carries_the_destination_prefix_not_the_source_one(resource_users, client_for):
    """C12's sibling: a sheet whose groups and steps disagreed with its own prefix."""
    from runsheets.models import Group, Header, Step

    source = make_header(code=40, owner="opn", prefix="A", state=1)
    Group.objects.create(header_id=source, label="A", size=5, prefix="A")
    make_step(source, previous_id=0)
    client = client_for(resource_users["user_open"], res=True, acc=0b111)  # A, B and C

    response = put_json(
        client, "create-header", {"code_copy": 40, "copy_notes": False, "title": "relabelled", "prefix": "C"}
    )

    assert response.status_code == 200, body_of(response)[:300]
    copy = Header.objects.get(code=41)
    assert copy.prefix == "C"
    # every row the copy made agrees with the sheet it belongs to
    assert set(Group.objects.filter(header_id=copy).values_list("prefix", flat=True)) == {"C"}
    assert set(Step.objects.filter(header_id=copy).values_list("prefix", flat=True)) == {"C"}


@pytest.mark.django_db
def test_reassign_cannot_be_used_to_launder_a_prefix(resource_users, client_for):
    """§3.4 verdict: handing a sheet to a user without its prefix is refused, not laundered.

    The new owner's `restrict_access`/`runsheet_access` are read from their row, so the
    sheet's prefix cannot be escaped by re-assignment. Behaviour kept; pinned because
    prompt 12 asked for the verdict in writing.
    """

    header = make_header(code=50, owner="opn", prefix="A", state=1)
    client = client_for(resource_users["user_open"])

    response = post_json(client, "reassign-header", {"header_id": str(header.id), "to_user": "ub"})

    assert (response.status_code, body_of(response)) == (403, PREFIX_BODY)
    header.refresh_from_db()
    assert header.name == "opn", "the refused re-assignment moved the sheet anyway"


# --------------------------------------------------------------------------------------
# §4 - groups: ordering, atomicity, and the delete-group bitmask verdict.
# --------------------------------------------------------------------------------------


def test_group_ordering_is_declared_on_the_model_and_is_the_primary_key():
    """§4.2: `Group.id` is the bit position of `Step.selected_groups`, so it is a contract."""
    from runsheets.models import Group

    assert Group._meta.ordering == ("id",)
    assert Group._meta.get_field("id").primary_key is True


@pytest.mark.django_db
def test_group_ordering_survives_a_query_that_does_not_ask_for_it(resource_users):
    """The three `order_by('id')` call sites are no longer the only thing holding it up."""
    from runsheets.models import Group

    header = make_header(code=60, owner="opn", state=0)
    made = [Group.objects.create(header_id=header, label=label, size=1) for label in ("A", "B", "C", "D")]
    Group.objects.filter(id=made[1].id).delete()
    fifth = Group.objects.create(header_id=header, label="E", size=1)

    ids = [group.id for group in Group.objects.filter(header_id=header)]
    assert ids == sorted(ids)
    assert ids == [made[0].id, made[2].id, made[3].id, fifth.id]


@pytest.mark.django_db
def test_edit_groups_rolls_the_whole_body_back(resource_users, client_for):
    """§4.4: group N of N+1 failing used to leave the earlier ones renamed (F7)."""
    from runsheets.models import Group

    header = make_header(code=70, owner="opn", state=0)
    first = Group.objects.create(header_id=header, label="A", size=1)
    second = Group.objects.create(header_id=header, label="B", size=1)
    client = client_for(resource_users["user_open"])

    # `size` is a PositiveSmallIntegerField: 99999 fails validation on the second group
    response = put_json(
        client,
        "edit-groups",
        [
            {"id": first.id, "header_id": str(header.id), "label": "renamed", "size": 2},
            {"id": second.id, "header_id": str(header.id), "label": "renamed", "size": 99999},
        ],
    )

    assert response.status_code == 500, body_of(response)[:300]
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.label, first.size) == ("A", 1), "the first group was committed anyway"
    assert (second.label, second.size) == ("B", 1)


@pytest.mark.django_db
def test_delete_group_clears_the_selection_bit_of_every_unfinished_step(resource_users, client_for):
    """§4.5 verdict: no step is left pointing at a deleted group's bit.

    `selection_method` goes to 0 with `selected_groups`, and only unfinished steps are
    touched - a finished step keeps the record of what it ran.
    """
    from runsheets.models import Group

    header = make_header(code=80, owner="opn", state=0)
    group = Group.objects.create(header_id=header, label="A", size=1)
    # bit 0 is group 'A'; both steps select it
    open_step = make_step(header, previous_id=0, selection_method=1, selected_groups=0b001)
    finished = make_step(
        header,
        previous_id=1,
        selection_method=1,
        selected_groups=0b001,
        operator_start="opn",
        operator_stop="opn",
        start=datetime(2026, 1, 5, 9, 0, tzinfo=UTC),
        stop=datetime(2026, 1, 5, 10, 0, tzinfo=UTC),
    )
    client = client_for(resource_users["user_open"])

    response = post_json(client, "delete-group", group.id)

    assert response.status_code == 200, body_of(response)[:300]
    assert Group.objects.filter(header_id=header).count() == 0
    open_step.refresh_from_db()
    finished.refresh_from_db()
    assert (open_step.selection_method, open_step.selected_groups) == (0, 0)
    assert (finished.selection_method, finished.selected_groups) == (1, 0b001)


# --------------------------------------------------------------------------------------
# §5 - the delete cascade and its query count.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.django_db
@pytest.mark.parametrize("groups,steps", [(5, 20), (2, 5)])
def test_delete_header_cost_does_not_grow_with_the_sheet(resource_users, client_for, groups, steps):
    """§5, measured: the cascade is constant-cost, and the scheduler's rows go with it.

    The same measurement at two shapes (26 rows and 8 rows) is the point: a per-row query
    would show up as a difference, and the two counts come out equal. The bound is the
    measured one plus room for Django's own bookkeeping, not a guess.
    """
    from django.test.utils import CaptureQueriesContext

    from scheduling.models import SchedulingPriorityItem, WaitItem
    from runsheets.models import Group, Header, Step

    header = make_header(code=100, owner="opn", state=1)
    for index in range(groups):
        Group.objects.create(header_id=header, label=chr(65 + index), size=1)
    sheet_steps = [make_step(header, previous_id=index) for index in range(steps)]
    WaitItem.objects.create(step_id=sheet_steps[0])
    SchedulingPriorityItem.objects.create(header_id=header, order=0)

    client = client_for(resource_users["user_open"])
    with CaptureQueriesContext(connection) as queries:
        response = post_json(client, "delete-header", {"header_id": str(header.id)})

    assert response.status_code == 200, body_of(response)[:300]
    assert Header.objects.count() == 0
    assert Group.objects.count() == 0 and Step.objects.count() == 0
    assert WaitItem.objects.count() == 0, "the scheduler's item outlived its step"
    assert SchedulingPriorityItem.objects.count() == 0
    assert len(queries) <= 12, f"{len(queries)} queries for one sheet deletion"
    QUERIES_PER_SHAPE[(groups, steps)] = len(queries)


QUERIES_PER_SHAPE = {}


def test_the_two_shapes_cost_the_same_number_of_queries():
    """Constant cost, stated as a fact rather than implied by a bound."""
    assert QUERIES_PER_SHAPE == {(5, 20): 10, (2, 5): 10}, QUERIES_PER_SHAPE


# --------------------------------------------------------------------------------------
# §6 - the narrowed `except:` families.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_anonymous_wall_survives_the_narrowed_except(resource_users, settings):
    """§6: narrowing `except:` must not move the 401 - all three paths it still catches."""
    import jwt
    from datetime import timedelta

    from django.test import Client

    make_header(code=110, owner="opn", state=0)
    list_body = {
        "page_number": 1,
        "page_size": 10,
        "search": "",
        "filter_state": False,
        "filter_age": False,
        "filter_user": False,
    }

    def call(headers, route="create-header", body=None):
        client = Client(headers=headers, raise_request_exception=False)
        return put_json(client, route, body or {"code_copy": 0, "copy_notes": False, "title": "t", "prefix": "A"})

    # no cookie at all: `check_authentication` re-raises bare -> RuntimeError
    response = call({})
    assert (response.status_code, body_of(response)) == (401, AUTH_FAILED_BODY)

    # a cookie that is not a token at all: PyJWTError
    response = call({"Cookie": f"{settings.HTTP_ONLY_COOKIE}=not-a-token"}, route="get-headers", body=list_body)
    assert (response.status_code, body_of(response)) == (401, AUTH_FAILED_BODY)

    # an expired one: ExpiredSignatureError, a PyJWTError subclass
    expired = jwt.encode(
        {
            "id": str(resource_users["user_open"].id),
            "tag": "opn",
            "exp": (datetime.now(UTC) - timedelta(hours=1)).timestamp(),
            "stf": False,
            "spr": False,
            "res": False,
            "acc": 0,
        },
        settings.SECRET_KEY,
        algorithm="HS256",
    )
    response = call({"Cookie": f"{settings.HTTP_ONLY_COOKIE}=" + expired})
    assert (response.status_code, body_of(response)) == (401, AUTH_FAILED_BODY)


# --------------------------------------------------------------------------------------
# §7 of the prompt: prefix filtering per user, the prefix-change escape, 200-row ordering.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_get_headers_filters_by_prefix_for_each_of_the_three_users(resource_users, client_for):
    """The prompt-08 fixture users, read through the one `get_prefix_list` in `shared`."""
    for code, prefix in ((1, "A"), (2, "B"), (3, "C")):
        make_header(code=code, owner="opn", prefix=prefix)
    list_body = {
        "page_number": 1,
        "page_size": 10,
        "search": "",
        "filter_state": False,
        "filter_age": False,
        "filter_user": False,
    }

    def codes_of(user, **claims):
        response = put_json(client_for(user, **claims), "get-headers", list_body)
        assert response.status_code == 200, body_of(response)[:300]
        return sorted(row["code"] for row in json.loads(body_of(response))["data"])

    # `res` false in the row and in the claims: no restriction, sees everything
    assert codes_of(resource_users["user_open"]) == [1, 2, 3]
    # restricted to bit 0 -> prefix 'A' only
    assert codes_of(resource_users["user_a"], res=True, acc=0b001) == [1]
    # restricted to bit 1 -> prefix 'B' only
    assert codes_of(resource_users["user_b"], res=True, acc=0b010) == [2]
    # and a claim the row does not carry is still honoured, because the guard reads claims
    assert codes_of(resource_users["user_a"], res=True, acc=0b101) == [1, 3]


@pytest.mark.django_db
def test_edit_header_cannot_change_the_prefix_of_a_sheet(resource_users, client_for):
    """§9 question 1, the second half: `prefix` is not one of the nine editable keys.

    So a sheet cannot be walked into a prefix its owner may not use, and a caller whose
    claim has lost a prefix cannot edit the sheet at all (the guard is on the *stored*
    prefix, not on anything the body claims).
    """
    from runsheets.models import Header

    header = make_header(code=120, owner="opn", prefix="A", state=0)
    client = client_for(resource_users["user_open"])

    response = post_json(client, "edit-header", dict(edit_body(header), prefix="C"))

    assert response.status_code == 200, body_of(response)[:300]
    header.refresh_from_db()
    assert header.prefix == "A", "the prefix followed the body"
    assert json.loads(body_of(response))["prefix"] == "A"

    # and the guard refuses a sheet whose stored prefix the caller may not read
    restricted = client_for(resource_users["user_open"], res=True, acc=0b010)  # B only
    refused = post_json(restricted, "edit-header", edit_body(header))
    assert (refused.status_code, body_of(refused)) == (403, PREFIX_BODY)

    # `update-header` writes `last_update` and nothing else, so it cannot move the prefix
    assert put_json(client, "update-header", str(header.id)).status_code == 200
    header.refresh_from_db()
    assert header.prefix == "A" and Header.objects.get(id=header.id).prefix == "A"


@pytest.mark.django_db
def test_group_ordering_is_stable_over_200_rows(resource_users, client_for):
    """§7: the ordering the bitmask depends on, at a size where an accident shows up.

    200 rows is past the route's 52-group cap, so the rows are made directly on the model -
    the cap is a view rule, and the ordering rule is a model rule.
    """
    from runsheets.models import Group

    header = make_header(code=130, owner="opn", state=0)
    made = [Group.objects.create(header_id=header, label=f"{index:03d}", size=1) for index in range(200)]

    # a query that does not ask for an order still gets one
    assert [group.id for group in Group.objects.filter(header_id=header)] == [group.id for group in made]
    # and so does the response the editor is built on
    response = put_json(
        client_for(resource_users["user_open"]),
        "edit-groups",
        [{"id": group.id, "header_id": str(header.id), "label": "x"} for group in made[:52]],
    )
    assert response.status_code == 200, body_of(response)[:300]
    # `GroupSerializer` answers `id` as an int (unlike `header_id`, which is a UUID string)
    ids = [row["id"] for row in json.loads(body_of(response))]
    assert ids == [group.id for group in made], "the response reordered the groups"
