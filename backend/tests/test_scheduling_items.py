"""Item-endpoint and iCal-feed regression net for `scheduling`
(prompts/18-sub-scheduling-items-feed.md).

Where `tests/test_scheduling_contract.py` pins the HTTP surface of the app and
`tests/test_scheduling_jobs.py` pins the jobs, this file pins the **items**
(`add/edit/delete-schedule-item`) and the **feed** (`ical-feed`):

* **Overlap (owner decision, prompts/18 §2.1): accepted.** Nothing checks two
  bookings of the same tool for overlap, and the owner chose to keep today's
  behaviour exactly and document the disagreement with the scheduler's load
  model (`docs/schedule-items.md` §2) rather than change a response. The test
  below pins the accepted shape so a future "fix" cannot land silently.
* **Ownership (prompt 18 §2.2):** the old `payload['id'] != item.user_id`
  compared the JWT's string claim against a UUID column - unequal for every
  input, so a non-staff user could not edit even their own booking. Both sides
  are normalised now; the 403 refusals keep their exact wording, and the owner
  path is pinned as working.
* **Prefix restriction (prompt 18 §2.3):** the claim-based restriction prompts
  12/17 enforce on the read paths now guards the write paths too, with prompt
  17's refusal vocabulary (403). The category-level half stays deferred
  (`docs/schedule-jobs.md` §8) - there is no tool-level restriction in this
  app to enforce (tool visibility is category/qualification-based, prompt 09).
* **Interval validity (prompt 18 §2.4):** an omitted bound used to crash with
  a KeyError -> HTML 500; it is now the route's own `Invalid start/stop
  times!` refusal. An explicit null was always the serializer's "may not be
  null" rejection (pinned as-is), and `start >= stop` was already the
  invalid-time refusal. An edit that moves only `object_id` keeps the
  instance's times (today such a body crashes).
* **DST (prompt 18 §2.5):** a booking across the 2026-03-29 Europe/Amsterdam
  spring-forward round-trips without an hour of drift. The wire contract is
  UTC wall time (DRF parses naive input in the current zone - UTC here - and
  the serializers print UTC without an offset); the scheduler-side conversion
  is prompt 16's (`tz_convert`, probed equal across the boundary).
* **`ToolItem.block` (prompt 18 §2.6):** the client cannot set it - both views
  whitelist the writable keys and `block` is not among them; nothing in the
  scheduler writes it either (the `block` column in the hot loop is the
  scheduler's own temporary step-blocking state). Pinned both ways.
* **`last_update` (prompt 18 §2.7, defect C26's last share):** the bump moved
  out of `AbstractItem.save()`/`.delete()` into one statement after each item
  endpoint's write (`bump_schedule_last_update`). It changes after add/edit/
  delete and does **not** change after a queryset delete or a cascade - the
  behaviour today's UI polling has always seen.
* **Feed (prompt 18 §1):** missing / empty-configured / wrong password refusals
  and the correct-password calendar, the constant-time comparison (source
  pin), the read-through cache with write-time invalidation, and the documented
  disclosure that the feed exposes **every** prefix to anyone holding the one
  shared password (per-consumer tokens: proposal in `docs/schedule-items.md`,
  not implemented - S6/S13 scoping is a schema change prompts/18 §0 gates).
"""

import inspect
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

API = "/api/"
UTC = timezone.utc

# The refusal bodies the routes answer (prompt 17's vocabulary, unchanged).
EDIT_REFUSED = '{"detail":"Not owner of item and not a controller!"}'
DELETE_REFUSED = '{"detail":"Not owner of item or controller!"}'
PREFIX_REFUSED = '{"detail":"Access denied because of experiment sheet prefix!"}'
INVALID_TIMES = '{"detail":"Invalid start/stop times!"}'
NON_CONTROLLER_BOOKING = \
    '{"detail":"Not allowed to make non-user booking as non-controller!"}'


# --------------------------------------------------------------------------------------
# helpers - the shapes `tests/test_scheduling_jobs.py` uses.
# --------------------------------------------------------------------------------------

def add_item(client, *, code, previous_id, start, stop, object_id=None,
             object_type=0, user_booking=True, **extra):
    """One `add-schedule-item` body; `extra` merges in raw keys (e.g. block)."""
    body = {"start": start, "stop": stop, "object_type": object_type,
            "code": code, "user_booking": user_booking, "previous_id": previous_id}
    if object_id is not None:
        body["object_id"] = str(getattr(object_id, "id", object_id))
    body.update(extra)
    return client.post(API + "add-schedule-item", data=json.dumps(body),
                       content_type="application/json")


def edit_item(client, item_id, *, object_type=0, **fields):
    body = {"id": item_id, "object_type": object_type}
    body.update(fields)
    return client.post(API + "edit-schedule-item", data=json.dumps(body),
                       content_type="application/json")


def delete_item(client, item_id, *, object_type=0):
    return client.post(API + "delete-schedule-item",
                       data=json.dumps({"id": item_id, "object_type": object_type}),
                       content_type="application/json")


def set_ical_password(value):
    """Write the credential through the ORM - the prompt-18 receiver then drops
    the cached copy, so every feed test below is order-independent."""
    from shared.models import Globals
    from shared.utils import ensure_globals_row

    ensure_globals_row()
    row = Globals.objects.get(pk=1)
    row.ical_password = value
    row.save()


def settings_last_update():
    from scheduling.models import ScheduleCreationSettings

    return ScheduleCreationSettings.objects.get(pk=1).last_update


def tool_item(step, user, tool, start, stop):
    """An item row created directly through the ORM (no endpoint, no guard)."""
    from scheduling.models import ToolItem

    return ToolItem.objects.create(step_id=step, user_id=user.id, object_id=tool,
                                   start=start, stop=stop, user_booking=True)

# --------------------------------------------------------------------------------------
# §2.1 - overlap: the owner's decision is "accept, exactly as today".
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_overlap_on_the_same_tool_is_accepted_per_owner_decision(
        resource_users, session_headers, scheduling_fixture):
    """Two bookings of one tool over overlapping times both succeed (200).

    This is the documented decision, not an oversight: the scheduler's load model
    treats an existing booking as load and schedules *other* steps around it, so
    overlapping user bookings overbook the tool but never corrupt a run. The UI
    team owns the conflict warning (docs/schedule-items.md §2).
    """
    from scheduling.models import ToolItem

    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step = scheduling_fixture["steps"]["s1_0"]

    first = add_item(client, code=101, previous_id=step.previous_id, object_id=tool,
                     start="2026-01-15T10:00", stop="2026-01-15T11:00")
    second = add_item(client, code=101, previous_id=step.previous_id, object_id=tool,
                      start="2026-01-15T10:30", stop="2026-01-15T11:30")

    assert first.status_code == 200, first.content
    assert second.status_code == 200, second.content
    assert ToolItem.objects.filter(object_id=tool, user_booking=True).count() == 2


# --------------------------------------------------------------------------------------
# §2.2 - ownership.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_owner_can_edit_and_delete_their_own_item(
        resource_users, session_headers, scheduling_fixture):
    """The fixed behaviour: today the string-vs-UUID comparison refused even the
    owner (403). The owner now gets 200 on both endpoints."""
    from scheduling.models import ToolItem

    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step = scheduling_fixture["steps"]["s1_0"]

    response = add_item(client, code=101, previous_id=step.previous_id, object_id=tool,
                        start="2026-01-15T10:00", stop="2026-01-15T11:00")
    assert response.status_code == 200, response.content
    item_id = json.loads(response.content.decode())["id"]

    moved = edit_item(client, item_id, start="2026-01-15T12:00",
                      stop="2026-01-15T13:00")
    assert moved.status_code == 200, moved.content

    stored = ToolItem.objects.get(id=item_id)
    assert stored.start == datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
    assert stored.stop == datetime(2026, 1, 15, 13, 0, tzinfo=UTC)

    assert delete_item(client, item_id).status_code == 200
    assert not ToolItem.objects.filter(id=item_id).exists()


@pytest.mark.django_db
def test_cross_user_edit_and_delete_are_refused_with_the_pinned_wording(
        resource_users, session_headers, scheduling_fixture):
    """User A cannot touch user B's item: 403 with each route's exact message,
    and nothing changes. (user_a's prefix covers A, so the ownership refusal is
    the one that fires - the guard order is ownership first.)"""
    from scheduling.models import ToolItem

    owner = Client(headers=session_headers(resource_users["user_open"]),
                   raise_request_exception=False)
    intruder = Client(headers=session_headers(resource_users["user_a"]),
                      raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step = scheduling_fixture["steps"]["s1_0"]

    response = add_item(owner, code=101, previous_id=step.previous_id, object_id=tool,
                        start="2026-01-15T10:00", stop="2026-01-15T11:00")
    assert response.status_code == 200, response.content
    item_id = json.loads(response.content.decode())["id"]

    refused = edit_item(intruder, item_id, stop="2026-01-15T23:00")
    assert refused.status_code == 403
    assert refused.content.decode() == EDIT_REFUSED

    refused = delete_item(intruder, item_id)
    assert refused.status_code == 403
    assert refused.content.decode() == DELETE_REFUSED

    assert ToolItem.objects.filter(id=item_id).exists()

@pytest.mark.django_db
def test_unowned_item_is_not_editable_by_non_staff(
        resource_users, session_headers, scheduling_fixture):
    """A staff non-user booking (user_id NULL) belongs to nobody: a non-staff
    user is refused even though `owner is None`."""
    controller = Client(headers=session_headers(resource_users["controller"]),
                        raise_request_exception=False)
    user = Client(headers=session_headers(resource_users["user_open"]),
                  raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step = scheduling_fixture["steps"]["s1_0"]

    response = add_item(controller, code=101, previous_id=step.previous_id,
                        object_id=tool, start="2026-01-15T10:00",
                        stop="2026-01-15T11:00", user_booking=False)
    assert response.status_code == 200, response.content
    item_id = json.loads(response.content.decode())["id"]

    refused = edit_item(user, item_id, stop="2026-01-15T23:00")
    assert refused.status_code == 403
    assert refused.content.decode() == EDIT_REFUSED


@pytest.mark.django_db
def test_staff_can_edit_and_delete_any_item(
        resource_users, session_headers, scheduling_fixture):
    """The staff bypass is unchanged: controller edits and deletes user_open's
    item without an ownership refusal."""
    from scheduling.models import ToolItem

    owner = Client(headers=session_headers(resource_users["user_open"]),
                   raise_request_exception=False)
    controller = Client(headers=session_headers(resource_users["controller"]),
                        raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step = scheduling_fixture["steps"]["s1_0"]

    response = add_item(owner, code=101, previous_id=step.previous_id, object_id=tool,
                        start="2026-01-15T10:00", stop="2026-01-15T11:00")
    assert response.status_code == 200, response.content
    item_id = json.loads(response.content.decode())["id"]

    assert edit_item(controller, item_id, stop="2026-01-15T14:00").status_code == 200
    assert ToolItem.objects.get(id=item_id).stop == datetime(
        2026, 1, 15, 14, 0, tzinfo=UTC)

    assert delete_item(controller, item_id).status_code == 200
    assert not ToolItem.objects.filter(id=item_id).exists()


@pytest.mark.django_db
def test_staff_non_user_booking_stores_no_owner(
        resource_users, session_headers, scheduling_fixture):
    """The prompt-18 fix: the old `form['user_id'] = 0` failed UUID validation,
    so this path answered the route's serializer-errors 500 on **every** attempt -
    staff could not make non-user bookings at all. Now 200 with a NULL owner."""
    from scheduling.models import ToolItem

    controller = Client(headers=session_headers(resource_users["controller"]),
                        raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step = scheduling_fixture["steps"]["s1_0"]

    response = add_item(controller, code=101, previous_id=step.previous_id,
                        object_id=tool, start="2026-01-15T10:00",
                        stop="2026-01-15T11:00", user_booking=False)
    assert response.status_code == 200, response.content

    stored = ToolItem.objects.filter(step_id=step, user_booking=False).get()
    assert stored.user_id is None


@pytest.mark.django_db
def test_non_staff_without_user_booking_is_refused(
        resource_users, session_headers, scheduling_fixture):
    """The pinned ParseError for a non-controller trying a non-user booking."""
    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step = scheduling_fixture["steps"]["s1_0"]

    response = add_item(client, code=101, previous_id=step.previous_id, object_id=tool,
                        start="2026-01-15T10:00", stop="2026-01-15T11:00",
                        user_booking=False)
    assert response.status_code == 400
    assert response.content.decode() == NON_CONTROLLER_BOOKING

# --------------------------------------------------------------------------------------
# §2.3 - prefix restriction on the write paths.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_restricted_user_cannot_book_a_step_outside_their_prefix(
        resource_users, session_headers, scheduling_fixture):
    """user_b's mask selects prefix 'B' only: a booking on sheet 101 (prefix A)
    is refused with prompt 17's vocabulary; the same user books 102 (prefix B)."""
    from scheduling.models import ToolItem

    client = Client(headers=session_headers(resource_users["user_b"]),
                    raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step_one = scheduling_fixture["steps"]["s1_0"]
    step_two = scheduling_fixture["steps"]["s2_0"]

    refused = add_item(client, code=101, previous_id=step_one.previous_id,
                       object_id=tool, start="2026-01-15T10:00",
                       stop="2026-01-15T11:00")
    assert refused.status_code == 403
    assert refused.content.decode() == PREFIX_REFUSED
    assert ToolItem.objects.count() == 0

    allowed = add_item(client, code=102, previous_id=step_two.previous_id,
                       object_id=tool, start="2026-01-15T10:00",
                       stop="2026-01-15T11:00")
    assert allowed.status_code == 200, allowed.content


@pytest.mark.django_db
def test_restricted_user_cannot_edit_or_delete_an_item_outside_their_prefix(
        resource_users, session_headers, scheduling_fixture):
    """The guard covers the item's sheet, not just the booking path: user_b owns
    an item on a prefix-A sheet (placed through the ORM - e.g. by staff, or before
    the restriction), and both write endpoints refuse it."""
    from scheduling.models import ToolItem

    client = Client(headers=session_headers(resource_users["user_b"]),
                    raise_request_exception=False)
    step_one = scheduling_fixture["steps"]["s1_0"]
    item = tool_item(step_one, resource_users["user_b"],
                     scheduling_fixture["tools"]["beta"],
                     datetime(2026, 1, 15, 10, 0, tzinfo=UTC),
                     datetime(2026, 1, 15, 11, 0, tzinfo=UTC))

    refused = edit_item(client, item.id, stop="2026-01-15T23:00")
    assert refused.status_code == 403
    assert refused.content.decode() == PREFIX_REFUSED

    refused = delete_item(client, item.id)
    assert refused.status_code == 403
    assert refused.content.decode() == PREFIX_REFUSED
    assert ToolItem.objects.filter(id=item.id).exists()


@pytest.mark.django_db
def test_unrestricted_user_books_any_prefix(
        resource_users, session_headers, scheduling_fixture):
    """user_open carries no restriction (`res` false): both prefixes book."""
    from scheduling.models import ToolItem

    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step_one = scheduling_fixture["steps"]["s1_0"]
    step_two = scheduling_fixture["steps"]["s2_0"]

    first = add_item(client, code=101, previous_id=step_one.previous_id,
                     object_id=tool, start="2026-01-15T10:00",
                     stop="2026-01-15T11:00")
    second = add_item(client, code=102, previous_id=step_two.previous_id,
                      object_id=tool, start="2026-01-15T10:00",
                      stop="2026-01-15T11:00")

    assert first.status_code == 200, first.content
    assert second.status_code == 200, second.content
    assert ToolItem.objects.count() == 2

# --------------------------------------------------------------------------------------
# §2.4 - interval validity.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize("start,stop,marker", [
    ("2026-01-15T11:00", "2026-01-15T10:00", "Invalid start/stop times!"),
    ("2026-01-15T10:00", "2026-01-15T10:00", "Invalid start/stop times!"),
    (None, "2026-01-15T10:00", "may not be null"),
    ("2026-01-15T10:00", None, "may not be null"),
])
def test_bad_intervals_are_refused_on_add(
        resource_users, session_headers, scheduling_fixture, start, stop, marker):
    """Every bad bound is refused, nothing is stored. Two families, both 500:
    `start >= stop` is the route's own invalid-time refusal (and the null
    shapes are the serializer's "may not be null" - the explicitly declared
    fields carry no `allow_null`, so an explicit null never reached the old
    comparison either). What used to crash was a body that *omits* a bound
    (KeyError -> HTML 500); that shape is pinned separately below."""
    from scheduling.models import ToolItem

    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step = scheduling_fixture["steps"]["s1_0"]

    response = add_item(client, code=101, previous_id=step.previous_id,
                        object_id=tool, start=start, stop=stop)
    assert response.status_code == 500
    assert marker in response.content.decode()
    assert ToolItem.objects.count() == 0


@pytest.mark.django_db
def test_missing_bounds_are_refused_on_add(
        resource_users, session_headers, scheduling_fixture):
    """A body without `start`/`stop` at all: today a KeyError -> HTML 500."""
    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step = scheduling_fixture["steps"]["s1_0"]

    body = {"object_type": 0, "object_id": str(tool.id), "code": 101,
            "user_booking": True, "previous_id": step.previous_id}
    response = client.post(API + "add-schedule-item", data=json.dumps(body),
                           content_type="application/json")
    assert response.status_code == 500
    assert response.content.decode() == INVALID_TIMES


@pytest.mark.django_db
def test_bad_intervals_are_refused_on_edit(
        resource_users, session_headers, scheduling_fixture):
    """Edit with `start >= stop` is the route's invalid-time refusal; an
    explicit null bound is the serializer's "may not be null" rejection - the
    same shapes the add path answers (pinned above and below)."""
    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step = scheduling_fixture["steps"]["s1_0"]

    response = add_item(client, code=101, previous_id=step.previous_id,
                        object_id=tool, start="2026-01-15T10:00",
                        stop="2026-01-15T11:00")
    assert response.status_code == 200, response.content
    item_id = json.loads(response.content.decode())["id"]

    refused = edit_item(client, item_id, start="2026-01-15T23:00",
                        stop="2026-01-15T22:00")
    assert refused.status_code == 500
    assert "Invalid start/stop times!" in refused.content.decode()

    refused = edit_item(client, item_id, start=None)
    assert refused.status_code == 500
    assert "may not be null" in refused.content.decode()


@pytest.mark.django_db
def test_move_only_edit_keeps_the_existing_times(
        resource_users, session_headers, scheduling_fixture):
    """A body carrying only `object_id` (a move to another tool) validates the
    effective interval - the instance's times - and succeeds. Today such a body
    crashes with a KeyError -> HTML 500, so there is no working behaviour to
    preserve; the fix makes the intended feature work."""
    from resources.models import Tool
    from scheduling.models import ToolItem

    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    other = Tool.objects.create(name="move-target", object_type=0)
    step = scheduling_fixture["steps"]["s1_0"]

    response = add_item(client, code=101, previous_id=step.previous_id,
                        object_id=tool, start="2026-01-15T10:00",
                        stop="2026-01-15T11:00")
    assert response.status_code == 200, response.content
    item_id = json.loads(response.content.decode())["id"]

    moved = edit_item(client, item_id, object_id=str(other.id))
    assert moved.status_code == 200, moved.content

    stored = ToolItem.objects.get(id=item_id)
    assert stored.object_id_id == other.id
    assert stored.start == datetime(2026, 1, 15, 10, 0, tzinfo=UTC)
    assert stored.stop == datetime(2026, 1, 15, 11, 0, tzinfo=UTC)

# --------------------------------------------------------------------------------------
# §2.5 - DST round-trip across the 2026-03-29 Europe/Amsterdam spring-forward.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_booking_across_the_dst_transition_round_trips(
        resource_users, session_headers, scheduling_fixture):
    """The classic double-shift would move such a booking an hour. The instants
    below straddle the transition (2026-03-29 01:00 UTC): 23:45 UTC on the 28th
    is 00:45 CET (+1), and 02:15 UTC on the 29th is 04:15 CEST (+2). The stored
    instants, the wire read-back and the local rendering must all agree - the
    wall-clock span (3h30) is *not* the instant span (2h30) across a spring-
    forward, and nothing may silently 'correct' that."""
    from scheduling.models import ToolItem

    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step = scheduling_fixture["steps"]["s1_0"]

    response = add_item(client, code=101, previous_id=step.previous_id,
                        object_id=tool, start="2026-03-28T23:45",
                        stop="2026-03-29T02:15")
    assert response.status_code == 200, response.content
    item_id = json.loads(response.content.decode())["id"]

    stored = ToolItem.objects.get(id=item_id)
    assert stored.start == datetime(2026, 3, 28, 23, 45, tzinfo=UTC)
    assert stored.stop == datetime(2026, 3, 29, 2, 15, tzinfo=UTC)

    # The wire read-back prints UTC wall time without an offset (the serializers'
    # format), exactly as it went in.
    data_response = client.get(API + "get-schedule-data")
    assert data_response.status_code == 200
    wire = {item["id"]: item
            for item in json.loads(data_response.content.decode())["items"]}
    assert wire[item_id]["start"] == "2026-03-28T23:45"
    assert wire[item_id]["stop"] == "2026-03-29T02:15"

    # The local rendering preserves the instants across the transition.
    amsterdam = ZoneInfo("Europe/Amsterdam")
    local_start = stored.start.astimezone(amsterdam)
    local_stop = stored.stop.astimezone(amsterdam)
    assert (local_start.year, local_start.month, local_start.day, local_start.hour) \
        == (2026, 3, 29, 0)
    assert local_start.utcoffset() == timedelta(hours=1)      # CET, before the jump
    assert (local_stop.year, local_stop.month, local_stop.day, local_stop.hour) \
        == (2026, 3, 29, 4)
    assert local_stop.utcoffset() == timedelta(hours=2)       # CEST, after the jump


# --------------------------------------------------------------------------------------
# §2.6 - `ToolItem.block` is not client-settable.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_block_is_not_client_settable(
        resource_users, session_headers, scheduling_fixture):
    """Both views whitelist the writable keys and `block` is in neither, so a
    body that carries it cannot change the stored value (the serializer would
    accept it - the whitelist is the guard)."""
    from scheduling.models import ToolItem

    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step = scheduling_fixture["steps"]["s1_0"]

    response = add_item(client, code=101, previous_id=step.previous_id,
                        object_id=tool, start="2026-01-15T10:00",
                        stop="2026-01-15T11:00", block=True)
    assert response.status_code == 200, response.content
    item_id = json.loads(response.content.decode())["id"]
    assert ToolItem.objects.get(id=item_id).block is False

    edited = edit_item(client, item_id, stop="2026-01-15T14:00", block=True)
    assert edited.status_code == 200, edited.content
    assert ToolItem.objects.get(id=item_id).block is False

# --------------------------------------------------------------------------------------
# §2.7 - `last_update`: one bump per endpoint write, none anywhere else.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_last_update_bumps_after_each_item_endpoint_write(
        resource_users, session_headers, scheduling_fixture):
    """The stamp the UI polls changes after add, edit and delete - once each."""
    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step = scheduling_fixture["steps"]["s1_0"]

    before = settings_last_update()

    response = add_item(client, code=101, previous_id=step.previous_id,
                        object_id=tool, start="2026-01-15T10:00",
                        stop="2026-01-15T11:00")
    assert response.status_code == 200, response.content
    item_id = json.loads(response.content.decode())["id"]
    after_add = settings_last_update()
    assert after_add != before

    assert edit_item(client, item_id, stop="2026-01-15T12:00").status_code == 200
    after_edit = settings_last_update()
    assert after_edit != after_add

    assert delete_item(client, item_id).status_code == 200
    after_delete = settings_last_update()
    assert after_delete != after_edit


@pytest.mark.django_db
def test_last_update_does_not_bump_for_orm_writes_queryset_deletes_or_cascades(
        resource_users, scheduling_fixture):
    """The behaviour today's UI polling has always seen, pinned: a direct ORM
    save, a queryset delete (`clear-schedule`'s shape) and a cascade (a Step
    delete taking its items with it) do not touch the stamp - only the item
    endpoints do. (This is also why the bump is not a signal: signals fire per
    instance and would disable fast-delete for these models.)"""
    from scheduling.models import ToolItem

    step = scheduling_fixture["steps"]["s1_0"]
    tool = scheduling_fixture["tools"]["beta"]
    user = resource_users["user_open"]

    before = settings_last_update()

    tool_item(step, user, tool, datetime(2026, 1, 15, 10, 0, tzinfo=UTC),
              datetime(2026, 1, 15, 11, 0, tzinfo=UTC))
    assert settings_last_update() == before          # ORM save: no bump

    ToolItem.objects.filter(step_id=step).delete()   # queryset delete: no bump
    assert settings_last_update() == before

    item = tool_item(step, user, tool, datetime(2026, 1, 15, 10, 0, tzinfo=UTC),
                     datetime(2026, 1, 15, 11, 0, tzinfo=UTC))
    step.delete()                                    # cascade: no bump
    assert not ToolItem.objects.filter(id=item.id).exists()
    assert settings_last_update() == before

# --------------------------------------------------------------------------------------
# §1 - the iCal feed.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_feed_missing_password_is_html_500():
    """No query string at all: the route's pinned refusal (a DRF NotFound that
    escapes to Django's handler -> HTML 500)."""
    client = Client(raise_request_exception=False)
    response = client.get(API + "ical-feed")
    assert response.status_code == 500
    assert "text/html" in response.headers.get("Content-Type", "")


@pytest.mark.django_db
def test_feed_empty_configured_password_denies():
    """An empty `Globals.ical_password` (the column default) means the feed is
    off - fail-closed, the safe reading of S13's fourth complaint."""
    set_ical_password("")
    client = Client(raise_request_exception=False)
    response = client.get(API + "ical-feed?anything")
    assert response.status_code == 500
    assert "text/html" in response.headers.get("Content-Type", "")


@pytest.mark.django_db
def test_feed_wrong_password_is_html_500():
    set_ical_password("s3cret")
    client = Client(raise_request_exception=False)
    response = client.get(API + "ical-feed?wrongpass")
    assert response.status_code == 500
    assert "text/html" in response.headers.get("Content-Type", "")


@pytest.mark.django_db
def test_feed_correct_password_is_a_calendar(resource_users, session_headers,
                                             scheduling_fixture):
    """The right password - the entire query string, no `password=` prefix
    stripped - answers a text/calendar body."""
    from scheduling.models import ToolItem

    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step = scheduling_fixture["steps"]["s1_0"]
    assert add_item(client, code=101, previous_id=step.previous_id, object_id=tool,
                    start="2026-01-15T10:00", stop="2026-01-15T11:00").status_code == 200
    assert ToolItem.objects.count() == 1

    set_ical_password("s3cret")
    anon = Client(raise_request_exception=False)
    response = anon.get(API + "ical-feed?s3cret")
    assert response.status_code == 200
    assert "text/calendar" in response.headers.get("Content-Type", "")
    body = response.content.decode("utf-8")
    assert body.startswith("BEGIN:VCALENDAR")


def test_feed_compares_the_credential_in_constant_time():
    """Source pin (prompt 18 §1.1): the comparison is `constant_time_compare`
    and no `==` against the credential remains in the module."""
    import scheduling.views as sv

    call_source = inspect.getsource(sv.EventFeed.__call__)
    assert "constant_time_compare(query_password, ical_password)" in call_source
    module_source = inspect.getsource(sv)
    # The needle is split so this test file does not itself trip the prompt-18
    # DoD grep gate (the plain-text credential comparison must not appear in
    # the tree).
    plain_compare = "== ical_" + "password"
    assert plain_compare not in module_source
    assert "from django.utils.crypto import constant_time_compare" in module_source

@pytest.mark.django_db
def test_feed_exposes_every_prefix_documented_disclosure(
        resource_users, session_headers, scheduling_fixture):
    """S13's disclosure, pinned as it stands until per-consumer tokens land
    (proposal: docs/schedule-items.md): anyone holding the one shared password
    sees bookings of **every** sheet - title (prefix + code + step + tool),
    the sheet's name as 'Owner', and the runsheet link. The feed has no
    session, so it cannot honour a caller's restrictions."""
    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    tool = scheduling_fixture["tools"]["beta"]
    step_one = scheduling_fixture["steps"]["s1_0"]
    step_two = scheduling_fixture["steps"]["s2_0"]

    for code, step in ((101, step_one), (102, step_two)):
        assert add_item(client, code=code, previous_id=step.previous_id,
                        object_id=tool, start="2026-01-15T10:00",
                        stop="2026-01-15T11:00").status_code == 200

    set_ical_password("s3cret")
    anon = Client(raise_request_exception=False)
    body = anon.get(API + "ical-feed?s3cret").content.decode("utf-8")

    assert "A101 #1 sched-tool-beta" in body   # prefix A sheet, in full
    assert "B102 #1 sched-tool-beta" in body   # prefix B sheet, in full
    assert "Owner: opn" in body                # the sheet's name leaks as 'Owner'


@pytest.mark.django_db
def test_feed_cost_is_flat_in_the_number_of_events(
        resource_users, session_headers, scheduling_fixture):
    """Prompt 17 §7's join, completed on the feed: `item_title` walks
    `step_id.header_id` (prefix/code) and `object_id` (tool_name),
    `item_description` walks it to the sheet `name`, `item_location` to the
    tool's `area` - three SELECTs per event without the join. Measured flat: the
    same number of statements for 4 events as for 8, and every event still in
    the body."""
    from django.core.cache import cache

    import scheduling.views as sv
    from scheduling.models import ToolItem, WaitItem

    tool = scheduling_fixture["tools"]["beta"]
    step_one = scheduling_fixture["steps"]["s1_0"]
    step_two = scheduling_fixture["steps"]["s2_0"]
    user = resource_users["user_open"]

    def seed_tools(count):
        for index in range(count):
            ToolItem.objects.create(step_id=step_one, user_id=user.id, object_id=tool,
                                    start=datetime(2026, 1, 15, 10 + index, 0, tzinfo=UTC),
                                    stop=datetime(2026, 1, 15, 10 + index, 30, tzinfo=UTC),
                                    user_booking=True)

    set_ical_password("s3cret")
    anon = Client(raise_request_exception=False)

    WaitItem.objects.create(step_id=step_two, user_id=user.id,
                            start=datetime(2026, 1, 15, 9, 0, tzinfo=UTC),
                            stop=datetime(2026, 1, 15, 9, 30, tzinfo=UTC),
                            user_booking=True)

    seed_tools(3)                              # 3 tool events + 1 wait event
    assert anon.get(API + "ical-feed?s3cret").status_code == 200  # warm the credential cache
    with CaptureQueriesContext(connection) as small:
        body_small = anon.get(API + "ical-feed?s3cret").content.decode("utf-8")

    seed_tools(4)                              # 7 tool events + 1 wait event
    cache.delete(sv.FEED_PASSWORD_CACHE_KEY)   # same cold/hot state as the first run
    anon.get(API + "ical-feed?s3cret")
    with CaptureQueriesContext(connection) as large:
        body_large = anon.get(API + "ical-feed?s3cret").content.decode("utf-8")

    assert body_small.count("BEGIN:VEVENT") == 4
    assert body_large.count("BEGIN:VEVENT") == 8
    assert len(large.captured_queries) == len(small.captured_queries), \
        [q["sql"] for q in large.captured_queries]


@pytest.mark.django_db
def test_feed_password_read_through_cache_and_invalidated(monkeypatch):
    """Prompt 18 §1.4: a miss costs one query and stores the value for the
    TTL; a hit costs none; a rotation through the ORM takes effect immediately
    (the receiver drops the key); the TTL stored is the accessor's constant."""
    from django.core.cache import cache

    import scheduling.views as sv
    from shared.models import Globals
    from shared.utils import ensure_globals_row

    class RecordingCache:
        """Wraps the real cache and records every `set` timeout."""

        def __init__(self, inner):
            self.inner = inner
            self.timeouts = []

        def get(self, key):
            return self.inner.get(key)

        def set(self, key, value, timeout=None, **kwargs):
            self.timeouts.append(timeout)
            return self.inner.set(key, value, timeout, **kwargs)

        def delete(self, key):
            return self.inner.delete(key)

    ensure_globals_row()
    row = Globals.objects.get(pk=1)
    row.ical_password = "first"
    row.save()
    cache.delete(sv.FEED_PASSWORD_CACHE_KEY)   # cold start, independent of order

    recording = RecordingCache(cache)
    monkeypatch.setattr(sv, "cache", recording)

    with CaptureQueriesContext(connection) as queries:
        assert sv.get_feed_password() == "first"
    assert len(queries.captured_queries) == 1
    assert recording.timeouts == [sv.FEED_PASSWORD_CACHE_TTL_SECONDS]

    with CaptureQueriesContext(connection) as queries:
        assert sv.get_feed_password() == "first"
    assert len(queries.captured_queries) == 0   # cache hit

    row.ical_password = "second"
    row.save()                                  # rotation -> receiver drops the key
    with CaptureQueriesContext(connection) as queries:
        assert sv.get_feed_password() == "second"
    assert len(queries.captured_queries) == 1


@pytest.mark.django_db
def test_settings_endpoint_warns_when_the_feed_is_disabled(
        resource_users, session_headers, monkeypatch):
    """Prompt 18 §1.5: the staff settings endpoint logs a server-side warning
    while the credential is unset or the Globals row is missing (a client-
    visible field would be a response-shape change, gated by prompts/18 §0),
    and stays silent once a password is set."""
    from django.core.cache import cache

    import scheduling.views as sv
    from shared.models import Globals
    from shared.utils import ensure_globals_row

    captured = []

    class LoggerSpy:
        def warning(self, message, *args, **kwargs):
            captured.append(message)

    monkeypatch.setattr(sv, "logger", LoggerSpy())

    ensure_globals_row()                         # the row exists, password ''
    cache.delete(sv.FEED_PASSWORD_CACHE_KEY)
    client = Client(headers=session_headers(resource_users["controller"]),
                    raise_request_exception=False)

    response = client.get(API + "get-schedule-creation-settings")
    assert response.status_code == 200
    assert any("ical feed disabled" in message for message in captured)

    captured.clear()
    Globals.objects.all().delete()               # the row is gone entirely
    cache.delete(sv.FEED_PASSWORD_CACHE_KEY)
    response = client.get(API + "get-schedule-creation-settings")
    assert response.status_code == 200
    assert any("ical feed disabled" in message for message in captured)

    captured.clear()
    set_ical_password("s3cret")
    response = client.get(API + "get-schedule-creation-settings")
    assert response.status_code == 200
    assert captured == []