"""Phase 6a contract regression net for `scheduling` (prompts/15-phase-6-scheduling.md §4).

Every number and body below was **measured against today's code** with a throwaway
probe session (then re-measured by this file); nothing here is an aspiration. Where
today's answer is a defect the docstring says so and the value is still pinned, so
that prompts 16/17/18 cannot change behaviour unnoticed.

Surface: `scheduling/urls.py` mounts 15 paths - 14 DRF `APIView`s plus `ical-feed`,
which is a bare `EventFeed()` instance (not `.as_view()`), so it is a plain Django
callable and its DRF exceptions (`NotFound`, `AuthenticationFailed`) escape to
Django's handler and answer **HTML 500**, not JSON (measured).

Authentication is cookie-session only (`shared/views.py::check_authentication` reads
`HTTP_ONLY_COOKIE` and requires the claims `id, tag, exp, stf, spr, res, acc`); the
bare `except:` around it turns any failure into the hand-built **401** of
`authentication_failed()`. Guard levels measured here:

* **anonymous** - that 401 on all 14 DRF routes (`ical-feed` is not behind auth).
* **ordinary user** - 403 `Current account is not controller!` on the 9 staff routes;
  the 5 non-staff routes reach the view body (`edit/delete-schedule-item` 404,
  `add-schedule-item`/`get-event-log-data` HTML 500 on a missing key, `get-schedule-data`
  500 `No schedule created yet!` with no settings row).
* **staff** - passes `check_authentication_staff`; still 400/500 on a `{}` body because
  the views index `request.data[...]` outside their `try:` (KeyError -> HTML 500) or
  raise a `ParseError` (400).

Verbs are read out of the view classes and the pinned table below is what makes a verb
change fail loudly. The oddities preserved: `get-schedule-creation-settings`,
`stop-signal-scheduling`, `get-recurring-update`, `get-schedule-data` and
`clear-event-log-data` are **GET**; `edit-priority-list`, `create-schedule`,
`clear-schedule`, `edit-recurring-update`, `update-schedule`, `get-event-log-data` are
**PUT**; `edit-schedule-item`, `delete-schedule-item`, `add-schedule-item` are **POST**.
An unimplemented verb answers **405 before any authentication runs** (DRF `dispatch`
resolves the handler first), exactly as in `runsheets`.

Known defects pinned, not fixed (they belong to prompts 16/17/18):

* `ical-feed` is a single global plaintext password compared with `==`, arriving as the
  **entire query string** (no `password=` prefix stripped), and empty-is-disabled (S13).
  Prompt 18 fixes it; this file captures missing/wrong/correct.
* `AbstractItem.save()`/`delete()` each issue an extra SELECT+UPDATE on
  `ScheduleCreationSettings` (C26); `get-schedule-data` is an N+1 over the item
  `@property`s (C4). Both are measured in the prompt-15 findings report; their
  query-cost pins arrive with prompts 16-18, which fix them.
* `create-schedule`/`update-schedule` now probe a cross-process advisory lock before
  starting a child (prompt 15 §3); the probe is fail-open, so a DB blip cannot change
  the response - only a real concurrent run can (same `APIException` shape).

`Client(raise_request_exception=False)` is required: the HTML-500 routes above would
otherwise re-raise inside the test.
"""

import json
from datetime import datetime, timezone

import pytest
from django.test import Client

API = "/api/"

# shared/views.py::authentication_failed, byte for byte.
AUTH_FAILED_BODY = ('{"detail":["Login credentials expired or not accepted! Please log out '
                    'and in again!"]}')
NOT_CONTROLLER_BODY = '{"detail":"Current account is not controller!"}'
ITEM_NOT_FOUND_BODY = '{"detail":"Schedule item not found!"}'
NO_SCHEDULE_BODY = '{"detail":"No schedule created yet!"}'
INVALID_INPUT_BODY = '{"detail":"Invalid input!"}'
NO_SHEETS_BODY = ('{"detail":"No experiment sheets available from priority list to add '
                  'to the schedule!"}')
HTML500 = "HTML500"  # stands for Django's "Server Error (500)" page

# The 14 DRF-mounted paths and the single verb each view class implements. `ical-feed`
# is not here: it is a bare EventFeed() callable, pinned separately. Re-derived from
# the URLconf by test_verb_table_is_pinned.
EXPECTED_VERB_TABLE = {
    "get-schedule-creation-settings": ("get",),
    "edit-priority-list": ("put",),
    "create-schedule": ("put",),
    "stop-signal-scheduling": ("get",),
    "clear-schedule": ("put",),
    "edit-schedule-item": ("post",),
    "delete-schedule-item": ("post",),
    "add-schedule-item": ("post",),
    "get-recurring-update": ("get",),
    "edit-recurring-update": ("put",),
    "update-schedule": ("put",),
    "get-schedule-data": ("get",),
    "get-event-log-data": ("put",),
    "clear-event-log-data": ("get",),
}

# route -> (verb, ordinary, staff) for a body of `{}`. Each value is (status, marker):
# marker is HTML500, an exact JSON body string, or ("keys", frozenset(...)) for a 200
# whose body is a dict with those keys. The anonymous column is uniform (the 401 wall)
# and asserted separately, so it is left out here.
EMPTY_BODY_MATRIX = {
    "get-schedule-creation-settings": (
        "get", (403, NOT_CONTROLLER_BODY),
        (200, ("keys", frozenset({"settings", "headers", "priority_list"})))),
    "edit-priority-list": ("put", (403, NOT_CONTROLLER_BODY), (400, INVALID_INPUT_BODY)),
    "create-schedule": ("put", (403, NOT_CONTROLLER_BODY), (500, HTML500)),
    "stop-signal-scheduling": ("get", (403, NOT_CONTROLLER_BODY), (200, "")),
    "clear-schedule": ("put", (403, NOT_CONTROLLER_BODY), (500, HTML500)),
    "edit-schedule-item": ("post", (404, ITEM_NOT_FOUND_BODY), (404, ITEM_NOT_FOUND_BODY)),
    "delete-schedule-item": ("post", (404, ITEM_NOT_FOUND_BODY), (404, ITEM_NOT_FOUND_BODY)),
    "add-schedule-item": ("post", (500, HTML500), (500, HTML500)),
    "get-recurring-update": ("get", (403, NOT_CONTROLLER_BODY), (200, "")),
    "edit-recurring-update": ("put", (403, NOT_CONTROLLER_BODY), (200, "")),
    "update-schedule": ("put", (403, NOT_CONTROLLER_BODY), (500, HTML500)),
    "get-schedule-data": ("get", (500, NO_SCHEDULE_BODY), (500, NO_SCHEDULE_BODY)),
    "get-event-log-data": ("put", (500, HTML500), (500, HTML500)),
    "clear-event-log-data": ("get", (403, NOT_CONTROLLER_BODY), (200, "")),
}

def route_patterns():
    from scheduling.urls import urlpatterns

    return [str(pattern.pattern) for pattern in urlpatterns]


VERBS = ("get", "post", "put", "patch", "delete")


def mounted_verbs():
    """The verbs each mounted path actually answers, straight out of the URLconf.

    `ical-feed` is a bare callable (an `EventFeed()` instance with no `.view_class`),
    so it is skipped here and pinned separately; every other pattern's callback is the
    function `.as_view()` returned, carrying `.view_class`. DRF dispatches on
    `getattr(self, request.method.lower())`, so the verbs a class answers are exactly
    the handler methods it defines - the same derivation `test_runsheets_contract.py`
    uses (`implemented_verbs`).
    """
    from scheduling.urls import urlpatterns

    table = {}
    for pattern in urlpatterns:
        route = str(pattern.pattern)
        callback = pattern.callback
        view_class = getattr(callback, "view_class", None)
        if view_class is None:
            continue  # ical-feed: EventFeed() instance, not .as_view()
        table[route] = tuple(verb for verb in VERBS if getattr(view_class, verb, None))
    return table


def call(client, verb, route, body=None):
    if verb == "get":
        return client.get(API + route)
    if verb == "put":
        return client.put(API + route, data=json.dumps(body if body is not None else {}),
                          content_type="application/json")
    if verb == "post":
        return client.post(API + route, data=json.dumps(body if body is not None else {}),
                           content_type="application/json")
    raise AssertionError(f"unhandled verb {verb}")


def matches(response, marker):
    """True when `response` matches a matrix marker (status already checked by caller)."""
    if marker == HTML500:
        return response.status_code == 500 and "text/html" in response.headers.get("Content-Type", "")
    if isinstance(marker, tuple) and marker and marker[0] == "keys":
        try:
            data = json.loads(response.content.decode("utf-8"))
        except ValueError:
            return False
        return isinstance(data, dict) and frozenset(data.keys()) == marker[1]
    # exact JSON body
    return response.content.decode("utf-8", "replace") == marker


@pytest.mark.django_db
def test_verb_table_is_pinned():
    """The mounted paths and their verbs are exactly the table above (a verb change fails)."""
    assert sorted(route_patterns()) == sorted(list(EXPECTED_VERB_TABLE) + ["ical-feed"])
    assert mounted_verbs() == {route: verbs for route, verbs in EXPECTED_VERB_TABLE.items()}


@pytest.mark.django_db
def test_unimplemented_verb_is_405_before_auth():
    """DRF resolves the handler first, so a wrong verb is 405 even for an anonymous caller."""
    client = Client(raise_request_exception=False)
    response = client.post(API + "get-schedule-creation-settings")  # it is a GET route
    assert response.status_code == 405


@pytest.mark.django_db
def test_anonymous_wall(resource_users):
    """All 14 DRF routes answer the hand-built 401 to an anonymous caller (ical-feed aside)."""
    client = Client(raise_request_exception=False)
    for route, (verb, _ordinary, _staff) in EMPTY_BODY_MATRIX.items():
        response = call(client, verb, route)
        assert response.status_code == 401, route
        assert response.content.decode("utf-8") == AUTH_FAILED_BODY, route


@pytest.mark.django_db
def test_ordinary_user_matrix(resource_users, session_headers):
    """The 5 non-staff routes reach the view body; the 9 staff routes answer 403."""
    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    for route, (verb, ordinary, _staff) in EMPTY_BODY_MATRIX.items():
        status, marker = ordinary
        response = call(client, verb, route)
        assert response.status_code == status, f"{route}: {response.status_code} != {status}"
        assert matches(response, marker), f"{route}: body {response.content[:120]!r} != {marker!r}"


@pytest.mark.django_db
def test_staff_matrix(resource_users, session_headers):
    """Staff pass the gate; a `{}` body still yields 400/500/200 exactly as measured."""
    client = Client(headers=session_headers(resource_users["controller"]),
                    raise_request_exception=False)
    for route, (verb, _ordinary, staff) in EMPTY_BODY_MATRIX.items():
        status, marker = staff
        response = call(client, verb, route)
        assert response.status_code == status, f"{route}: {response.status_code} != {status}"
        assert matches(response, marker), f"{route}: body {response.content[:120]!r} != {marker!r}"


# ----------------------------------------------------------------------------------
# ical-feed: a bare EventFeed() callable, not behind the cookie wall, authenticating
# on the entire query string. Its DRF exceptions escape to Django -> HTML 500 (S13).
# ----------------------------------------------------------------------------------

def _set_ical_password(value):
    from shared.models import Globals
    from shared.utils import ensure_globals_row

    ensure_globals_row()
    row = Globals.objects.get(pk=1)
    row.ical_password = value
    row.save()


@pytest.mark.django_db
def test_ical_feed_missing_password_is_html_500():
    client = Client(raise_request_exception=False)
    response = client.get(API + "ical-feed")  # no query string at all
    assert response.status_code == 500
    assert "text/html" in response.headers.get("Content-Type", "")


@pytest.mark.django_db
def test_ical_feed_wrong_password_is_html_500():
    _set_ical_password("s3cret")
    client = Client(raise_request_exception=False)
    response = client.get(API + "ical-feed?wrongpass")
    assert response.status_code == 500  # AuthenticationFailed escapes -> Django 500
    assert "text/html" in response.headers.get("Content-Type", "")


@pytest.mark.django_db
def test_ical_feed_correct_password_is_a_calendar():
    _set_ical_password("s3cret")
    client = Client(raise_request_exception=False)
    response = client.get(API + "ical-feed?s3cret")
    assert response.status_code == 200
    assert "text/calendar" in response.headers.get("Content-Type", "")
    assert response.content.decode("utf-8").startswith("BEGIN:VCALENDAR")


@pytest.mark.django_db
def test_ical_feed_needs_no_authentication():
    """The feed is anon-accessible with the right password - no cookie required (S13)."""
    _set_ical_password("s3cret")
    anon = Client(raise_request_exception=False)
    assert anon.get(API + "ical-feed?s3cret").status_code == 200


@pytest.mark.django_db
def test_ical_feed_empty_stored_password_is_disabled():
    """An empty `Globals.ical_password` means "feed off" (fail-closed), not "allow all"."""
    _set_ical_password("")
    client = Client(raise_request_exception=False)
    response = client.get(API + "ical-feed?anything")
    assert response.status_code == 500  # NotFound('Calendar feed is not enabled!')


# ----------------------------------------------------------------------------------
# Targeted 200s: the two routes whose `{}`-body answer is a defect-shaped 500 but that
# succeed with a valid body / a settings row. These pin the happy shape, not just the wall.
# ----------------------------------------------------------------------------------

@pytest.mark.django_db
def test_get_schedule_data_with_settings_row(resource_users, session_headers):
    from scheduling.models import ScheduleCreationSettings

    ScheduleCreationSettings.objects.create(id=1)
    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    response = client.get(API + "get-schedule-data")
    assert response.status_code == 200
    data = json.loads(response.content.decode("utf-8"))
    assert frozenset(data.keys()) == frozenset({"settings", "time", "items", "tools", "operators"})
    assert data["items"] == []  # no items scheduled yet


@pytest.mark.django_db
def test_get_event_log_data_with_pagination(resource_users, session_headers):
    client = Client(headers=session_headers(resource_users["user_open"]),
                    raise_request_exception=False)
    response = call(client, "put", "get-event-log-data", {"page_number": 1, "page_size": 10})
    assert response.status_code == 200
    data = json.loads(response.content.decode("utf-8"))
    assert frozenset(data.keys()) == frozenset({"data", "num_pages"})
    # Django 6 Paginator reports num_pages == 1 for an empty set, and page(1) is valid.
    assert data["num_pages"] == 1
    assert data["data"] == []


@pytest.mark.django_db
def test_get_schedule_creation_settings_with_priority_list(resource_users, session_headers):
    """Staff GET with an ACTIVE header + a priority row: the three keys, populated."""
    from runsheets.enums import HeaderState
    from runsheets.models import Header
    from scheduling.models import SchedulingPriorityItem

    now = datetime(2026, 1, 15, tzinfo=timezone.utc)
    header = Header.objects.create(code=1, title="t", name="opn", prefix="A",
                                   state=HeaderState.ACTIVE, created=now, last_update=now,
                                   earliest_date=now, completion_date=now, activation_date=now)
    SchedulingPriorityItem.objects.create(header_id=header, order=0)
    client = Client(headers=session_headers(resource_users["controller"]),
                    raise_request_exception=False)
    response = client.get(API + "get-schedule-creation-settings")
    assert response.status_code == 200
    data = json.loads(response.content.decode("utf-8"))
    assert frozenset(data.keys()) == frozenset({"settings", "headers", "priority_list"})
    assert data["priority_list"] == [str(header.id)]


# ----------------------------------------------------------------------------------
# The §4 fixture itself. Prompt 15 §4 also asks to "assert the resulting schedule as
# data"; that step is BLOCKED by the scheduler's pandas-3 Copy-on-Write incompatibility
# - a run dies inside process_runsheets/_process_step (`.values[:] =` read-only, then
# `tool_load_np[...] = True` on a CoW-read-only array) before a single item exists, so
# there is no schedule to pin yet. See the findings report and prompt 16. Until then
# this validates the deterministic *input* 16/17 build on, and runs no scheduler.
# ----------------------------------------------------------------------------------

@pytest.mark.django_db
def test_scheduling_fixture_matches_its_contract(scheduling_fixture):
    """The fixture is exactly the deterministic input prompts 16/17 depend on."""
    from resources.models import ProcessCategory, ToolQualification
    from runsheets.models import Group, Step

    # the returned contract
    assert set(scheduling_fixture["categories"]) == {"alpha", "beta", "gamma"}
    assert scheduling_fixture["tools"]["beta"].object_type == 0        # a tool
    assert scheduling_fixture["operators"]["gamma"].object_type == 1   # an operator
    assert set(scheduling_fixture["headers"]) == {"one", "two"}
    assert len(scheduling_fixture["steps"]) == 5
    assert scheduling_fixture["settings"].id == 1
    assert scheduling_fixture["settings"].schedule_start == scheduling_fixture["frozen_start"]
    assert scheduling_fixture["frozen_start"].weekday() == 3           # Thursday
    assert scheduling_fixture["selected_ids"] == [
        scheduling_fixture["headers"]["one"].id,
        scheduling_fixture["headers"]["two"].id,
    ]

    # the DB setup behind the determinism (+ the Group rows that dodge the utils.py:908
    # KeyError on a column-less empty groups frame)
    assert ProcessCategory.objects.count() == 3
    assert ToolQualification.objects.count() == 2
    assert Group.objects.count() == 4        # two per header
    assert Step.objects.count() == 5


# __APPEND__