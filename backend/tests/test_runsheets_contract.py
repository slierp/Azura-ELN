"""Phase 5a contract regression net for `runsheets` (prompts/11-phase-5-runsheets.md §2).

Every number and body below was **measured against today's code** (throwaway probe
sessions, then re-measured by this file); nothing here is an aspiration. Where today's
answer is a defect the docstring says so and the value is still pinned, so that the
prompt-12/13 split cannot change behaviour unnoticed.

Surface: `runsheets/urls.py` mounts 28 paths, served by 20 classes in `runsheets/views.py`
(1287 lines) plus 7 thin backup classes in `runsheets/services.py`. Two classes carry two
verbs and `ExternalBackupView` is mounted on two paths, so the matrix has 30 route/verb
rows. There is no DELETE verb anywhere.

Authentication is cookie-session only (`shared/views.py::check_authentication` reads
`HTTP_ONLY_COOKIE` and requires the claims `id, tag, exp, stf, spr, res, acc`); the bare
`except:` around it turns any failure into the hand-built **401** of
`authentication_failed()`. Guard levels measured here:

* **anonymous** — that 401 on all 30 rows.
* **ordinary user** — 403 `Current account is not controller!` on `get-utilization-data`,
  403 `Current account is not superuser!` on the 8 backup routes and
  `create-random-headers`; everything else reaches the view body.
* **staff** — passes `check_authentication_staff`; still 403 on the superuser routes.
* **superuser** — passes; `create-random-headers` then answers 500
  `{"detail":"Not in debug mode!"}` because `settings.DEBUG` is False (views.py:207).

Verbs are read out of the view classes and the pinned table below is what makes a verb
change fail loudly. The oddities preserved: 7 endpoints are `PUT`
(`get-headers`, `get-runsheet-data`, `get-utilization-data`, `update-header`,
`edit-groups`, `create-header`, `create-random-headers`), `edit-header` is a **POST**
while `update-header` is a **PUT**, `download-*` also accepts `PUT` and `upload-*` also
accepts `GET` because one class answers both paths, and an unimplemented verb answers
**405 before any authentication runs** (DRF `dispatch` resolves the handler first).

`MISSING_KEY_TABLE` pins what a syntactically valid but empty JSON body `{}` does today:
12 routes answer **HTTP 500 with Django's HTML error page**, because the missing-key
`KeyError` is raised *outside* the view's `try:` (only the auth guard sits inside it).
`Client(raise_request_exception=False)` is therefore required.

Known defects pinned, not fixed (they belong to prompt 11 §6 and later phases):

* `notes` / `stop_groups` are `JSONField`s written with `json.dumps(...)` — they hold a
  JSON **string**, so `jsonb_typeof(notes) = 'string'` and clients must decode twice
  (views.py:1007, 1067, 921 + utils.py:200).
  **Prompt 14 fixed the report half of this**: `get-utilization-data` now decodes
  `stop_groups` with `json.loads` (`runsheets/utilization.py::sample_amount`) and the
  `Sample amount` column is the sum of the frozen group sizes again. It used to be `0` on
  every row, because `pd.read_json()` treats its argument as a *path* and the bare
  `except: pass` around the loop hid the `FileNotFoundError`.
* `create-runsheets-internal-backup` answers **Django's HTML 500 whenever a `Group` or
  `Step` row exists**. `shared/backup.py::write_payload` does a plain `json.dump` of
  `serializer.data`, and the `header_id` that `GroupBackupSerializer` /
  `StepBackupSerializer` (`fields = "__all__"`) produce is a raw `UUID`, which the stdlib
  encoder refuses. The pickle codec this replaced (prompt 06) never noticed, and no test
  round-tripped a domain with a UUID foreign key. `tests/test_backup.py` covers the
  machinery, `test_internal_backup_crashes_as_soon_as_a_group_or_step_row_exists` pins it.
* `get-utilization-data` sets `Response.data` to a **CSV string**, so the JSON renderer
  wraps it in quotes: `json.loads(response.content)` has to run before the CSV parses, and
  an empty month answers 200 with an empty body and **no** `Content-Type` header at all.
* `edit-header` builds its form with `form[key] = request.data[key]` and no `if key in
  request.data` guard (views.py:438-439), so dropping any of its nine keys is a KeyError
  outside the handler; `edit-step` right below it does guard, and is not in the table.
* `HeaderSerializer` lists `created` in `read_only_fields` but also declares it explicitly
  as `DateTimeField(format=...)`; the declaration wins, so at the serializer level
  `created` is writable (the two header routes happen not to copy that key).
* `delete-step` and `move-step` renumber `previous_id` in **two batched UPDATEs**
  (park-then-place, `runsheets/integrity.py`) of the rows whose ordinal actually
  changed, so the write cost is constant per sheet instead of one UPDATE per row.
  `get-runsheet-data` by contrast is constant-cost (6 queries at 5 and at 200 steps):
  `StepSerializer.header_id` resolves to the `header_id_id` attname, so the FK is never
  dereferenced and there is no N+1 there.
* `get_prefix_list` (views.py:29, a copy of `resources/views.py:84`) indexes a 26-letter
  alphabet with the bit position of `acc`, so a large access mask raises `IndexError`
  outside any handler → HTML 500 (`test_prefix_mask_overflow_answers_html_500`).
* `Header`'s five date columns are `DateTimeField(blank=True)` — **not** nullable, no
  default, `auto_now*` commented out (models.py:17-24). No `datetime.min` and no
  `0001-01-01` sentinel exists anywhere in this app; the sentinel in this schema is
  `Step.start/stop = 1990-01-01T00:00`, written by `add-step`, the `create-header` copy
  path and `create-random-headers`.
"""

import csv
import io
import json
from datetime import datetime, timedelta, timezone
import uuid

import pytest
from django.db import IntegrityError, connection, transaction
from django.test import Client
from django.test.utils import CaptureQueriesContext

from runsheets.models import Group, Header, Step

API = "/api/"
VERBS = ("get", "post", "put", "patch", "delete")

# shared/views.py::authentication_failed, byte for byte.
AUTH_FAILED_BODY = ('{"detail":["Login credentials expired or not accepted! Please log out '
                    'and in again!"]}')
NOT_CONTROLLER_BODY = '{"detail":"Current account is not controller!"}'
NOT_SUPERUSER_BODY = '{"detail":"Current account is not superuser!"}'
OBJECT_NOT_FOUND_BODY = '{"detail":"Object not found!"}'
NOT_IN_DEBUG_BODY = '{"detail":"Not in debug mode!"}'
INSUFFICIENT_INPUT_BODY = '{"detail":"Insufficient input information!"}'
# prompt 14: the one refusal `UtilizationRequestSerializer` can produce.
INVALID_REPORT_BODY = '{"detail":"Invalid report input!"}'
HTML500 = "HTML500"  # stands for Django's "Server Error (500)" page

# The sentinel add-step / create-header(copy) / create-random-headers write into
# Step.start and Step.stop to mean "not started yet" (views.py:814-815, 153-154, 293-295).
SENTINEL = datetime(1990, 1, 1, tzinfo=timezone.utc)
SENTINEL_TEXT = "1990-01-01T00:00"

NOW = datetime(2026, 1, 15, 10, 30, tzinfo=timezone.utc)


# The 28 mounted paths and the verbs their view classes implement (measured, and
# re-derived from the URLconf by test_verb_table_is_pinned).
EXPECTED_VERB_TABLE = {
    "create-header": ("put",),
    "create-random-headers": ("put",),
    "get-headers": ("put",),
    "update-header": ("put",),
    "edit-header": ("post",),
    "delete-header": ("post",),
    "add-group": ("post",),
    "edit-groups": ("put",),
    "delete-group": ("post",),
    "add-step": ("post",),
    "edit-step": ("post",),
    "startstop-step": ("post",),
    "cancelstart-step": ("post",),
    "add-note": ("post",),
    "delete-note": ("post",),
    "delete-step": ("post",),
    "move-step": ("post",),
    "get-runsheet-data": ("put",),
    "reassign-header": ("post",),
    "get-utilization-data": ("put",),
    "get-runsheets-backup-status": ("get",),
    "create-runsheets-internal-backup": ("get",),
    "create-runsheets-external-backup": ("get",),
    "download-runsheets-external-backup": ("get", "put"),
    "upload-runsheets-external-backup": ("get", "put"),
    "restore-runsheets-backup": ("put",),
    "get-runsheets-backup-event-log-data": ("get",),
    "clear-runsheets-backup-event-log-data": ("get",),
}

BACKUP_ROUTES = tuple(route for route in EXPECTED_VERB_TABLE if "backup" in route)

# route -> (verb, user, staff, superuser) for a body of `{}`. Each value is
# (status_code, marker), marker being either HTML500 or the exact JSON body. The
# anonymous column is uniform (see test_anonymous_wall) and left out here.
MISSING_KEY_TABLE = {
    "add-group": ("post", (500, HTML500), (500, HTML500), (500, HTML500)),
    "add-note": ("post", (500, HTML500), (500, HTML500), (500, HTML500)),
    "add-step": ("post", (500, HTML500), (500, HTML500), (500, HTML500)),
    "cancelstart-step": ("post", (404, OBJECT_NOT_FOUND_BODY), (404, OBJECT_NOT_FOUND_BODY),
                         (404, OBJECT_NOT_FOUND_BODY)),
    "create-header": ("put", (500, HTML500), (500, HTML500), (500, HTML500)),
    "create-random-headers": ("put", (403, NOT_SUPERUSER_BODY), (403, NOT_SUPERUSER_BODY),
                              (500, NOT_IN_DEBUG_BODY)),
    "delete-group": ("post", (404, '{"detail":"Group object not found!"}'),
                     (404, '{"detail":"Group object not found!"}'),
                     (404, '{"detail":"Group object not found!"}')),
    "delete-header": ("post", (500, HTML500), (500, HTML500), (500, HTML500)),
    "delete-note": ("post", (500, HTML500), (500, HTML500), (500, HTML500)),
    "delete-step": ("post", (404, '{"detail":"Step object not found!"}'),
                    (404, '{"detail":"Step object not found!"}'),
                    (404, '{"detail":"Step object not found!"}')),
    "edit-groups": ("put", (500, HTML500), (500, HTML500), (500, HTML500)),
    "edit-header": ("post", (500, HTML500), (500, HTML500), (500, HTML500)),
    "edit-step": ("post", (500, HTML500), (500, HTML500), (500, HTML500)),
    "get-headers": ("put", (500, HTML500), (500, HTML500), (500, HTML500)),
    "get-runsheet-data": ("put", (404, OBJECT_NOT_FOUND_BODY), (404, OBJECT_NOT_FOUND_BODY),
                          (404, OBJECT_NOT_FOUND_BODY)),
    "get-utilization-data": ("put", (403, NOT_CONTROLLER_BODY), (404, INSUFFICIENT_INPUT_BODY),
                             (404, INSUFFICIENT_INPUT_BODY)),
    "move-step": ("post", (500, HTML500), (500, HTML500), (500, HTML500)),
    "reassign-header": ("post", (500, HTML500), (500, HTML500), (500, HTML500)),
    "startstop-step": ("post", (404, OBJECT_NOT_FOUND_BODY), (404, OBJECT_NOT_FOUND_BODY),
                       (404, OBJECT_NOT_FOUND_BODY)),
    "update-header": ("put", (404, OBJECT_NOT_FOUND_BODY), (404, OBJECT_NOT_FOUND_BODY),
                      (404, OBJECT_NOT_FOUND_BODY)),
}


def route_patterns():
    from runsheets.urls import urlpatterns

    return [str(pattern.pattern) for pattern in urlpatterns]


def view_classes():
    """The view class mounted on each declared path, straight out of the URLconf."""
    from runsheets.urls import urlpatterns

    return {str(pattern.pattern): pattern.callback.view_class for pattern in urlpatterns}


def implemented_verbs(view_class):
    return tuple(verb for verb in VERBS if getattr(view_class, verb, None))


ROUTE_VERBS = {route: implemented_verbs(cls) for route, cls in view_classes().items()}
ROUTE_VERB_ROWS = [(route, verb) for route, verbs in sorted(ROUTE_VERBS.items())
                   for verb in verbs]


def make_header(code=1, owner="opn", prefix="A", state=0, **overrides):
    """A `Header` row with every date supplied by hand.

    `Header`'s date columns are `blank=True` but **not** nullable and have no default
    (models.py:17-24), so no row can be created without them - which is exactly why every
    view computes them itself.
    """
    from runsheets.models import Header

    fields = dict(code=code, title=f"title{code}", prefix=prefix, name=owner, state=state,
                  created=NOW, last_update=NOW, earliest_date=NOW, completion_date=NOW,
                  activation_date=NOW, filenames={})
    fields.update(overrides)
    return Header.objects.create(**fields)


def make_step(header, previous_id=0, **overrides):
    """A `Step` row in the state `add-step` leaves a new step in (sentinel start/stop)."""
    from runsheets.models import Step

    fields = dict(header_id=header, previous_id=previous_id, process_category="cat",
                  process_recipe="rec", prefix=header.prefix, start=SENTINEL, stop=SENTINEL)
    fields.update(overrides)
    return Step.objects.create(**fields)


def put_json(client, route, body):
    return client.put(API + route, data=json.dumps(body), content_type="application/json")


def get_json(client, route):
    return client.get(API + route)


def post_json(client, route, body):
    return client.post(API + route, data=json.dumps(body), content_type="application/json")


def body_of(response):
    return response.content.decode("utf-8", "replace")


def marker_of(response):
    """HTML500 for Django's error page, else the exact response body."""
    text = body_of(response)
    if response.status_code == 500 and ("Server Error (500)" in text or "<!DOCTYPE" in text):
        return HTML500
    return text


@pytest.fixture
def media_root(tmp_path, settings):
    """The 8 backup routes write under MEDIA_ROOT; keep them out of the repository."""
    root = tmp_path / "media"
    root.mkdir()
    settings.MEDIA_ROOT = root
    return root


@pytest.fixture
def draft_header():
    """A draft sheet owned by `opn` (`user_open`: no prefix restriction in DB or claims)."""
    return make_header(code=1, owner="opn", state=0)


# --------------------------------------------------------------------------------------
# 1. Surface: which paths exist, which verbs they answer, and what an unimplemented verb
#    costs. All three are cheap and are the first thing a split can break.
# --------------------------------------------------------------------------------------

def test_urlconf_mounts_exactly_the_28_measured_paths():
    routes = route_patterns()

    assert len(routes) == 28, f"runsheets/urls.py now mounts {len(routes)} paths: {routes}"
    assert len(set(routes)) == len(routes), "a path is mounted twice"
    assert set(routes) == set(EXPECTED_VERB_TABLE), (
        "route set changed; added: "
        f"{sorted(set(routes) - set(EXPECTED_VERB_TABLE))} removed: "
        f"{sorted(set(EXPECTED_VERB_TABLE) - set(routes))}"
    )


def test_verb_table_is_pinned():
    """A verb added/removed/renamed in a view has to be justified here."""
    assert ROUTE_VERBS == EXPECTED_VERB_TABLE, {
        route: (got, EXPECTED_VERB_TABLE.get(route))
        for route, got in ROUTE_VERBS.items() if got != EXPECTED_VERB_TABLE.get(route)
    }


def test_no_route_responds_to_delete():
    """`runsheets` deletes through `PUT`/`POST` bodies; nothing is a real DELETE route."""
    assert not [route for route, verbs in ROUTE_VERBS.items() if "delete" in verbs]


def test_one_class_answers_both_backup_download_and_upload_paths():
    """`ExternalBackupView` is mounted twice and carries both verbs on each path."""
    classes = view_classes()

    assert classes["download-runsheets-external-backup"] is classes[
        "upload-runsheets-external-backup"]


@pytest.mark.parametrize("route, verb", [
    ("get-headers", "delete"), ("get-headers", "post"),
    ("add-group", "put"), ("add-group", "delete"),
    ("edit-header", "put"), ("delete-step", "get"),
])
@pytest.mark.django_db
def test_unimplemented_verb_answers_405_before_authentication(resource_users, client_for,
                                                             route, verb):
    """DRF resolves the handler first, so a wrong verb never reaches the cookie check.

    A split that mounts the same class on the wrong verb shows up here, and it is the
    one place where an anonymous caller gets a non-401 answer.
    """
    anonymous = Client(raise_request_exception=False)
    body = {} if verb == "get" else json.dumps({})
    response = getattr(anonymous, verb)(API + route, data=body,
                                        content_type="application/json")

    assert response.status_code == 405
    assert body_of(response) == f'{{"detail":"Method \\"{verb.upper()}\\" not allowed."}}'

    logged_in = getattr(client_for(resource_users["user_open"]), verb)(
        API + route, data={} if verb == "get" else json.dumps({}),
        content_type="application/json")
    assert logged_in.status_code == 405

# --------------------------------------------------------------------------------------
# 2. The anonymous wall and the privilege claims.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize("route, verb", ROUTE_VERB_ROWS)
def test_anonymous_wall(route, verb):
    """All 30 route/verb rows answer the hand-built 401 of `authentication_failed()`."""
    anonymous = Client(raise_request_exception=False)
    response = getattr(anonymous, verb)(API + route, data={} if verb == "get" else "{}",
                                        content_type="application/json")

    assert response.status_code == 401, (route, verb, body_of(response)[:200])
    assert body_of(response) == AUTH_FAILED_BODY


@pytest.mark.django_db
@pytest.mark.parametrize("route", sorted(BACKUP_ROUTES))
def test_backup_routes_are_superuser_only(resource_users, client_for, route):
    """`stf` is not enough: only `spr` passes, and the check is the claim, not the row."""
    verb = ROUTE_VERBS[route][0]
    user = getattr(client_for(resource_users["user_open"]), verb)(API + route)
    staff = getattr(client_for(resource_users["controller"]), verb)(API + route)

    assert (user.status_code, body_of(user)) == (403, NOT_SUPERUSER_BODY)
    assert (staff.status_code, body_of(staff)) == (403, NOT_SUPERUSER_BODY), (
        "is_staff=True must not be enough for the backup routes")


@pytest.mark.django_db
def test_create_random_headers_is_superuser_only_and_debug_gated(resource_users, client_for):
    """403 for user and staff; the superuser then hits the `settings.DEBUG` guard."""
    user = put_json(client_for(resource_users["user_open"]), "create-random-headers", {})
    staff = put_json(client_for(resource_users["controller"]), "create-random-headers", {})
    superuser = put_json(client_for(resource_users["controller"], spr=True),
                         "create-random-headers", {})

    assert (user.status_code, body_of(user)) == (403, NOT_SUPERUSER_BODY)
    assert (staff.status_code, body_of(staff)) == (403, NOT_SUPERUSER_BODY)
    # settings.DEBUG is False under the test flavour; the guard answers 500, not 4xx.
    assert (superuser.status_code, body_of(superuser)) == (500, NOT_IN_DEBUG_BODY)


@pytest.mark.django_db
def test_get_utilization_data_needs_the_controller_claim_not_superuser(resource_users,
                                                                       client_for):
    """`check_authentication_staff` reads `stf`; a superuser without it is still refused."""
    user = put_json(client_for(resource_users["user_open"]), "get-utilization-data", {})
    staff = put_json(client_for(resource_users["controller"]), "get-utilization-data", {})
    superuser_only = put_json(client_for(resource_users["user_open"], spr=True),
                              "get-utilization-data", {})

    assert (user.status_code, body_of(user)) == (403, NOT_CONTROLLER_BODY)
    assert (superuser_only.status_code, body_of(superuser_only)) == (403, NOT_CONTROLLER_BODY)
    # staff passes the guard and then the input check (`month`/`year` missing).
    assert (staff.status_code, body_of(staff)) == (404, INSUFFICIENT_INPUT_BODY)


@pytest.mark.django_db
def test_expired_or_foreign_cookie_fails_closed(resource_users, session_headers, settings):
    """A signed-but-expired token and a token signed with another key both give the 401."""
    import jwt

    header = make_header(code=97, owner="opn")
    expired = session_headers(resource_users["user_open"], exp=0)
    response = put_json(Client(headers=expired, raise_request_exception=False),
                        "get-runsheet-data", header.code)
    assert (response.status_code, body_of(response)) == (401, AUTH_FAILED_BODY)

    payload = {"id": str(resource_users["user_open"].id), "tag": "opn",
               "exp": datetime.now(timezone.utc).timestamp() + 3600,
               "stf": False, "spr": False, "res": False, "acc": 0}
    forged = {"Cookie": f"{settings.HTTP_ONLY_COOKIE}=" + jwt.encode(
        payload, "not-the-secret-key", algorithm="HS256")}
    response = put_json(Client(headers=forged, raise_request_exception=False),
                        "get-runsheet-data", header.code)
    assert (response.status_code, body_of(response)) == (401, AUTH_FAILED_BODY)


# --------------------------------------------------------------------------------------
# 3. Missing keys: what a well-formed but useless body does today. 12 of the 28 routes
#    answer a bare HTML 500 because the KeyError is raised outside the view's try block.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize("route", sorted(MISSING_KEY_TABLE))
def test_empty_json_body_answers_todays_missing_key_behaviour(resource_users, client_for,
                                                             route):
    """Pinned so a split that adds (or accidentally removes) input validation is noticed.

    These are defects, not design: a missing key must not be a 500. They are recorded in
    `docs/api/runsheets.md` §4 and are the reason prompt 12/13 cannot "just" restructure
    the try/except blocks without a decision.
    """
    verb, user_expect, staff_expect, super_expect = MISSING_KEY_TABLE[route]
    levels = {"user": client_for(resource_users["user_open"]),
              "staff": client_for(resource_users["controller"]),
              "super": client_for(resource_users["controller"], spr=True)}
    expects = {"user": user_expect, "staff": staff_expect, "super": super_expect}

    for name, client in levels.items():
        response = getattr(client, verb)(API + route, data=json.dumps({}),
                                         content_type="application/json")
        status_code, marker = expects[name]
        assert (response.status_code, marker_of(response)) == (status_code, marker), (
            route, name, response.status_code, marker_of(response)[:200])


@pytest.mark.django_db
def test_twelve_routes_answer_html_500_for_a_missing_key():
    """The count itself is contract: prompt 13 should lower it deliberately, not silently."""
    html_routes = sorted(route for route, row in MISSING_KEY_TABLE.items() if HTML500 in row[1])

    assert len(html_routes) == 12, html_routes
    assert {"add-group", "add-note", "add-step", "create-header", "delete-header",
            "delete-note", "edit-groups", "edit-header", "edit-step", "get-headers",
            "move-step", "reassign-header"} == set(html_routes)


# --------------------------------------------------------------------------------------
# 4. Response shapes and ordering. This is what the Angular client parses; a split must
#    keep the key sets, the key order of the composite payload and the row orderings.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_get_runsheet_data_shape_key_order_and_orderings(resource_users, client_for):
    """The composite payload, its exact key order, and every ordering guarantee."""
    from runsheets.models import Group

    header = make_header(code=11, owner="opn", state=0)
    # Insertion order deliberately differs from the alphabetical order of the labels.
    for label in ("z", "a", "m"):
        Group.objects.create(header_id=header, label=label, size=1)
    for previous_id in (2, 0, 1):
        make_step(header, previous_id=previous_id)

    response = put_json(client_for(resource_users["user_open"]), "get-runsheet-data", 11)
    data = json.loads(body_of(response))

    assert response.status_code == 200
    assert list(data.keys()) == ["header", "groups", "steps", "categories", "recipes",
                                 "sampletypes"]
    assert list(data["header"].keys()) == [
        "prefix", "title", "id", "code", "name", "created", "activation_date", "last_update",
        "earliest_date", "completion_date", "budget_code", "involved", "state", "priority",
        "description", "filenames"]
    # groups: insertion order (`order_by('id')`), not label order (utils.py:156 relies on it)
    assert [group["label"] for group in data["groups"]] == ["z", "a", "m"]
    assert list(data["groups"][0].keys()) == ["id", "label", "header_id", "description",
                                              "sample_type", "size", "prefix"]
    # steps: previous_id order (views.py:1231)
    assert [step["previous_id"] for step in data["steps"]] == [0, 1, 2]
    # header_id serialises to the FK's UUID string, taken from the attname: no extra hop
    assert data["steps"][0]["header_id"] == str(header.id)
    # dates come back in the "%Y-%m-%dT%H:%M" format the serializers declare
    assert data["header"]["created"] == "2026-01-15T10:30"
    assert data["steps"][0]["start"] == SENTINEL_TEXT


@pytest.mark.django_db
def test_get_runsheet_data_filters_inactive_resources_and_honours_the_prefix_claim(
        resource_users, client_for):
    """`categories`/`recipes`/`sampletypes` come from `resources` and are `active=True` only."""
    from resources.models import ProcessCategory, ProcessRecipe, SampleType

    make_header(code=12, owner="opn", prefix="A")
    keep = ProcessCategory.objects.create(name="keep")
    ProcessCategory.objects.create(name="gone", active=False)
    ProcessRecipe.objects.create(category_id=keep, name="rec")
    ProcessRecipe.objects.create(category_id=keep, name="rec-gone", active=False)
    SampleType.objects.create(name="st", unit="u")
    SampleType.objects.create(name="st-gone", unit="u", active=False)

    client = client_for(resource_users["user_open"])
    data = json.loads(body_of(put_json(client, "get-runsheet-data", 12)))

    assert [row["name"] for row in data["categories"]] == ["keep"]
    assert [row["name"] for row in data["recipes"]] == ["rec"]
    assert [row["name"] for row in data["sampletypes"]] == ["st"]

    # A prefix claim that does not include 'A' refuses the sheet (the claim decides, not
    # the `User` row: `user_open` has restrict_access=False in the database).
    restricted = client_for(resource_users["user_open"], res=True, acc=0b010)
    response = put_json(restricted, "get-runsheet-data", 12)
    assert (response.status_code, body_of(response)) == (
        403, '{"detail":"Access denied because of experiment sheet prefix!"}')


@pytest.mark.django_db
def test_prefix_mask_overflow_answers_html_500(resource_users, client_for):
    """`get_prefix_list` indexes A-Z with the bit index; a huge mask escapes every handler."""
    make_header(code=13, owner="opn")
    client = client_for(resource_users["user_open"], res=True, acc=2 ** 26)

    response = put_json(client, "get-runsheet-data", 13)

    assert (response.status_code, marker_of(response)) == (500, HTML500)


@pytest.mark.django_db
def test_get_runsheet_data_query_cost_is_constant(resource_users, client_for):
    """6 queries whatever the step count - `StepSerializer` never dereferences the FK.

    Measured at 5 and at 200 steps (6 queries each) to prove the absence of an N+1 here;
    the two renumbering routes are pinned in
    test_delete_step_renumbers_the_whole_sheet_in_one_batched_update and
    test_move_step_is_positional_and_rewrites_every_row.
    """
    small = make_header(code=14, owner="opn")
    for previous_id in range(5):
        make_step(small, previous_id=previous_id)
    big = make_header(code=15, owner="opn")
    Step = _step_model()
    Step.objects.bulk_create([
        Step(header_id=big, previous_id=i, process_category="cat", process_recipe="rec",
             prefix="A", start=SENTINEL, stop=SENTINEL) for i in range(200)])

    client = client_for(resource_users["user_open"])
    costs = {}
    for code in (14, 15):
        put_json(client, "get-runsheet-data", code)  # warm any plan cache
        with CaptureQueriesContext(connection) as context:
            response = put_json(client, "get-runsheet-data", code)
        assert response.status_code == 200
        costs[code] = len(context)

    assert costs[14] == costs[15] == 6, costs


def _step_model():
    from runsheets.models import Step

    return Step

# --------------------------------------------------------------------------------------
# 5. JSON columns: notes, stop_groups, custom_settings, filenames. Every write path of
#    the app double-encodes two of them; the client has to undo it. Pinned, not fixed.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_notes_round_trip_is_double_encoded(resource_users, client_for):
    """`add-note`/`delete-note` store `json.dumps(...)` into a JSONField (views.py:1007).

    Consequences pinned: the column holds a JSON *string* (`jsonb_typeof` = 'string', so a
    `@>` / `jsonb_array_length` query on notes can never work), the API hands the same
    string back to the client, and `delete-note` on a step whose notes were written by the
    ORM (a real array) answers 400 `JSON storage error!` because `json.loads` of a list is
    not the shape it expects.
    """
    from runsheets.models import Step

    header = make_header(code=16, owner="opn")
    step = make_step(header, previous_id=0)

    response = post_json(client_for(resource_users["user_open"]), "add-note",
                         {"id": str(step.id), "note_text": "first <b>note</b>"})
    assert response.status_code == 200
    # The view's return value is the string, so the client receives a JSON-encoded string.
    decoded_once = json.loads(body_of(response))
    assert isinstance(decoded_once, str)
    notes = json.loads(decoded_once)
    assert notes[0]["text"] == "first note"          # HTML stripped (views.py:978)
    assert notes[0]["name"] == "opn"

    stored = Step.objects.get(id=step.id).notes
    assert isinstance(stored, str), "the ORM gives back a str, not a list"

    with connection.cursor() as cursor:
        cursor.execute("SELECT jsonb_typeof(notes) FROM runsheets_step WHERE id = %s",
                       (step.id,))
        assert cursor.fetchone()[0] == "string"

    # A note written the sane way (a real JSON array) breaks the delete path.
    Step.objects.filter(id=step.id).update(notes=[{"name": "opn", "user_id": "x",
                                                   "text": "array note"}])
    response = post_json(client_for(resource_users["user_open"]), "delete-note",
                         {"id": str(step.id), "note_index": 0})
    assert (response.status_code, body_of(response)) == (400, '{"detail":"JSON storage error!"}')


@pytest.mark.django_db
def test_stop_groups_written_by_startstop_step_is_a_json_string(resource_users, client_for):
    """`select_group_flags` returns a string and it is stored verbatim.

    Prompt 14: the group selection is one shared implementation now
    (`runsheets/group_selection.py`), and the shared one reads the **scheduler**, which
    is authoritative. `selection_method == 2` therefore means the **odd** positions of
    the id-ordered group list - `groups.iloc[1::2]`, `scheduling/utils.py` - and not the
    even ones the deleted `runsheets/utils.py` copy used. Prompt 13's pin below recorded
    that copy's reading; it is rewritten with it, and the parity table itself is pinned by
    `tests/test_runsheets_utilization.py::test_group_selection_parity_matches_the_scheduler`.
    """
    from runsheets.models import Group, Step

    header = make_header(code=17, owner="opn", state=1)  # active sheet: step start/stop allowed
    Group.objects.create(header_id=header, label="A", size=3)
    Group.objects.create(header_id=header, label="B", size=4)
    step = make_step(header, previous_id=0, groups=True, selection_method=2)  # odd positions

    client = client_for(resource_users["user_open"])
    assert post_json(client, "startstop-step", str(step.id)).status_code == 200   # start
    response = post_json(client, "startstop-step", str(step.id))                   # stop
    assert response.status_code == 200
    assert json.loads(body_of(response))[0]["operator_stop"] == "opn"

    stored = Step.objects.get(id=step.id).stop_groups
    assert isinstance(stored, str)
    with connection.cursor() as cursor:
        cursor.execute("SELECT jsonb_typeof(stop_groups) FROM runsheets_step WHERE id = %s",
                       (step.id,))
        assert cursor.fetchone()[0] == "string"

    # selection_method 2 = odd positions of the id-ordered group list (the scheduler's
    # reading; see the docstring). The ORM has already peeled the JSON document off the
    # column, so one decode is enough here; through the API the same value arrives as a
    # string and the client needs two.
    assert json.loads(stored) == [{"label": "B", "description": "", "sample_type": "",
                                   "size": 4}]


@pytest.mark.django_db
def test_custom_settings_and_filenames_are_not_double_encoded(resource_users, client_for):
    """The other two JSON columns keep their type: the double encoding is per write path."""
    from runsheets.models import Step

    header = make_header(code=18, owner="opn", filenames={"a.txt": "link"})
    step = make_step(header, previous_id=0, custom_settings=[{"field": "x"}])

    assert Step.objects.get(id=step.id).custom_settings == [{"field": "x"}]
    data = json.loads(body_of(put_json(client_for(resource_users["user_open"]),
                                       "get-runsheet-data", 18)))
    assert data["header"]["filenames"] == {"a.txt": "link"}
    assert data["steps"][0]["custom_settings"] == [{"field": "x"}]



# --------------------------------------------------------------------------------------
# 6. create-header / get-headers: the two routes the sheet list lives on, plus the
#    server-owned dates.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_create_header_chooses_code_dates_and_owner_itself(resource_users, client_for):
    """The view ignores client-supplied `code`/`name`/dates and derives all of them.

    `earliest_date` is "nearest hour, one hour ahead" and `completion_date` is that plus a
    day (views.py:97-98, 180-184); `created`/`last_update`/`activation_date` are the same
    minute-truncated now.
    """
    from runsheets.models import Header

    make_header(code=7, owner="opn")
    client = client_for(resource_users["user_open"])
    response = put_json(client, "create-header", {
        "code_copy": 0, "copy_notes": False, "title": "brand new", "prefix": "A",
        "code": 999, "name": "evil", "state": 3,
        "created": "2000-01-01T00:00", "activation_date": "2000-01-01T00:00",
        "earliest_date": "2000-01-01T00:00", "completion_date": "2000-01-01T00:00",
        "last_update": "2000-01-01T00:00", "filenames": {"x": "y"}})

    assert response.status_code == 200, body_of(response)[:300]
    assert body_of(response) == "8"

    header = Header.objects.get(code=8)
    assert header.name == "opn" and header.state == 0 and header.priority == 1
    assert header.budget_code == "" and header.involved == "" and header.description == ""
    assert header.filenames == {}
    assert header.created.second == 0 and header.created.microsecond == 0
    assert header.last_update == header.created == header.activation_date
    assert header.earliest_date == header.created.replace(minute=0) + timedelta(hours=1)
    assert header.completion_date == header.earliest_date + timedelta(days=1)


@pytest.mark.django_db
def test_create_header_copy_resets_the_run_but_not_the_layout(resource_users, client_for):
    """`code_copy` duplicates groups and steps; the copy path decides what is reset."""
    from runsheets.models import Group, Header, Step

    original = make_header(code=20, owner="opn", state=1, title="original")
    Group.objects.create(header_id=original, label="A", size=5)
    Group.objects.create(header_id=original, label="B", size=7)
    make_step(original, previous_id=0,
              notes=json.dumps([{"name": "opn", "user_id": "x", "text": "keep me"}]))
    make_step(original, previous_id=1, operator_start="opn", operator_stop="opn",
              start=datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 1, 5, 10, 0, tzinfo=timezone.utc))
    client = client_for(resource_users["user_open"])

    response = put_json(client, "create-header", {"code_copy": 20, "copy_notes": False,
                                                  "title": "copy", "prefix": "A"})
    assert response.status_code == 200, body_of(response)[:300]
    assert body_of(response) == "21"

    copy = Header.objects.get(code=21)
    assert copy.state == 0 and copy.name == "opn" and copy.title == "copy"
    labels = [group.label for group in Group.objects.filter(header_id=copy).order_by("id")]
    assert labels == ["A", "B"]
    steps = list(Step.objects.filter(header_id=copy).order_by("previous_id"))
    assert len(steps) == 2
    # a copy is always unstarted: sentinel dates, empty operator names, no finished step
    assert all(step.start == SENTINEL and step.stop == SENTINEL
               and step.operator_start == "" and step.operator_stop == "" for step in steps)
    # copy_notes=False empties notes; notes are *not* re-keyed to the copying user
    assert steps[0].notes == ""
    assert steps[1].process_recipe == "rec"

    response = put_json(client, "create-header", {"code_copy": 20, "copy_notes": True,
                                                  "title": "with notes", "prefix": "A"})
    assert response.status_code == 200
    with_notes = Step.objects.get(header_id=Header.objects.get(code=22).id, previous_id=0)
    assert json.loads(with_notes.notes)[0]["text"] == "keep me"

    response = put_json(client, "create-header", {"code_copy": 4242, "copy_notes": False,
                                                  "title": "nope", "prefix": "A"})
    assert (response.status_code, body_of(response)) == (
        404, '{"detail":"Object to be copied not found!"}')


@pytest.mark.django_db
def test_create_header_prefix_guard_uses_the_claim(resource_users, client_for):
    """`res`/`acc` decide which prefixes may be created; the body's prefix is checked."""
    client = client_for(resource_users["user_open"], res=True, acc=0b001)
    allowed = put_json(client, "create-header", {"code_copy": 0, "copy_notes": False,
                                                 "title": "ok", "prefix": "A"})
    refused = put_json(client, "create-header", {"code_copy": 0, "copy_notes": False,
                                                 "title": "no", "prefix": "B"})

    assert allowed.status_code == 200
    assert (refused.status_code, body_of(refused)) == (
        403, '{"detail":"Access denied because of experiment sheet prefix!"}')


@pytest.mark.django_db
def test_get_headers_needs_all_six_keys_and_paginates_by_code_desc(resource_users, client_for):
    """`{}` is an HTML 500 here; with all keys the envelope is exactly two keys."""
    for code in range(1, 6):
        # code 5 gets state 2 so that `filter_state` (state__lte=1) has something to drop.
        make_header(code=code, owner="opn", state=2 if code == 5 else 0,
                    title=f"title{code}", description="needle" if code == 3 else "")
    client = client_for(resource_users["user_open"])
    body = {"page_number": 1, "page_size": 3, "search": "", "filter_state": False,
            "filter_age": False, "filter_user": False}

    response = put_json(client, "get-headers", body)
    assert response.status_code == 200
    data = json.loads(body_of(response))
    assert list(data.keys()) == ["data", "num_pages"]
    assert data["num_pages"] == 2
    assert [row["code"] for row in data["data"]] == [5, 4, 3]      # order_by('-code')
    assert list(data["data"][0].keys()) == ["prefix", "title", "code", "name", "state",
                                            "last_update"]

    # Out-of-range page numbers clamp instead of erroring; filter_state drops state > 1.
    page_two = json.loads(body_of(put_json(client, "get-headers", {**body,
                                                                   "page_number": 2})))
    assert [row["code"] for row in page_two["data"]] == [2, 1]
    far = json.loads(body_of(put_json(client, "get-headers", {**body, "page_number": 99})))
    assert [row["code"] for row in far["data"]] == [2, 1]
    not_an_int = json.loads(body_of(put_json(client, "get-headers",
                                             {**body, "page_number": "x"})))
    assert [row["code"] for row in not_an_int["data"]] == [5, 4, 3]
    active_only = json.loads(body_of(put_json(client, "get-headers",
                                              {**body, "filter_state": True})))
    assert [row["code"] for row in active_only["data"]] == [4, 3, 2]
    searched = json.loads(body_of(put_json(client, "get-headers", {**body,
                                                                   "search": "needle"})))
    assert [row["code"] for row in searched["data"]] == [3]
    mine = json.loads(body_of(put_json(client, "get-headers", {**body, "filter_user": True})))
    assert [row["code"] for row in mine["data"]] == [5, 4, 3]

    restricted = client_for(resource_users["user_open"], res=True, acc=0b010)
    hidden = json.loads(body_of(put_json(restricted, "get-headers", body)))
    # `Paginator.num_pages` is 1 even for an empty list, so the envelope says one page.
    assert hidden["data"] == [] and hidden["num_pages"] == 1


# --------------------------------------------------------------------------------------
# 7. The write guards: draft state, ownership, prefix. Parametrised because the seven
#    routes spell the same three checks in the same order (owner, state, prefix).
# --------------------------------------------------------------------------------------

DRAFT_BODY = '{"detail":"Experiment sheet is not in draft mode!"}'
NOT_OWNER_BODY = '{"detail":"Not owner of experiment sheet!"}'
PREFIX_BODY = '{"detail":"Access denied because of experiment sheet prefix!"}'

# The seven routes that guard a layout change with owner + draft state + prefix.
LAYOUT_ROUTES = ("add-group", "delete-group", "delete-step", "edit-groups", "edit-step",
                 "move-step", "add-step")


def guard_bodies(header, group, step, recipe_id):
    """One minimal body per route that reaches the draft check, keyed by route name."""
    return {
        "add-group": {"header_id": str(header.id), "label": "n", "size": 1},
        "edit-groups": [{"id": group.id, "header_id": str(header.id), "label": "y"}],
        "delete-group": group.id,
        "add-step": {"header_id": str(header.id), "selected_recipe_id": str(recipe_id)},
        "edit-step": {"id": step.id, "tool_needed": True},
        "delete-step": step.id,
        "move-step": [step.id, 1],
    }


@pytest.fixture
def guarded_rows(resource_rows):
    """A sheet plus the group/step/recipe the write routes need."""
    from runsheets.models import Group

    header = make_header(code=30, owner="opn", state=0)
    group = Group.objects.create(header_id=header, label="A", size=2)
    step = make_step(header, previous_id=0)
    return {"header": header, "group": group, "step": step,
            "recipe_id": resource_rows["recipes"]["Root"].id}


@pytest.mark.django_db
@pytest.mark.parametrize("route", LAYOUT_ROUTES)
def test_draft_state_is_required_by_the_seven_layout_routes(resource_users, client_for,
                                                           guarded_rows, route):
    """`state != 0` answers 400 with the same body on all seven routes."""
    header = guarded_rows["header"]
    header.state = 1
    header.save()

    body = guard_bodies(header, guarded_rows["group"], guarded_rows["step"],
                        guarded_rows["recipe_id"])[route]
    verb = ROUTE_VERBS[route][0]
    response = getattr(client_for(resource_users["user_open"]), verb)(
        API + route, data=json.dumps(body), content_type="application/json")

    assert (response.status_code, body_of(response)) == (400, DRAFT_BODY), (route,
                                                                            body_of(response))


@pytest.mark.django_db
@pytest.mark.parametrize("route", LAYOUT_ROUTES)
def test_only_the_sheet_owner_may_edit_it(resource_users, client_for, guarded_rows, route):
    verb = ROUTE_VERBS[route][0]
    body = guard_bodies(guarded_rows["header"], guarded_rows["group"], guarded_rows["step"],
                        guarded_rows["recipe_id"])[route]

    response = getattr(client_for(resource_users["user_a"]), verb)(
        API + route, data=json.dumps(body), content_type="application/json")

    assert (response.status_code, body_of(response)) == (403, NOT_OWNER_BODY), (
        route, body_of(response))


@pytest.mark.django_db
@pytest.mark.parametrize("route", LAYOUT_ROUTES)
def test_prefix_claim_blocks_the_layout_routes(resource_users, client_for, guarded_rows,
                                              route):
    """The prefix check sits behind owner + state, so it is only reached when both pass."""
    verb = ROUTE_VERBS[route][0]
    body = guard_bodies(guarded_rows["header"], guarded_rows["group"], guarded_rows["step"],
                        guarded_rows["recipe_id"])[route]
    # `user_open` owns the sheet; the claim says "B only", the sheet is 'A'.
    client = client_for(resource_users["user_open"], res=True, acc=0b010)

    response = getattr(client, verb)(API + route, data=json.dumps(body),
                                     content_type="application/json")

    assert (response.status_code, body_of(response)) == (403, PREFIX_BODY), (route,
                                                                            body_of(response))



# --------------------------------------------------------------------------------------
# 8. add-step: the recipe snapshot. A step is a *copy* of a recipe plus its category's
#    capability flags; it is not linked to `resources` afterwards.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_add_step_snapshots_the_recipe_and_the_category_flags(resource_users, client_for,
                                                             resource_rows):
    from runsheets.models import Step
    from resources.models import ProcessCategory

    header = make_header(code=40, owner="opn", prefix="A")
    recipe = resource_rows["recipes"]["Child"]
    category = ProcessCategory.objects.get(id=recipe.category_id.id)

    first = post_json(client_for(resource_users["user_open"]), "add-step",
                      {"header_id": str(header.id), "selected_recipe_id": str(recipe.id)})
    assert first.status_code == 200, body_of(first)[:300]
    rows = json.loads(body_of(first))
    assert len(rows) == 1
    step = rows[0]

    # copied from the recipe (views.py:785-789, 810-816)
    assert step["process_recipe"] == recipe.name
    assert step["protocol"] == recipe.protocol
    assert step["time_fixed"] == "00:00:00"
    assert step["batch_size"] == recipe.batch_size
    assert step["custom_settings"] == [{"a": 1}]
    # copied from the category, and the "_needed" twins are initialised to the capability
    assert step["process_category"] == category.name
    assert step["tool"] == category.tool and step["tool_needed"] == category.tool
    assert step["operator"] == category.operator
    assert step["operator_needed"] == category.operator
    assert step["groups"] == category.groups and step["dependency"] == category.dependency
    assert step["time"] == category.time and step["chain"] == category.chain
    # server-owned: order, prefix, and the "not started" sentinel
    assert step["previous_id"] == 0 and step["prefix"] == "A"
    assert step["start"] == SENTINEL_TEXT and step["stop"] == SENTINEL_TEXT
    assert step["operator_start"] == "" and step["operator_stop"] == ""

    # a second add-step appends at the end, whatever the client claims about previous_id
    second = post_json(client_for(resource_users["user_open"]), "add-step",
                       {"header_id": str(header.id), "selected_recipe_id": str(recipe.id),
                        "previous_id": 0})
    rows = json.loads(body_of(second))
    assert [row["previous_id"] for row in rows] == [0, 1]
    assert Step.objects.filter(header_id=header).count() == 2


@pytest.mark.django_db
def test_add_step_of_a_recipe_in_a_restricted_category_is_refused(resource_users, client_for,
                                                                 category_tree):
    """`res` + a recipe in a category the caller may not see → 500 (`APIException`, 4xx-free)."""
    from resources.models import ProcessRecipe

    header = make_header(code=41, owner="ua", prefix="A")
    recipe = ProcessRecipe.objects.create(category_id=category_tree["Locked"],
                                         name="locked-recipe", protocol="do")
    # acc=0b001 admits prefix 'A' (so the sheet check passes) but not bit 2, which is
    # what the `Locked` category demands - the category check is what refuses here.
    client = client_for(resource_users["user_a"], res=True, acc=0b001)

    response = post_json(client, "add-step", {"header_id": str(header.id),
                                              "selected_recipe_id": str(recipe.id)})

    assert response.status_code == 500
    assert "No access to category" in body_of(response)


@pytest.mark.django_db
def test_step_cap_is_128_and_group_cap_is_52(resource_users, client_for):
    """Both caps count rows, not the caller's intent, and answer different statuses."""
    from runsheets.models import Group, Step

    header = make_header(code=42, owner="opn")
    Step.objects.bulk_create([
        Step(header_id=header, previous_id=i, process_category="cat", process_recipe="rec",
             prefix="A", start=SENTINEL, stop=SENTINEL) for i in range(128)])
    client = client_for(resource_users["user_open"])
    response = post_json(client, "add-step", {"header_id": str(header.id),
                                             "selected_recipe_id": "00000000-0000-0000-0000-000000000000"})
    assert (response.status_code, body_of(response)) == (
        400, '{"detail":"Maximum number of steps reached!"}')

    other = make_header(code=43, owner="opn")
    Group.objects.bulk_create([Group(header_id=other, label="g", size=1)
                               for _ in range(52)])
    response = post_json(client, "add-group", {"header_id": str(other.id), "label": "z",
                                              "size": 1})
    assert (response.status_code, body_of(response)) == (
        500, '{"detail":"Maximum number of groups reached!"}')



# --------------------------------------------------------------------------------------
# 9. Ordering and groups. `previous_id` is positional: every reorder renumbers the whole
#    run. Prompt 13 commit D batches that renumbering into two UPDATEs per sheet
#    (park-then-place, `runsheets/integrity.py`); the UPDATE-count pins below are
#    re-pinned with it, as their own docstrings required.
# --------------------------------------------------------------------------------------

def _step_order(header):
    return list(Step.objects.filter(header_id=header).order_by("previous_id"))


@pytest.mark.django_db
def test_move_step_is_positional_and_rewrites_every_row(resource_users, client_for):
    """`move-step` takes `[step_id, offset]`; positions are renumbered from zero.

    Prompt 13 commit D: the renumbering is batched (`runsheets/integrity.py`), and a
    3-step swap costs two UPDATEs however many rows the sheet holds - park the changed
    rows above the range, then write the finals, because PostgreSQL checks the unique
    index row by row inside a single statement and a one-statement permutation can
    violate it mid-statement.
    """
    header = make_header(code=50, owner="opn")
    for index in range(3):
        make_step(header, previous_id=index, process_recipe=f"r{index}")

    with CaptureQueriesContext(connection) as captured:
        moved = post_json(client_for(resource_users["user_open"]), "move-step",
                          [_step_order(header)[0].id, 2])
    assert moved.status_code == 200, body_of(moved)[:200]
    assert [step.process_recipe for step in _step_order(header)] == ["r1", "r2", "r0"]
    assert [step.previous_id for step in _step_order(header)] == [0, 1, 2]
    assert len([q["sql"] for q in captured.captured_queries
                if q["sql"].startswith('UPDATE "runsheets_step"')]) == 2

    # the response is the whole step list of the sheet, in the new order
    assert [row["process_recipe"] for row in json.loads(body_of(moved))] == ["r1", "r2", "r0"]

    out_of_range = post_json(client_for(resource_users["user_open"]), "move-step",
                             [_step_order(header)[2].id, 1])
    assert (out_of_range.status_code, body_of(out_of_range)) == (
        400, '{"detail":"Step movement is out of range!"}')


@pytest.mark.django_db
def test_finished_means_operator_stop_not_the_stop_date(resource_users, client_for):
    """`operator_stop` is the only "finished" marker for move/delete (views.py:1144, 1089).

    A row with a stop *date* but an empty `operator_stop` is still movable and deletable;
    a step whose `operator_stop` is set but whose `stop` is still the sentinel is not.
    """
    header = make_header(code=51, owner="opn")
    make_step(header, previous_id=0, process_recipe="r0")
    make_step(header, previous_id=1, process_recipe="stopped", operator_stop="opn")
    client = client_for(resource_users["user_open"])

    moved_finished = post_json(client, "move-step", [_step_order(header)[1].id, -1])
    assert (moved_finished.status_code, body_of(moved_finished)) == (
        400, '{"detail":"Step movement affecting finished step not allowed!"}')

    moved_over_finished = post_json(client, "move-step", [_step_order(header)[0].id, 1])
    assert (moved_over_finished.status_code, body_of(moved_over_finished)) == (
        400, '{"detail":"Step movement affecting finished step not allowed!"}')

    deleted_finished = post_json(client, "delete-step", _step_order(header)[1].id)
    assert (deleted_finished.status_code, body_of(deleted_finished)) == (
        400, '{"detail":"Deletion not allowed when step has already finished!"}')

    # date without operator: untouched by the guards
    dated = make_step(header, previous_id=2, process_recipe="dated",
                      stop=datetime(2026, 2, 1, 9, 0, tzinfo=timezone.utc))
    assert post_json(client, "delete-step", dated.id).status_code == 200




@pytest.mark.django_db
def test_delete_step_renumbers_the_whole_sheet_in_one_batched_update(resource_users, client_for):
    """The renumbering was an N+1 write; prompt 13 commit D batched it, exactly as this
    pin's own docstring required: 12 steps => the DELETE plus **two** batched UPDATEs
    of the 11 rows whose ordinal changed (park-then-place, `runsheets/integrity.py` -
    PostgreSQL checks the unique index row by row inside one statement, so a permutation
    written in a single UPDATE can violate it mid-statement).
    """
    header = make_header(code=52, owner="opn")
    for index in range(12):
        make_step(header, previous_id=index)

    with CaptureQueriesContext(connection) as captured:
        response = post_json(client_for(resource_users["user_open"]), "delete-step",
                               _step_order(header)[0].id)
    assert response.status_code == 200, body_of(response)[:200]
    updates = [q["sql"] for q in captured.captured_queries
               if q["sql"].startswith('UPDATE "runsheets_step"')]
    assert len(updates) == 2, f"expected two batched UPDATEs (park, then place), got {len(updates)}"
    assert [step.previous_id for step in _step_order(header)] == list(range(11))

@pytest.mark.django_db
def test_edit_step_accepts_only_the_twelve_whitelisted_keys(resource_users, client_for):
    """`edit-step` copies a fixed key list out of the body (views.py:840-847).

    Anything else - `notes`, a forged `previous_id`, `header_id`, `operator_stop`,
    `process_recipe` - is dropped before validation, so a client cannot write it here.
    The step carries `tool=True` so the whitelisted `tool_needed` flag is consistent
    with commit G's capability rule (a `*_needed` flag may not be switched on while its
    capability twin is off); the refusal half of that rule is pinned by
    `test_runsheets_steps.py::test_edit_step_refuses_a_needed_flag_without_its_capability`.
    """
    header = make_header(code=53, owner="opn")
    other = make_header(code=54, owner="opn")
    step = make_step(header, previous_id=0, protocol="old", tool=True)

    response = post_json(client_for(resource_users["user_open"]), "edit-step",
                        {"id": step.id, "tool_needed": True, "protocol": "new",
                         "notes": "[{\"text\": \"n\"}]", "previous_id": 7,
                         "header_id": str(other.id), "operator_stop": "opn",
                         "process_recipe": "forged"})
    assert response.status_code == 200, body_of(response)[:300]
    assert json.loads(body_of(response))["protocol"] == "new"

    step.refresh_from_db()
    assert step.tool_needed is True and step.protocol == "new"
    assert step.notes is None and step.previous_id == 0 and step.operator_stop == ""
    assert step.process_recipe == "rec" and step.header_id.id == header.id

    # a successful edit answers the single step, not the sheet's step list
    assert "previous_id" in json.loads(body_of(response))


@pytest.mark.django_db
def test_edit_step_refuses_dependency_and_chain_at_once(resource_users, client_for):
    header = make_header(code=56, owner="opn")
    make_step(header, previous_id=0)

    response = post_json(client_for(resource_users["user_open"]), "edit-step",
                        {"id": _step_order(header)[0].id, "dependency_needed": True,
                         "chain_needed": True})

    assert (response.status_code, body_of(response)) == (
        400, '{"detail":"Dependency and chain functions cannot both be active!"}')


@pytest.mark.django_db
def test_group_routes_shapes_batched_updates_and_selection_reset(resource_users, client_for):
    """`add-group`/`edit-groups` return *all* groups of the sheet, ordered by `id`.

    `delete-group` does not refuse a group that steps selected: it clears the selection of
    every step that has not finished (`views.py:711`), then deletes the row.
    """
    header = make_header(code=55, owner="opn")
    client = client_for(resource_users["user_open"])

    added = post_json(client, "add-group", {"header_id": str(header.id), "label": "A",
                                           "size": 5})
    assert added.status_code == 200, body_of(added)[:200]
    first = json.loads(body_of(added))
    assert isinstance(first, list) and len(first) == 1
    assert first[0]["label"] == "A" and first[0]["header_id"] == str(header.id)
    assert first[0]["prefix"] == "A" and first[0]["description"] == ""
    assert first[0]["sample_type"] == "" and first[0]["size"] == 5
    group_a = first[0]

    added = post_json(client, "add-group", {"header_id": str(header.id), "label": "B",
                                           "size": 7})
    assert [row["label"] for row in json.loads(body_of(added))] == ["A", "B"]
    group_b = json.loads(body_of(added))[1]

    # a step that selected group A by bit position; delete-group must clear it
    make_step(header, previous_id=0, groups=True, selection_method=1, selected_groups=1)

    # batched edit: one serializer.save() per row, so one UPDATE per row
    with CaptureQueriesContext(connection) as captured:
        edited = put_json(client, "edit-groups",
                          [{"id": group_a["id"], "header_id": str(header.id),
                            "label": "AA", "size": 5, "description": "d"},
                           {"id": group_b["id"], "header_id": str(header.id),
                            "label": "BB", "size": 7, "sample_type": "w"}])
    assert edited.status_code == 200, body_of(edited)[:200]
    assert [row["label"] for row in json.loads(body_of(edited))] == ["AA", "BB"]
    assert json.loads(body_of(edited))[0]["description"] == "d"
    assert json.loads(body_of(edited))[1]["sample_type"] == "w"
    assert len([q["sql"] for q in captured.captured_queries
                if q["sql"].startswith('UPDATE "runsheets_group"')]) == 2

    mixed = put_json(client, "edit-groups",
                     [{"id": group_a["id"], "header_id": str(header.id), "label": "X"},
                      {"id": group_b["id"], "header_id": str(uuid.uuid4()), "label": "Y"}])
    assert (mixed.status_code, body_of(mixed)) == (400, '{"detail":"Inconsistent data!"}')

    deleted = post_json(client, "delete-group", group_b["id"])
    assert deleted.status_code == 200, body_of(deleted)[:200]
    assert [row["label"] for row in json.loads(body_of(deleted))] == ["AA"]
    step = Step.objects.get(header_id=header)
    assert step.selection_method == 0 and step.selected_groups == 0


# --------------------------------------------------------------------------------------
# 10. Running a step. Neither `startstop-step` nor `cancelstart-step` checks ownership:
#     any session whose prefix claim admits the step may start, stop or undo it.
# --------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_startstop_step_is_a_three_state_toggle_without_ownership_check(resource_users,
                                                                       client_for):
    from runsheets.models import Group

    header = make_header(code=60, owner="opn", prefix="B")
    Group.objects.create(header_id=header, label="A", size=5)
    step = make_step(header, previous_id=0, groups=True, selection_method=1,
                     selected_groups=1)
    # a completely different person, with no claim of their own, drives the step
    other = client_for(resource_users["user_b"])

    started = post_json(other, "startstop-step", step.id)
    assert started.status_code == 200, body_of(started)[:200]
    row = json.loads(body_of(started))[0]
    assert row["operator_start"] == "ub" and row["operator_stop"] == ""
    assert row["start"] != SENTINEL_TEXT and row["stop"] == SENTINEL_TEXT

    stopped = post_json(other, "startstop-step", step.id)
    row = json.loads(body_of(stopped))[0]
    assert row["operator_stop"] == "ub" and row["stop"] != SENTINEL_TEXT
    # the group selection is frozen into `stop_groups`. The column holds a JSON *string*
    # (`jsonb_typeof = 'string'`), so the ORM hands back the inner text and the client
    # receives that text re-encoded once more: one decode for the ORM value, two for the
    # wire value if a client wants the list.
    stored = Step.objects.get(id=step.id).stop_groups
    assert isinstance(stored, str)
    assert json.loads(stored) == [{"label": "A", "description": "", "sample_type": "",
                                   "size": 5}]
    assert isinstance(row["stop_groups"], str)
    assert json.loads(row["stop_groups"]) == json.loads(stored)
    assert len(json.loads(body_of(stopped))) == 1

    # a third call changes nothing: both operator fields are filled, so every branch is skipped
    stop_date = Step.objects.get(id=step.id).stop
    again = post_json(other, "startstop-step", step.id)
    assert json.loads(body_of(again))[0]["operator_start"] == "ub"
    assert Step.objects.get(id=step.id).stop == stop_date


@pytest.mark.django_db
def test_cancelstart_step_only_undoes_a_started_but_unstopped_step(resource_users, client_for):
    header = make_header(code=61, owner="opn")
    started = make_step(header, previous_id=0, operator_start="opn",
                        start=datetime(2026, 2, 1, 8, 0, tzinfo=timezone.utc))
    done = make_step(header, previous_id=1, operator_start="opn", operator_stop="opn",
                     start=datetime(2026, 2, 1, 8, 0, tzinfo=timezone.utc),
                     stop=datetime(2026, 2, 1, 9, 0, tzinfo=timezone.utc))
    untouched = make_step(header, previous_id=2)
    client = client_for(resource_users["user_open"])

    cancelled = post_json(client, "cancelstart-step", started.id)
    assert cancelled.status_code == 200, body_of(cancelled)[:200]
    assert Step.objects.get(id=started.id).operator_start == ""
    # the start *date* is left where it was; only the operator name is cleared
    assert Step.objects.get(id=started.id).start == datetime(2026, 2, 1, 8, 0,
                                                             tzinfo=timezone.utc)

    post_json(client, "cancelstart-step", done.id)
    assert Step.objects.get(id=done.id).operator_start == "opn"
    post_json(client, "cancelstart-step", untouched.id)
    assert Step.objects.get(id=untouched.id).operator_start == ""

    assert len(json.loads(body_of(cancelled))) == 3
    assert (post_json(client, "cancelstart-step", 999999).status_code,
            body_of(post_json(client, "cancelstart-step", 999999))) == (
        404, '{"detail":"Object not found!"}')



# --------------------------------------------------------------------------------------
# 11. Notes. Both note routes skip the sheet-owner check that the step routes run first:
#     anybody logged in may annotate, and deletion is up to the author *or* the owner.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_add_note_accepts_any_session_and_stamps_the_author(resource_users, client_for):
    from runsheets.models import Step

    header = make_header(code=70, owner="opn")
    step = make_step(header, previous_id=0)
    stranger = client_for(resource_users["user_a"])

    first = post_json(stranger, "add-note", {"id": str(step.id), "note_text": "hello"})
    assert first.status_code == 200, body_of(first)[:200]
    notes = json.loads(json.loads(body_of(first)))
    assert notes == [{"name": "ua", "user_id": str(resource_users["user_a"].id),
                      "text": "hello"}]

    second = post_json(client_for(resource_users["user_open"]), "add-note",
                       {"id": str(step.id), "note_text": "second"})
    notes = json.loads(json.loads(body_of(second)))
    assert [note["name"] for note in notes] == ["ua", "opn"]
    # the view returns the *whole* stored value, so the response grows with every note
    assert Step.objects.get(id=step.id).notes == json.loads(body_of(second))

    # the draft/state column plays no role: an active sheet can still be annotated
    active = make_header(code=71, owner="opn", state=2)
    active_step = make_step(active, previous_id=0)
    assert post_json(client_for(resource_users["user_open"]), "add-note",
                     {"id": str(active_step.id), "note_text": "on an active sheet"}
                     ).status_code == 200


@pytest.mark.django_db
def test_note_routes_refusals(resource_users, client_for):
    header = make_header(code=72, owner="opn")
    step = make_step(header, previous_id=0)
    finished = make_step(header, previous_id=1, operator_stop="opn")
    client = client_for(resource_users["user_open"])

    assert (post_json(client, "add-note", {"id": str(step.id), "note_text": ""}).status_code,
            body_of(post_json(client, "add-note", {"id": str(step.id),
                                                   "note_text": ""}))) == (
        400, '{"detail":"Empty note not permitted!"}')

    for route in ("add-note", "delete-note"):
        response = post_json(client, route, {"id": str(finished.id), "note_text": "x",
                                             "note_index": 0})
        assert (response.status_code, body_of(response)) == (
            400, '{"detail":"Edit not permitted for finished step!"}'), route

    missing = post_json(client, "add-note", {"id": "9999999", "note_text": "x"})
    assert (missing.status_code, body_of(missing)) == (404, '{"detail":"Object not found!"}')

    # no notes stored at all -> the parse of None fails and is reported as storage damage
    broken = post_json(client, "delete-note", {"id": str(step.id), "note_index": 0})
    assert (broken.status_code, body_of(broken)) == (400, '{"detail":"JSON storage error!"}')


@pytest.mark.django_db
def test_delete_note_is_for_the_author_or_the_sheet_owner(resource_users, client_for):
    header = make_header(code=73, owner="opn")
    step = make_step(header, previous_id=0)
    author = client_for(resource_users["user_a"])

    post_json(author, "add-note", {"id": str(step.id), "note_text": "by ua"})

    # the author may delete their own note on somebody else's sheet
    deleted = post_json(author, "delete-note", {"id": str(step.id), "note_index": 0})
    assert deleted.status_code == 200, body_of(deleted)[:200]
    assert json.loads(json.loads(body_of(deleted))) == []

    post_json(author, "add-note", {"id": str(step.id), "note_text": "again"})

    # a stranger who is neither author nor owner is refused, and nothing is popped
    refused = post_json(client_for(resource_users["user_b"], acc=0b111),
                        "delete-note", {"id": str(step.id), "note_index": 0})
    assert (refused.status_code, body_of(refused)) == (
        403, '{"detail":"Not author or owner of experiment sheet!"}')

    # the sheet owner may delete anyone's note
    by_owner = post_json(client_for(resource_users["user_open"]),
                         "delete-note", {"id": str(step.id), "note_index": 0})
    assert by_owner.status_code == 200, body_of(by_owner)[:200]
    assert json.loads(json.loads(body_of(by_owner))) == []

    out_of_range = post_json(client_for(resource_users["user_open"]),
                             "delete-note", {"id": str(step.id), "note_index": 3})
    assert (out_of_range.status_code, body_of(out_of_range)) == (
        400, '{"detail":"Note to be deleted not found!"}')



# --------------------------------------------------------------------------------------
# 12. Header routes: `edit-header` (all nine keys or a 500), `update-header` (a bare id
#     that only bumps `last_update`), `reassign-header`, `delete-header`.
# --------------------------------------------------------------------------------------

EDIT_HEADER_BODY = {"title": "t", "budget_code": "b", "description": "<b>d</b>",
                    "involved": "i", "earliest_date": "2026-03-01T08:00",
                    "completion_date": "2026-03-05T16:00", "priority": 2, "state": 1,
                    "filenames": {"a": "f"}}


@pytest.mark.django_db
def test_edit_header_requires_all_nine_keys_because_it_indexes_the_body(resource_users,
                                                                       client_for):
    """`form[key] = request.data[key]` has no `if key in request.data` guard (views.py:438).

    Leaving one of the nine keys out is an uncaught KeyError, i.e. Django's HTML 500; that
    is why this route is in the missing-key table while `edit-step` (which guards) is not.
    """
    header = make_header(code=80, owner="opn")
    body = dict(EDIT_HEADER_BODY, id=str(header.id))
    client = client_for(resource_users["user_open"])

    response = post_json(client, "edit-header", body)
    assert response.status_code == 200, body_of(response)[:400]
    payload = json.loads(body_of(response))
    assert payload["title"] == "t" and payload["priority"] == 2 and payload["state"] == 1
    assert payload["description"] == "d"                       # HTML stripped
    assert payload["filenames"] == {"a": "f"}
    assert payload["earliest_date"] == "2026-03-01T08:00"      # "%Y-%m-%dT%H:%M" out
    assert payload["completion_date"] == "2026-03-05T16:00"
    # read_only_fields keeps the ownership and identity columns out of reach
    assert payload["name"] == "opn" and payload["code"] == 80 and payload["prefix"] == "A"

    header.refresh_from_db()
    assert header.description == "d" and header.involved == "i" and header.budget_code == "b"

    for key in EDIT_HEADER_BODY:
        partial = dict(body)
        del partial[key]
        assert marker_of(post_json(client, "edit-header", partial)) == HTML500, key


@pytest.mark.django_db
def test_edit_header_stamps_activation_date_only_on_the_way_into_active(resource_users,
                                                                       client_for):
    header = make_header(code=81, owner="opn", state=0,
                         activation_date=datetime(2026, 1, 1, tzinfo=timezone.utc))
    client = client_for(resource_users["user_open"])
    body = dict(EDIT_HEADER_BODY, id=str(header.id))

    into_active = dict(body, state=1)
    activated = post_json(client, "edit-header", into_active)
    assert activated.status_code == 200, body_of(activated)[:300]
    stamp = datetime.strptime(json.loads(body_of(activated))["activation_date"],
                              "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
    assert abs(stamp - datetime.now(timezone.utc)) < timedelta(minutes=2)

    # already active: another edit keeps the original activation date, but bumps last_update
    post_json(client, "edit-header", dict(into_active, title="renamed"))
    header.refresh_from_db()
    # the serializer answers "%Y-%m-%dT%H:%M", so compare at minute precision
    assert header.activation_date.replace(second=0, microsecond=0) == stamp
    assert header.title == "renamed"



@pytest.mark.django_db
def test_update_header_bumps_only_last_update(resource_users, client_for):
    """`update-header` takes the header id as the raw body and writes nothing else."""
    header = make_header(code=82, owner="opn", title="untouched")
    before = header.last_update

    response = put_json(client_for(resource_users["user_open"]), "update-header",
                        str(header.id))
    assert (response.status_code, body_of(response)) == (200, "")
    header.refresh_from_db()
    assert header.title == "untouched"
    assert header.last_update > before

    not_found = put_json(client_for(resource_users["user_open"]), "update-header",
                         str(uuid.uuid4()))
    assert (not_found.status_code, body_of(not_found)) == (404, '{"detail":"Object not found!"}')

    foreign = make_header(code=83, owner="opn")
    refused = put_json(client_for(resource_users["user_a"]), "update-header", str(foreign.id))
    assert (refused.status_code, body_of(refused)) == (403, NOT_OWNER_BODY)


@pytest.mark.django_db
def test_reassign_header_checks_the_caller_row_then_the_new_owner(resource_users, client_for):
    """Order (views.py:478-517): sheet, caller row, caller prefix, staff exception, new user.

    Unlike the step routes this one reads `restrict_access`/`runsheet_access` from the
    *database row* of the caller, not from the `res`/`acc` claims.
    """
    header = make_header(code=84, owner="opn", prefix="B")
    owner = client_for(resource_users["user_open"], acc=0b111)

    ok = post_json(owner, "reassign-header", {"header_id": str(header.id), "to_user": "ctrl"})
    assert (ok.status_code, body_of(ok)) == (200, "")
    assert Header.objects.get(id=header.id).name == "ctrl"

    missing_sheet = post_json(owner, "reassign-header", {"header_id": str(uuid.uuid4()),
                                                        "to_user": "ctrl"})
    assert (missing_sheet.status_code, body_of(missing_sheet)) == (
        404, '{"detail":"Experiment sheet not found!"}')

    # the new owner is looked up by `name` (the 4-character tag), not by e-mail address
    back = post_json(client_for(resource_users["controller"]), "reassign-header",
                     {"header_id": str(header.id), "to_user": "opn"})
    assert back.status_code == 200, body_of(back)[:200]
    assert Header.objects.get(id=header.id).name == "opn"

    unknown = post_json(owner, "reassign-header", {"header_id": str(header.id),
                                                  "to_user": "zzzz"})
    assert (unknown.status_code, body_of(unknown)) == (
        404, '{"detail":"User account of new owner not found!"}')

    # `user_a` may only touch prefix A rows; a B sheet is refused before the owner check
    foreign_b = make_header(code=85, owner="opn", prefix="B")
    denied_prefix = post_json(client_for(resource_users["user_a"]), "reassign-header",
                              {"header_id": str(foreign_b.id), "to_user": "ua"})
    assert (denied_prefix.status_code, body_of(denied_prefix)) == (403, PREFIX_BODY)

    # same prefix, but neither staff nor owner
    same_prefix = make_header(code=86, owner="opn", prefix="A")
    denied_owner = post_json(client_for(resource_users["user_a"]), "reassign-header",
                             {"header_id": str(same_prefix.id), "to_user": "ua"})
    assert (denied_owner.status_code, body_of(denied_owner)) == (403, NOT_OWNER_BODY)

    # staff may reassign anybody's sheet, but the new owner must admit the sheet's prefix
    ctrl_sheet = make_header(code=87, owner="opn", prefix="A")
    refused_target = post_json(client_for(resource_users["controller"]), "reassign-header",
                              {"header_id": str(ctrl_sheet.id), "to_user": "ub"})
    assert (refused_target.status_code, body_of(refused_target)) == (403, PREFIX_BODY)
    post_json(client_for(resource_users["controller"]), "reassign-header",
              {"header_id": str(ctrl_sheet.id), "to_user": "ua"})
    assert Header.objects.get(id=ctrl_sheet.id).name == "ua"


@pytest.mark.django_db
def test_delete_header_rules_and_cascade(resource_users, client_for):
    """`delete-header` (views.py:521-563) answers "Not owner of runsheet!", not the usual tag."""
    header = make_header(code=88, owner="opn", prefix="B")
    Group.objects.create(header_id=header, label="A", size=1)
    make_step(header, previous_id=0)
    owner = client_for(resource_users["user_open"], acc=0b111)

    missing = post_json(owner, "delete-header", {"header_id": str(uuid.uuid4())})
    assert (missing.status_code, body_of(missing)) == (
        404, '{"detail":"Experiment sheet object not found!"}')

    foreign = make_header(code=89, owner="opn", prefix="B")
    denied = post_json(client_for(resource_users["user_b"], acc=0b111), "delete-header",
                       {"header_id": str(foreign.id)})
    assert (denied.status_code, body_of(denied)) == (403, '{"detail":"Not owner of runsheet!"}')

    # a finished step blocks the deletion, an unfinished one does not
    make_step(header, previous_id=1, operator_stop="opn")
    blocked = post_json(owner, "delete-header", {"header_id": str(header.id)})
    assert (blocked.status_code, body_of(blocked)) == (
        400, '{"detail":"Experiment sheet deletion is disallowed with finished steps!"}')

    Step.objects.filter(header_id=header, operator_stop="opn").update(operator_stop="")
    deleted = post_json(owner, "delete-header", {"header_id": str(header.id)})
    assert (deleted.status_code, body_of(deleted)) == (200, "")
    assert not Header.objects.filter(id=header.id).exists()
    assert not Group.objects.filter(header_id=header).exists()
    assert not Step.objects.filter(header_id=header).exists()

    # staff may delete anybody's sheet
    others = make_header(code=90, owner="opn", prefix="B")
    by_staff = post_json(client_for(resource_users["controller"]), "delete-header",
                         {"header_id": str(others.id)})
    assert (by_staff.status_code, body_of(by_staff)) == (200, "")



# --------------------------------------------------------------------------------------
# 13. `get-utilization-data`: a CSV that is handed to the JSON renderer.
# --------------------------------------------------------------------------------------

UTILIZATION_KEYS = ("month", "year", "include_all", "category", "recipe", "code", "author",
                    "title", "amount", "duration", "tool", "operator")
UTILIZATION_HEADER = ("Experiment sheet,Category,Recipe,Equipment utilization,"
                      "Operator utilization,Duration,Title,Owner,Budget code,Sample amount")
UTILIZATION_CSV = UTILIZATION_HEADER + "\nA200,cat,rec,True,True,0 days 01:00:00," \
                                       "title200,opn,,0\n"


@pytest.mark.django_db
def test_get_utilization_data_returns_a_json_encoded_csv(resource_users, client_for):
    """`Response.data` is set to `all_steps.to_csv(index=False)` (views.py:1282-1287).

    The renderer therefore wraps the CSV in quotes: the client has to `json.loads` the
    body before it can be parsed as CSV, even though the payload is not structured data.
    """
    header = make_header(code=200, owner="opn", prefix="A")
    make_step(header, previous_id=0, process_category="cat", process_recipe="rec",
              operator_start="opn", operator_stop="opn", tool=True, tool_needed=True,
              operator=True, operator_needed=True,
              start=datetime(2026, 2, 10, 8, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 2, 10, 9, 0, tzinfo=timezone.utc))
    staff = client_for(resource_users["controller"])
    body = {key: True for key in UTILIZATION_KEYS}
    body.update({"month": 2, "year": 2026})

    response = put_json(staff, "get-utilization-data", body)
    assert response.status_code == 200, body_of(response)[:200]
    assert response["Content-Type"] == "application/json"
    assert json.loads(body_of(response)) == UTILIZATION_CSV


@pytest.mark.django_db
def test_get_utilization_data_sample_amount_is_the_frozen_group_sizes(resource_users, client_for):
    """The `Sample amount` column is the sum of the step's frozen `stop_groups` sizes.

    Prompt 14 §2. This used to be `"0"` on every row: `pd.read_json(stop_groups)` treats
    its argument as a *path*, so it raised `FileNotFoundError` on the first non-empty row
    and the bare `except: pass` around the whole loop zeroed the rest of the sheet. The
    old pin recorded that zero and is rewritten with the fix - the column is contract, so
    the change is announced here rather than left to the golden CSV.
    """
    header = make_header(code=201, owner="opn", prefix="A")
    make_step(header, previous_id=0, process_category="cat", process_recipe="rec",
              operator_start="opn", operator_stop="opn", groups=True,
              stop_groups=json.dumps([{"label": "A", "size": 5}, {"label": "B", "size": 7}]),
              start=datetime(2026, 2, 11, 8, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 2, 11, 9, 30, tzinfo=timezone.utc))
    make_step(header, previous_id=1, process_category="cat", process_recipe="rec",
              operator_start="opn", operator_stop="opn",
              start=datetime(2026, 2, 11, 10, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 2, 11, 11, 0, tzinfo=timezone.utc))
    body = {key: True for key in UTILIZATION_KEYS}
    body.update({"month": 2, "year": 2026})

    csv_text = json.loads(body_of(put_json(client_for(resource_users["controller"]),
                                          "get-utilization-data", body)))
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    # the row with a frozen group list reports its sizes; the row without one reports 0,
    # which is the second half of the pin - a missing list is not a failure
    assert [row["Sample amount"] for row in rows] == ["12", "0"]
    assert "0 days 01:30:00" in csv_text


@pytest.mark.django_db
def test_get_utilization_data_month_window_and_empty_result(resource_users, client_for):
    """The window is the whole calendar month in the frontend timezone; empty means empty.

    The step below spans the month boundary, so neither February (`stop__lte`) nor March
    (`start__gte`) reports it. An empty result is 200 with an empty body and *no*
    `Content-Type`, which is what tells a client "no rows" apart from "one empty row".
    """
    header = make_header(code=202, owner="opn", prefix="A")
    make_step(header, previous_id=0, process_category="cat", process_recipe="rec",
              operator_start="opn", operator_stop="opn",
              start=datetime(2026, 2, 27, 9, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 2, 28, 10, 0, tzinfo=timezone.utc))
    staff = client_for(resource_users["controller"])
    body = {key: True for key in UTILIZATION_KEYS}

    inside = put_json(staff, "get-utilization-data", dict(body, month=2, year=2026))
    assert inside.status_code == 200 and "A202," in json.loads(body_of(inside))

    for month in (1, 3):
        response = put_json(staff, "get-utilization-data", dict(body, month=month, year=2026))
        assert (response.status_code, body_of(response)) == (200, ""), month
        assert response.get("Content-Type") is None

    # a month with no rows at all: same answer as the two boundary months above
    assert put_json(staff, "get-utilization-data",
                    dict(body, month=7, year=2019)).status_code == 200


@pytest.mark.django_db
def test_get_utilization_data_validates_the_report_body_with_the_apps_envelope(
        resource_users, client_for):
    """A missing flag or an out-of-range month is **400**, not an HTML 500 (prompt 14 §4).

    Before the `UtilizationRequestSerializer` the ten flags were indexed without a guard
    and `datetime(year, month, 15)` was built outside the view's `try:` block, so the
    answer was Django's HTML 500 - and only on a month that had rows, because the worker
    returns before it reads the flags. Both inputs had no working behaviour to preserve,
    so both move to the app's `{"detail": ...}` envelope at 400 (the precedent prompt 13
    set for a validation refusal on this app).

    What did **not** move: an absent `month`/`year` is still the route's 404
    `Insufficient input information!`, pinned first in the view and in `MISSING_KEY_TABLE`.
    """
    header = make_header(code=203, owner="opn", prefix="A")
    make_step(header, previous_id=0, process_category="cat", process_recipe="rec",
              operator_start="opn", operator_stop="opn",
              start=datetime(2026, 2, 10, 8, 0, tzinfo=timezone.utc),
              stop=datetime(2026, 2, 10, 9, 0, tzinfo=timezone.utc))
    staff = client_for(resource_users["controller"])
    body = {key: True for key in UTILIZATION_KEYS}
    body.update({"month": 2, "year": 2026})

    refused = INVALID_REPORT_BODY

    # a missing flag: the same refusal on a month with rows *and* on an empty one, which
    # is the inconsistency the serializer exists to remove
    without_amount = {key: value for key, value in body.items() if key != "amount"}
    for month in (2, 5):
        response = put_json(staff, "get-utilization-data", dict(without_amount, month=month))
        assert (response.status_code, body_of(response)) == (400, refused), month

    # a month outside 1..12 and a year outside datetime's range
    for field, value in (("month", 13), ("month", 0), ("year", 0), ("year", 10000)):
        response = put_json(staff, "get-utilization-data", dict(body, **{field: value}))
        assert (response.status_code, body_of(response)) == (400, refused), (field, value)

    # a flag that is not a boolean
    response = put_json(staff, "get-utilization-data", dict(body, tool="yes-please"))
    assert (response.status_code, body_of(response)) == (400, refused)

    # the month/year presence check still wins over the serializer, and still answers 404
    for key in ("month", "year"):
        partial = {name: value for name, value in body.items() if name != key}
        response = put_json(staff, "get-utilization-data", partial)
        assert (response.status_code, body_of(response)) == (404,
                                                             INSUFFICIENT_INPUT_BODY), key



# --------------------------------------------------------------------------------------
# 14. The eight backup paths. They are thin wrappers around `shared.backup` (prompt 06);
#     what is `runsheets` contract is which descriptor they carry.
# --------------------------------------------------------------------------------------

@pytest.fixture
def backup_media(tmp_path, settings):
    """Nothing of this test may write into the checkout (see `tests/test_backup.py`)."""
    root = tmp_path / "media"
    root.mkdir()
    settings.MEDIA_ROOT = root
    return root


@pytest.mark.django_db
def test_backup_status_and_the_runsheets_descriptor(resource_users, client_for, backup_media):
    """The status route answers minute-formatted dates and `""` for a table that is empty."""
    from runsheets.services import RUNSHEETS_BACKUP

    boss = client_for(resource_users["controller"], spr=True)

    empty = get_json(boss, "get-runsheets-backup-status")
    assert empty.status_code == 200, body_of(empty)[:200]
    assert json.loads(body_of(empty)) == {"internal": {"last_update": ""},
                                          "external": {"last_update": ""}}

    # an external archive is a copy of the internal one, so it cannot exist before it
    missing_source = get_json(boss, "create-runsheets-external-backup")
    assert (missing_source.status_code, body_of(missing_source)) == (
        500, '{"detail":"No existing backup found to copy!"}')

    assert RUNSHEETS_BACKUP.descriptor.scope == "runsheets"
    assert [domain.file_field for domain in RUNSHEETS_BACKUP.descriptor.domains] == [
        "headers", "groups", "steps"]


@pytest.mark.django_db
def test_internal_backup_of_an_empty_domain_writes_three_json_archives(resource_users,
                                                                      client_for,
                                                                      backup_media):
    from django.core.files.storage import default_storage

    from runsheets.models import BackupInternal

    boss = client_for(resource_users["controller"], spr=True)

    created = get_json(boss, "create-runsheets-internal-backup")
    assert created.status_code == 200, body_of(created)[:300]
    assert set(json.loads(body_of(created))) == {"last_update"}

    stored = BackupInternal.objects.get(pk=1)
    assert (stored.headers.name, stored.groups.name, stored.steps.name) == (
        "backups/int_bu_headers.json", "backups/int_bu_groups.json",
        "backups/int_bu_steps.json")
    assert default_storage.exists(stored.headers.name)
    assert json.loads(stored.headers.read().decode("utf-8")) == []

    refreshed = json.loads(body_of(get_json(boss, "get-runsheets-backup-status")))
    assert refreshed["internal"]["last_update"] == json.loads(body_of(created))["last_update"]
    assert refreshed["external"]["last_update"] == ""


@pytest.mark.django_db
def test_internal_backup_crashes_as_soon_as_a_group_or_step_row_exists(resource_users,
                                                                      client_for,
                                                                      backup_media):
    """Known defect, pinned so a fix is a deliberate act: `create-…-internal-backup` = 500.

    `shared/backup.py::write_payload` does a plain `json.dump(serializer.data)`. The
    `header_id` of `GroupBackupSerializer`/`StepBackupSerializer` (`fields = "__all__"`)
    is a `PrimaryKeyRelatedField`, which hands back the raw `UUID`, and the stdlib
    encoder refuses it: `TypeError: Object of type UUID is not JSON serializable`. The
    pre-prompt-06 worker pickled the same data and therefore never noticed. Measured: a
    `runsheets` sheet with one group and one step makes the route answer Django's HTML 500.
    """
    from runsheets.models import BackupInternal

    header = make_header(code=210, owner="opn")
    Group.objects.create(header_id=header, label="A", size=4)
    make_step(header, previous_id=0)
    boss = client_for(resource_users["controller"], spr=True)

    created = get_json(boss, "create-runsheets-internal-backup")
    assert (created.status_code, marker_of(created)) == (500, HTML500)
    # the header domain was written before the group domain choked; the row exists
    assert BackupInternal.objects.filter(pk=1).exists()



@pytest.mark.django_db
def test_backup_event_log_round_trip(resource_users, client_for):
    from runsheets.models import BackupEventLog

    boss = client_for(resource_users["controller"], spr=True)
    assert json.loads(body_of(get_json(boss, "get-runsheets-backup-event-log-data"))) == []

    BackupEventLog.objects.create(message="started")
    BackupEventLog.objects.create(message="finished")

    logged = json.loads(body_of(get_json(boss, "get-runsheets-backup-event-log-data")))
    assert [row["message"] for row in logged] == ["finished", "started"]  # -last_event
    assert set(logged[0]) == {"id", "last_event", "message"}

    cleared = get_json(boss, "clear-runsheets-backup-event-log-data")
    assert (cleared.status_code, body_of(cleared)) == (200, "")
    assert json.loads(body_of(get_json(boss, "get-runsheets-backup-event-log-data"))) == []
    assert not BackupEventLog.objects.exists()


@pytest.mark.django_db
def test_event_log_serializer_keeps_at_most_41_rows():
    """`BackupEventLogSerializer.create` trims the table above a count of 50 (serializers.py:111).

    The count is checked *before* the new row is inserted, so the trim first fires on the
    52nd write: the table goes back to 40 rows and the insert lands on 41. Which 40
    survive is `order_by('-last_event')[:40]`, and rows written in the same second are
    ordered by nothing else, so only the count is pinned here.
    """
    from runsheets.models import BackupEventLog
    from runsheets.serializers import BackupEventLogSerializer

    for index in range(51):
        serializer = BackupEventLogSerializer(data={"message": f"event {index}"})
        assert serializer.is_valid(), serializer.errors
        serializer.save()

    assert BackupEventLog.objects.count() == 51, "the 51st write is not enough to trigger it"

    serializer = BackupEventLogSerializer(data={"message": "event 51"})
    assert serializer.is_valid(), serializer.errors
    serializer.save()

    assert BackupEventLog.objects.count() == 41



# --------------------------------------------------------------------------------------
# 15. Dates and columns. Nothing in this schema defaults, nothing is nullable, and the
#     only "not started" marker is a magic 1990 date on the two step columns.
# --------------------------------------------------------------------------------------

HEADER_DATE_FIELDS = ("created", "last_update", "earliest_date", "completion_date",
                      "activation_date")


def test_header_date_columns_are_required_without_default():
    """`blank=True` only hides them from forms; the database column is NOT NULL (models.py)."""
    for name in HEADER_DATE_FIELDS:
        field = Header._meta.get_field(name)
        assert field.null is False, name
        assert field.blank is True, name
        assert not field.has_default(), name


def test_step_start_and_stop_are_required_without_default():
    for name in ("start", "stop"):
        field = Step._meta.get_field(name)
        assert field.null is False and field.blank is True and not field.has_default(), name


@pytest.mark.django_db
def test_creating_a_header_or_step_without_dates_raises_at_the_database():
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Header.objects.create(code=300, title="no dates", name="opn")

    header = make_header(code=301, owner="opn")
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Step.objects.create(header_id=header, previous_id=0, process_category="cat",
                                process_recipe="rec", prefix="A")


@pytest.mark.django_db
def test_the_only_sentinel_in_this_app_is_1990_on_the_step_dates(resource_users, client_for):
    """No header date and no step date is ever `datetime.min` or a year-1 date.

    `add-step` writes `datetime(1990,1,1)` into `start`/`stop`; `create-header` stamps all
    five header dates with "now". Anything older than 1990 would mean a second convention.
    """
    header = make_header(code=302, owner="opn")
    make_step(header, previous_id=0)

    assert datetime(1990, 1, 1, tzinfo=timezone.utc) == SENTINEL
    for name in HEADER_DATE_FIELDS:
        value = getattr(Header.objects.get(id=header.id), name)
        assert value.year > 1989, name
    step = Step.objects.get(header_id=header)
    assert (step.start, step.stop) == (SENTINEL, SENTINEL)


@pytest.mark.django_db
def test_update_header_writes_microsecond_precision_that_create_header_trims(
        resource_users, client_for):
    """`HeaderMixin.update` stores an ISO string of `astimezone()`; `create-header` trims.

    Two code paths, two precisions, one column: pinned because a "tidy up" that harmonises
    them changes what `get-headers` shows in its `last_update` column.
    """
    header = make_header(code=303, owner="opn")
    assert header.created.second == 0 and header.created.microsecond == 0

    put_json(client_for(resource_users["user_open"]), "update-header", str(header.id))
    header.refresh_from_db()

    assert header.last_update.microsecond != 0


@pytest.mark.django_db
def test_step_and_header_column_names_that_the_frontend_depends_on():
    """`Step` has no `name` column; the category text lives in `process_category`.

    `process_category` and `name` are two names for one column (`models.py:52`), which is
    why an old `name=` filter still works while a `Step.name` attribute never does.
    """
    from runsheets.serializers import HeaderSerializer, StepSerializer

    columns = {column.name for column in Step._meta.get_fields()}
    assert "process_category" in columns and "name" not in columns
    assert Step._meta.get_field("process_category").attname == "process_category"
    assert Header._meta.get_field("name").attname == "name"  # the owner tag, not a title

    # `header_id` is a `PrimaryKeyRelatedField` bound to `Header.objects.all()`; the
    # response value is the UUID string, so a step list costs no per-row header fetch
    field = StepSerializer().fields["header_id"]
    assert type(field).__name__ == "PrimaryKeyRelatedField"
    assert field.queryset.model is Header
    assert field.read_only is False

    assert list(HeaderSerializer().fields) == [
        "prefix", "title", "id", "code", "name", "created", "activation_date", "last_update",
        "earliest_date", "completion_date", "budget_code", "involved", "state", "priority",
        "description", "filenames"]
    assert HeaderSerializer.Meta.read_only_fields == ["prefix", "code", "name", "created"]
    # `created` is read-only through the declared format fields, `id` because it is the pk
    assert [name for name, field in HeaderSerializer().fields.items() if field.read_only] == [
        "prefix", "id", "code", "name"]
    assert HeaderSerializer().fields["created"].read_only is False


@pytest.mark.django_db
def test_step_has_no_stray_name_column_defect_c22_is_false():
    """Prompt 11 §3: `models.py:52` chains `process_category = name = models.CharField(...)`,
    which binds two class attributes — but Django keeps the first binding, because
    `Field.set_attributes_from_name` does `self.name = self.name or name`.

    Measured on this checkout: the `Step` table has **34 columns and no `name` among them**,
    and `Step._meta.get_field("name")` raises `FieldDoesNotExist`. C22 (`00-CONTEXT.md` §6.3)
    is confirmed false here as well, so `docs/step-name-column.md` records the evidence
    instead of a migration; what is left to clean up is the chained assignment itself.
    """
    from django.core.exceptions import FieldDoesNotExist
    from django.db import connection

    from runsheets.models import Step

    with connection.cursor() as cursor:
        columns = [column.name
                   for column in connection.introspection.get_table_description(
                       cursor, Step._meta.db_table)]
    assert len(columns) == 34, columns
    assert "process_category" in columns
    assert "name" not in columns, f"a stray name column reappeared: {columns}"
    with pytest.raises(FieldDoesNotExist):
        Step._meta.get_field("name")


