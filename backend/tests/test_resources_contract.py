"""Phase 4a contract regression net for `resources` (prompts/08-phase-4-resources.md §4).

Every route in `resources/urls.py` — 24 API routes plus the 8 backup routes — is replayed at
three authentication levels, and today's exact status, content type and body keys are pinned:

* **anonymous** — no cookie. `check_authentication(request)` re-raises a bare `raise`
  (`RuntimeError`) inside `except:`, so every route answers the hand-built **401**
  `{"detail":["Login credentials expired or not accepted! Please log out and in again!"]}`
  (measured for all 32 routes; `resources/views.py:30-33` and friends).
* **ordinary user** — valid cookie, `stf=false`. The 14 staff-guarded write routes answer
  **403** `{"detail":"Current account is not controller!"}` from
  `check_authentication_staff` (`shared/views.py:48`), and the 8 backup routes answer
  **403** `{"detail":"Current account is not superuser!"}` from `check_authentication_superuser`.
  The read routes answer 200 with their lists.
* **staff** — valid cookie, `stf=true` (the claim is what decides, not the row: the DB
  re-read in `check_authentication_staff` is commented out in `shared/views.py`).

Verbs are **read out of the view classes**, not hard-coded, so a new verb in a view has to show
up here; the verbs the class does not implement answer **405** `Method "X" not allowed.`
**before any authentication runs** (DRF's `dispatch` resolves the handler first). The frozen
oddities preserved here: 10 read endpoints are `PUT`, `delete-*` are `PUT`/`POST` with a body,
`add-qualification`/`delete-qualification` are `POST`, `get-processrecipes` implements both
`GET` (all active) and `POST` (one category), and one class (`ExternalBackupView`) is mounted
on two paths (`download-*` and `upload-*`) with both verbs on each path.

Which writes return the **full refreshed list** and which a bare success body is pinned in
`BARE_SUCCESS_ROUTES` and asserted per route; that difference is contract (prompt 08 §2).

The fixture set is `tests/conftest.py::resource_users` / `category_tree` / `resource_rows`
(prompt 08 §4, consumed unmodified by prompts 09 and 10). Bitmasks as measured:
`user_open` `0b000` unrestricted, `user_a` `0b001`, `user_b` `0b010`;
`Root.runsheet_access = 0b001`, `Locked.runsheet_access = 0b100`, both
`restrict_access=True`; `Child`/`Grandchild` unrestricted underneath `Root`.

Two families of defects are **pinned, not fixed** (prompt 08 §5 — prompts 09/10 fix them):

* the grandchild leak of `RestrictedCategoriesMixin` (`resources/views.py:142-174`) —
  `user_b` does not see `Root` or `Child` but **does** see `Grandchild`;
* the type mismatch in every explicit per-request access check: `request.data` gives a **str**,
  `instance.category_id` gives a **`ProcessCategory` object** (the FK column is `category_id_id`),
  and `getRestrictedCategories` returns a set of **UUIDs** — so `in excluded_categories` is
  always false and those checks never fire. Only the queryset-level
  `.exclude(category_id__in=...)` / `.exclude(id__in=...)` have any effect.

`Client(raise_request_exception=False)` is required: nine routes answer **HTTP 500 with
Django's HTML `Server Error (500)` page** (not JSON) when a body key is missing, because the
missing-key exception is raised outside the view's `try:` blocks.
"""

import json
import uuid

import pytest
from django.test import Client

API = "/api/"

# `authentication_failed()` in shared/views.py, byte-for-byte as the 350-row shared matrix
# captured it (tests/fixtures/shared_unauthenticated_matrix.json).
AUTH_FAILED_BODY = '{"detail":["Login credentials expired or not accepted! Please log out and in ' \
                   'again!"]}'
NOT_CONTROLLER_BODY = '{"detail":"Current account is not controller!"}'
NOT_SUPERUSER_BODY = '{"detail":"Current account is not superuser!"}'
HTML_500_MARKER = "Server Error (500)"

# Writes that answer HTTP 200 with an empty body instead of the refreshed list
# (`Response(status=status.HTTP_200_OK)` — no Content-Type header at all).
BARE_SUCCESS_ROUTES = {"edit-processrecipe", "delete-processrecipe"}

VERBS = ("get", "post", "put", "patch", "delete")


def route_patterns():
    from resources.urls import urlpatterns

    return [str(pattern.pattern) for pattern in urlpatterns]


def view_classes():
    """The view class mounted on each declared path, straight out of the URLconf."""
    from resources.urls import urlpatterns

    made = {}
    for pattern in urlpatterns:
        made[str(pattern.pattern)] = pattern.callback.view_class
    return made


def implemented_verbs(view_class):
    """The HTTP verbs a view actually implements (DRF resolves these by method name)."""
    return tuple(verb for verb in VERBS if getattr(view_class, verb, None))


# The 24 API routes and the 8 backup routes, with the verbs measured from the classes.
ROUTE_VERBS = {route: implemented_verbs(cls) for route, cls in view_classes().items()}
BACKUP_ROUTES = tuple(route for route in ROUTE_VERBS if "backup" in route)
API_ROUTES = tuple(route for route in ROUTE_VERBS if "backup" not in route)

# What prompt 08 §2 records, spelled out so a new/removed verb in a view fails here rather
# than silently widening the contract. Order follows (GET, POST, PUT, PATCH, DELETE).
EXPECTED_VERB_TABLE = {
    "create-sampletype": ("post",),
    "get-sampletypes": ("put",),
    "edit-sampletypes": ("put",),
    "delete-sampletype": ("put",),
    "create-processcategory": ("post",),
    "get-processcategories": ("put",),
    "edit-processcategories": ("put",),
    "delete-processcategory": ("put",),
    "create-processrecipe": ("post",),
    "get-processrecipes": ("get", "post"),
    "edit-processrecipes": ("put",),
    "edit-processrecipe": ("put",),
    "delete-processrecipe": ("put",),
    "get-tools": ("put",),
    "create-tool": ("post",),
    "edit-tools": ("put",),
    "delete-tool": ("put",),
    "get-operators": ("put",),
    "create-operator": ("post",),
    "edit-operators": ("put",),
    "delete-operator": ("put",),
    "add-qualification": ("post",),
    "delete-qualification": ("post",),
    "get-active-resources": ("get",),
    "get-resources-backup-status": ("get",),
    "create-resources-internal-backup": ("get",),
    "create-resources-external-backup": ("get",),
    "download-resources-external-backup": ("get", "put"),
    "upload-resources-external-backup": ("get", "put"),
    "restore-resources-backup": ("put",),
    "get-resources-backup-event-log-data": ("get",),
    "clear-resources-backup-event-log-data": ("get",),
}

# One request per (route, implemented verb), the shape of §2's table.
REQUEST_ROWS = [(route, verb) for route, verbs in ROUTE_VERBS.items() for verb in verbs]

# A sample of verbs no view implements: DRF's `dispatch` resolves the handler before the
# view can authenticate, so these answer 405 with or without a cookie. `patch` is offered
# by every `APIView` only through a `partial_update` handler, which no `resources` view
# defines — measured HTTP 405 on all 32 routes, exactly as in the shared matrix.
UNIMPLEMENTED_PROBES = [
    (route, verb)
    for route in ("create-sampletype", "get-sampletypes", "get-processrecipes",
                  "get-active-resources", "add-qualification", "restore-resources-backup",
                  "get-resources-backup-status")
    for verb in ("get", "post", "put", "patch", "delete")
    if verb not in EXPECTED_VERB_TABLE[route]
]


def body_of(response):
    return response.content.decode("utf-8", "replace")


# ----------------------------------------------------------------------------------
# §2 — one row per route: verb, guard, request body, response shape
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("route, verb", REQUEST_ROWS,
                         ids=[f"{route}-{verb.upper()}" for route, verb in REQUEST_ROWS])
def test_anonymous_answers_the_frozen_401(route, verb):
    """No cookie: every one of the 32 routes answers the `authentication_failed` 401."""
    client = Client(raise_request_exception=False)
    response = getattr(client, verb)(API + route)

    assert response.status_code == 401, f"{route} {verb.upper()}: {body_of(response)[:120]}"
    assert response["Content-Type"] == "application/json"
    assert body_of(response) == AUTH_FAILED_BODY


def test_urlconf_declares_the_32_routes_this_file_covers():
    """A new route in `resources/urls.py` must come with contract rows, not a free pass."""
    patterns = route_patterns()

    assert len(patterns) == 32, f"resources/urls.py declares {len(patterns)} routes"
    assert len(set(patterns)) == 32, "duplicate path in resources/urls.py"
    assert set(ROUTE_VERBS) == set(patterns)
    assert len(API_ROUTES) == 24 and len(BACKUP_ROUTES) == 8


def test_verb_table_of_every_route_is_pinned():
    """The verbs each view implements are contract: several reads are `PUT`, several
    deletes are `PUT`/`POST` with a body, and one class serves two paths."""
    assert ROUTE_VERBS == EXPECTED_VERB_TABLE, {
        route: (EXPECTED_VERB_TABLE[route], ROUTE_VERBS[route])
        for route in EXPECTED_VERB_TABLE
        if EXPECTED_VERB_TABLE[route] != ROUTE_VERBS[route]
    }


@pytest.mark.parametrize("route, verb", UNIMPLEMENTED_PROBES,
                         ids=[f"{route}-{verb.upper()}" for route, verb in UNIMPLEMENTED_PROBES])
@pytest.mark.django_db
def test_unimplemented_verb_answers_405_before_any_authentication(route, verb, resource_users,
                                                                  client_for):
    """405 comes from DRF's `dispatch`, so the guard never runs — anonymous or staff."""
    anonymous = Client(raise_request_exception=False)
    anonymous_response = getattr(anonymous, verb)(API + route)
    assert anonymous_response.status_code == 405
    assert body_of(anonymous_response) == '{"detail":"Method \\"%s\\" not allowed."}' % verb.upper()

    staff = client_for(resource_users["controller"])
    staff_response = getattr(staff, verb)(API + route)
    assert staff_response.status_code == 405, (
        f"{route} {verb.upper()} with a cookie: {body_of(staff_response)[:120]}")


# ----------------------------------------------------------------------------------
# §2 continuation — the guard, per level
# ----------------------------------------------------------------------------------

# The 18 staff-guarded write routes (`check_authentication_staff(payload)` after
# `check_authentication`) and the 6 read routes (auth only, no privilege check).
WRITE_ROUTES = {
    "create-sampletype": "post",
    "edit-sampletypes": "put",
    "delete-sampletype": "put",
    "create-processcategory": "post",
    "edit-processcategories": "put",
    "delete-processcategory": "put",
    "create-processrecipe": "post",
    "edit-processrecipes": "put",
    "edit-processrecipe": "put",
    "delete-processrecipe": "put",
    "create-tool": "post",
    "edit-tools": "put",
    "delete-tool": "put",
    "create-operator": "post",
    "edit-operators": "put",
    "delete-operator": "put",
    "add-qualification": "post",
    "delete-qualification": "post",
}
READ_ROWS = [
    # (route, verb, body) — `False`/`True` are the JSON booleans `request.data == True` tests.
    ("get-sampletypes", "put", False),
    ("get-sampletypes", "put", True),
    ("get-processcategories", "put", True),
    ("get-processrecipes", "get", None),
    ("get-processrecipes", "post", "ROOT"),
    ("get-tools", "put", True),
    ("get-operators", "put", True),
    ("get-active-resources", "get", None),
]



def model_counts():
    """Row counts of the five `resources` tables, for the "nothing was written" assertions."""
    from resources.models import (ProcessCategory, ProcessRecipe, SampleType, Tool,
                                  ToolQualification)

    return {
        model.__name__: model.objects.count()
        for model in (SampleType, ProcessCategory, ProcessRecipe, Tool, ToolQualification)
    }


@pytest.fixture
def sampletypes():
    """Two sample-type rows for the sample endpoints (outside prompt 09's fixture set)."""
    from resources.models import SampleType

    return {"alpha": SampleType.objects.create(name="alpha"),
            "beta": SampleType.objects.create(name="beta", active=False, unit="ml")}


@pytest.mark.parametrize("route, verb", sorted(WRITE_ROUTES.items()),
                         ids=sorted(WRITE_ROUTES))
@pytest.mark.django_db
def test_ordinary_user_is_refused_by_the_staff_guard(route, verb, client_for, resource_users,
                                                    resource_rows, sampletypes):
    """HTTP 403 from `check_authentication_staff`, and **nothing** is written."""
    client = client_for(resource_users["user_a"])
    before = model_counts()

    response = getattr(client, verb)(API + route, data=json.dumps({}),
                                     content_type="application/json")

    assert response.status_code == 403, f"{route}: {body_of(response)[:120]}"
    assert body_of(response) == NOT_CONTROLLER_BODY
    assert response["Content-Type"] == "application/json"
    assert model_counts() == before, "a refused write must not touch the tables"


@pytest.mark.django_db
def test_the_ordinary_user_reads_the_read_rows(resource_users, client_for, resource_rows,
                                               sampletypes):
    """Six read routes answer 200 for an ordinary user; the `active` filter is the body boolean."""
    client = client_for(resource_users["user_a"])

    for route, verb, body in READ_ROWS:
        payload = ({"category_id": str(resource_rows["categories"]["Root"].id)}
                   if body == "ROOT" else body)
        if payload is None:
            response = getattr(client, verb)(API + route)
        else:
            response = getattr(client, verb)(API + route, data=json.dumps(payload),
                                             content_type="application/json")
        assert response.status_code == 200, f"{route} {verb.upper()}: {body_of(response)[:120]}"
        assert response["Content-Type"] == "application/json"

    # `request.data == True` narrows to `active=True`; the fixture `sampletypes` has one
    # inactive row, so the two calls below pin the filter in both directions.
    everything = json.loads(body_of(
        client.put(API + "get-sampletypes", data=json.dumps(False),
                   content_type="application/json")))
    active_only = json.loads(body_of(
        client.put(API + "get-sampletypes", data=json.dumps(True),
                   content_type="application/json")))
    assert [row["name"] for row in everything] == ["alpha", "beta"]
    assert [row["name"] for row in active_only] == ["alpha"]


@pytest.mark.parametrize("route", sorted(BACKUP_ROUTES), ids=sorted(BACKUP_ROUTES))
@pytest.mark.django_db
def test_backup_routes_refuse_user_and_staff_alike(route, client_for, resource_users):
    """`BackupAPIView.authorize` requires the `spr` claim — 401 anonymous, 403 both levels."""
    verb = "put" if route == "restore-resources-backup" else "get"

    for user in ("user_a", "controller"):
        response = getattr(client_for(resource_users[user]), verb)(API + route)
        assert response.status_code == 403, f"{route} {user}: {body_of(response)[:120]}"
        assert body_of(response) == NOT_SUPERUSER_BODY


# ----------------------------------------------------------------------------------
# §2 continuation — response shapes: keys, order, refreshed list vs bare success
# ----------------------------------------------------------------------------------

# The key order the ModelSerializers emit (serializer-declared overrides first, then the
# model's own field order). `fields = '__all__'` on all five serializers is contract.
SAMPLETYPE_KEYS = ["id", "name", "active", "unit", "specification", "previous_id"]
PROCESSCATEGORY_KEYS = ["id", "previous_id", "name", "active", "operator", "tool", "groups",
                        "dependency", "time", "chain", "restrict_access", "runsheet_access",
                        "parent_id"]
PROCESSRECIPE_KEYS = ["id", "previous_id", "name", "active", "time_fixed", "time_per_batch",
                      "batch_size", "customization", "custom_settings", "same_day_needed",
                      "protocol", "category_id"]
TOOL_KEYS = ["id", "start_time", "end_time", "name", "previous_id", "active",
             "specification", "availability_set", "week_days", "object_type", "area"]
QUALIFICATION_KEYS = ["id", "object_type", "object_id", "category_id"]
ACTIVE_RESOURCES_KEYS = ["categories", "recipes", "qualifications", "tools", "operators"]


@pytest.mark.django_db
def test_response_keys_and_order_are_pinned(client_for, resource_users, resource_rows,
                                            sampletypes):
    """An unrestricted (`res=false`) session sees every fixture row, so keys are pinned whole."""
    client = client_for(resource_users["user_open"])

    sample_row = json.loads(body_of(
        client.put(API + "get-sampletypes", data=json.dumps(False),
                   content_type="application/json")))[0]
    assert list(sample_row) == SAMPLETYPE_KEYS, sample_row
    assert sample_row["previous_id"] == 0

    category_row = json.loads(body_of(
        client.put(API + "get-processcategories", data=json.dumps(False),
                   content_type="application/json")))[0]
    assert list(category_row) == PROCESSCATEGORY_KEYS, category_row

    recipe_row = json.loads(body_of(client.get(API + "get-processrecipes")))[0]
    assert list(recipe_row) == PROCESSRECIPE_KEYS, recipe_row

    tool_row = json.loads(body_of(
        client.put(API + "get-tools", data=json.dumps(False),
                   content_type="application/json")))[0]
    assert list(tool_row) == TOOL_KEYS, tool_row
    # `ToolSerializer` re-formats both TimeFields to `%H:%M`; nullable `week_days` is `null`.
    assert tool_row["start_time"] == "00:00" and tool_row["end_time"] == "00:00"

    body = json.loads(body_of(client.get(API + "get-active-resources")))
    assert list(body) == ACTIVE_RESOURCES_KEYS, list(body)
    assert list(body["qualifications"][0]) == QUALIFICATION_KEYS
    # `object_type` is a read-only **property** over the FK (`resources/models.py:59-61`), so
    # it serialises from the Tool row and cannot be written by the client.
    assert body["qualifications"][0]["object_type"] == 0


@pytest.mark.django_db
def test_previous_id_is_exposed_and_now_renumbered(client_for, resource_users, resource_rows,
                                                   sampletypes):
    """Prompt 10 §3 **changes this pin**: `previous_id` is still serialised (a `read_only`
    declaration would reset a restored table's order to 0, because the backup restore
    path writes rows through these same serializers, `shared/backup.py:645-676`), but it
    is now **maintained by the server**: every write route renumbers its ordering group
    to contiguous `0..n-1` under `select_for_update()` row locks inside
    `transaction.atomic()` (`resources/integrity.py::renumber_previous_ids`), following
    the order the endpoints already return rows in (`order_by('name')`). A client-supplied
    value is written and immediately renumbered away, so it cannot survive a request."""
    from resources.models import SampleType

    client = client_for(resource_users["controller"])

    # (1) nothing in the app writes it: every row the fixtures created is still at the default.
    assert set(SampleType.objects.values_list("previous_id", flat=True)) == {0}
    assert set(SampleType.objects.values_list("name", flat=True)) == {"alpha", "beta"}

    # (2) the list endpoints order by `name`, not by `previous_id`.
    ordered = [row["name"] for row in
               json.loads(body_of(client.put(API + "get-sampletypes",
                                            data=json.dumps(False),
                                            content_type="application/json")))]
    assert ordered == ["alpha", "beta"]

    # (3) a create renumbers the table: `gamma` sorts last, so the positions are 0,1,2.
    created = client.post(API + "create-sampletype",
                          data=json.dumps({"name": "gamma"}),
                          content_type="application/json")
    assert created.status_code == 200, body_of(created)[:160]
    assert [row["previous_id"] for row in json.loads(body_of(created))] == [0, 1, 2]

    # (4) a body trying to pin `previous_id: 7` is accepted (the field is writable, for
    # the backup restore path) and renumbered away in the same transaction.
    response = client.put(API + "edit-sampletypes",
                          data=json.dumps([{"id": str(sampletypes["alpha"].id),
                                           "previous_id": 7}]),
                          content_type="application/json")
    assert response.status_code == 200, body_of(response)[:160]
    assert json.loads(body_of(response))[0]["previous_id"] == 0, "server-maintained"
    assert SampleType.objects.get(id=sampletypes["alpha"].id).previous_id == 0
    assert list(SampleType.objects.order_by("name").values_list("previous_id",
                                                               flat=True)) == [0, 1, 2]


# ----------------------------------------------------------------------------------
# §2 continuation — staff level: what each write returns
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_sample_type_writes_return_the_full_refreshed_list(client_for, resource_users,
                                                          sampletypes):
    """`create/edit/delete-sampletype` each re-serialise the whole table ordered by `name`."""
    client = client_for(resource_users["controller"])

    created = client.post(API + "create-sampletype",
                          data=json.dumps({"name": "gamma"}),
                          content_type="application/json")
    assert created.status_code == 200, body_of(created)[:160]
    assert [row["name"] for row in json.loads(body_of(created))] == ["alpha", "beta", "gamma"]

    edited = client.put(API + "edit-sampletypes",
                        data=json.dumps([{"id": str(sampletypes["beta"].id), "active": True}]),
                        content_type="application/json")
    assert edited.status_code == 200, body_of(edited)[:160]
    assert [row["active"] for row in json.loads(body_of(edited))] == [True, True, True]

    deleted = client.put(API + "delete-sampletype",
                         data=json.dumps({"sampletype_id": str(sampletypes["alpha"].id)}),
                         content_type="application/json")
    assert deleted.status_code == 200, body_of(deleted)[:160]
    assert [row["name"] for row in json.loads(body_of(deleted))] == ["beta", "gamma"]

    # A duplicate `name` is not a 400: `APIException(str(serializer.errors))` answers HTTP 500
    # and the `detail` value is the **repr of the serializer error dict** as one string.
    duplicate = client.post(API + "create-sampletype",
                            data=json.dumps({"name": "beta"}), content_type="application/json")
    assert duplicate.status_code == 500
    detail = json.loads(body_of(duplicate))["detail"]
    assert "'name'" in detail and "already exists" in detail, detail


@pytest.mark.django_db
def test_process_category_writes(client_for, resource_users, category_tree):
    """`get/edit/delete-processcategory` return every row for an unrestricted user."""
    client = client_for(resource_users["controller"])
    all_names = ["Child", "Grandchild", "Locked", "Other", "OtherChild", "Root"]

    created = client.post(API + "create-processcategory",
                          data=json.dumps({"name": "zeta"}), content_type="application/json")
    assert created.status_code == 200, body_of(created)[:160]
    assert [row["name"] for row in json.loads(body_of(created))] == all_names + ["zeta"]

    edited = client.put(API + "edit-processcategories",
                        data=json.dumps([{"id": str(category_tree["Other"].id), "active": False}]),
                        content_type="application/json")
    assert edited.status_code == 200, body_of(edited)[:160]
    assert [row["name"] for row in json.loads(body_of(edited))] == all_names + ["zeta"]

    deleted = client.put(API + "delete-processcategory",
                         data=json.dumps({"category_id": str(category_tree["OtherChild"].id)}),
                         content_type="application/json")
    assert deleted.status_code == 200, body_of(deleted)[:160]
    # The refreshed list comes from the pre-delete `objects` queryset, which is re-evaluated
    # lazily at serialisation time — so the deleted row is **absent**.
    assert "OtherChild" not in body_of(deleted)
    assert [row["name"] for row in json.loads(body_of(deleted))] == [
        "Child", "Grandchild", "Locked", "Other", "Root", "zeta"]


@pytest.mark.django_db
def test_deleting_a_category_cascades_through_the_tree(client_for, resource_users, resource_rows):
    """The self-FK is `on_delete=CASCADE`, so one `delete-processcategory` of `Root` would
    remove the whole subtree, its recipes and the qualifications that point at it — which
    is exactly what prompt 08 measured and pinned. Prompt 10 §1 turned that into a
    refused request unless the body asks for the cascade: `parent_id`, `category_id` and
    `object_id` are all `CASCADE` (`resources/models.py:33, 57, 104-105`), so a "leaf" is
    only a leaf by accident of the current data. The refusal is the envelope this route
    already uses for a prevented condition (`No access to category selected for deletion!`):
    HTTP 500 JSON `{"detail": "…"}`, which is what the frozen frontend already displays."""
    from resources.models import ProcessCategory, ProcessRecipe, ToolQualification

    client = client_for(resource_users["controller"])
    root = resource_rows["categories"]["Root"]

    # (1) refused: `Root` holds 1 child, 1 recipe and 1 qualification, and nothing is
    # written. `resources/integrity.py::category_dependencies` counts what the delete
    # would take with it.
    refusal = client.put(API + "delete-processcategory",
                         data=json.dumps({"category_id": str(root.id)}),
                         content_type="application/json")
    assert refusal.status_code == 500, body_of(refusal)[:200]
    detail = json.loads(body_of(refusal))["detail"]
    assert detail.startswith("Category object is not empty!"), detail
    assert "1 children, 1 recipes and 1 qualifications" in detail, detail
    assert ProcessCategory.objects.count() == 6
    assert ProcessRecipe.objects.count() == 3
    assert ToolQualification.objects.count() == 4

    # (2) with the explicit flag it is the cascade prompt 08 measured.
    response = client.put(API + "delete-processcategory",
                          data=json.dumps({"category_id": str(root.id), "cascade": True}),
                          content_type="application/json")
    assert response.status_code == 200, body_of(response)[:160]

    assert not ProcessCategory.objects.filter(name__in=("Root", "Child", "Grandchild")).exists()
    assert ProcessCategory.objects.filter(
        name__in=("Other", "OtherChild", "Locked")).count() == 3
    assert not ProcessRecipe.objects.filter(name__in=("rec-Root", "rec-Child",
                                                      "rec-Grandchild")).exists()
    assert ToolQualification.objects.count() == 1
    assert list(ToolQualification.objects.values_list("category_id__name", flat=True)) == ["Other"]

    # (3) the surviving rows are renumbered in the same transaction: `previous_id` stays
    # contiguous `0..n-1` after the subtree is gone (prompt 10 §3).
    assert list(ProcessCategory.objects.order_by("name").values_list("previous_id",
                                                                   flat=True)) == [0, 1, 2]


@pytest.mark.django_db
def test_process_recipe_writes_and_the_bare_success_shape(client_for, resource_users, resource_rows):
    """`create/edit-processrecipes` return the *selected category's* list; the single-object
    pair returns an empty 200 body with **no Content-Type header at all**."""
    from resources.models import ProcessRecipe

    client = client_for(resource_users["controller"])
    root = resource_rows["categories"]["Root"]

    created = client.post(API + "create-processrecipe",
                          data=json.dumps({"selected_category": str(root.id), "name": "z-recipe"}),
                          content_type="application/json")
    assert created.status_code == 200, body_of(created)[:160]
    assert [row["name"] for row in json.loads(body_of(created))] == ["rec-Root", "z-recipe"]

    edited_many = client.put(API + "edit-processrecipes",
                             data=json.dumps([{"id": str(resource_rows["recipes"]["Root"].id),
                                              "active": False}, str(root.id)]),
                             content_type="application/json")
    assert edited_many.status_code == 200, body_of(edited_many)[:160]
    assert [row["name"] for row in json.loads(body_of(edited_many))] == ["rec-Root", "z-recipe"]

    edited_one = client.put(API + "edit-processrecipe",
                            data=json.dumps({"id": str(resource_rows["recipes"]["Child"].id),
                                             "active": True}),
                            content_type="application/json")
    assert edited_one.status_code == 200, body_of(edited_one)[:160]
    assert body_of(edited_one) == "" and "Content-Type" not in edited_one.headers

    deleted_one = client.put(API + "delete-processrecipe",
                             data=json.dumps(str(resource_rows["recipes"]["Grandchild"].id)),
                             content_type="application/json")
    assert deleted_one.status_code == 200, body_of(deleted_one)[:160]
    assert body_of(deleted_one) == ""
    assert not ProcessRecipe.objects.filter(name="rec-Grandchild").exists()

    unknown = client.put(API + "delete-processrecipe", data=json.dumps("12345"),
                         content_type="application/json")
    assert unknown.status_code == 404
    assert body_of(unknown) == '{"detail":"Recipe not found!"}'


@pytest.mark.django_db
def test_tool_writes_and_the_qualification_cascade(client_for, resource_users, resource_rows):
    """`Tool` rows are split by `object_type`; deleting a tool also deletes the qualifications
    that point at it (`object_id` is `on_delete=CASCADE`)."""
    from resources.models import Tool, ToolQualification

    client = client_for(resource_users["controller"])
    tools = resource_rows["tools"]

    created = client.post(API + "create-tool", data=json.dumps({"name": "z-tool"}),
                          content_type="application/json")
    assert created.status_code == 200, body_of(created)[:160]
    assert [row["name"] for row in json.loads(body_of(created))] == ["tool-one", "tool-two", "z-tool"]

    edited = client.put(API + "edit-tools",
                        data=json.dumps([{"id": str(tools["tool_one"].id), "active": False}]),
                        content_type="application/json")
    assert edited.status_code == 200, body_of(edited)[:160]
    assert [row["active"] for row in json.loads(body_of(edited))] == [False, True, True]

    deleted = client.put(API + "delete-tool",
                         data=json.dumps({"tool_id": str(tools["tool_two"].id)}),
                         content_type="application/json")
    assert deleted.status_code == 200, body_of(deleted)[:160]
    assert [row["name"] for row in json.loads(body_of(deleted))] == ["tool-one", "z-tool"]
    assert ToolQualification.objects.count() == 3, "the `Other` qualification cascaded away"

    unknown = client.put(API + "delete-tool", data=json.dumps({"tool_id": "no-such-id"}),
                         content_type="application/json")
    assert unknown.status_code == 404, body_of(unknown)[:120]
    assert body_of(unknown) == '{"detail":"Object not found!"}'


@pytest.mark.django_db
def test_qualification_pair_writes_answer_with_every_row(client_for, resource_users, resource_rows):
    """`add/delete-qualification` are `POST`, and both re-serialise the **whole** table; `id`
    is an ordinary integer primary key, unlike the UUID pks of the other four models."""
    from resources.models import ToolQualification

    client = client_for(resource_users["controller"])
    tool = resource_rows["tools"]["tool_one"]
    locked = resource_rows["categories"]["Locked"]
    payload = {"category_id": str(locked.id), "object_id": str(tool.id)}

    added = client.post(API + "add-qualification", data=json.dumps(payload),
                        content_type="application/json")
    assert added.status_code == 200, body_of(added)[:200]
    rows = json.loads(body_of(added))
    assert len(rows) == 5 and list(rows[0]) == QUALIFICATION_KEYS
    assert all(isinstance(row["id"], int) for row in rows), rows[0]
    assert ToolQualification.objects.count() == 5

    # Prompt 10 §2: the duplicate guard is no longer a read-then-write `if len(found_items)`
    # in front of the serializer (that raced: two sessions both read "no rows" and both
    # inserted, which is how the table gained duplicate pairs). The insert goes first and
    # the `UniqueConstraint` on `(category_id, object_id)` refuses the second writer —
    # reached here through DRF's own constraint validation, so the answer is the same
    # HTTP 500 envelope every other uniqueness violation in this app uses: the
    # **repr of the serializer error dict** in `detail`, and no row is added.
    duplicate = client.post(API + "add-qualification", data=json.dumps(payload),
                            content_type="application/json")
    assert duplicate.status_code == 500
    detail = json.loads(body_of(duplicate))["detail"]
    assert "non_field_errors" in detail and "unique" in detail, detail
    assert ToolQualification.objects.count() == 5

    created_id = max(row["id"] for row in rows)
    removed = client.post(API + "delete-qualification", data=json.dumps(str(created_id)),
                          content_type="application/json")
    assert removed.status_code == 200, body_of(removed)[:200]
    assert len(json.loads(body_of(removed))) == 4

    missing = client.post(API + "delete-qualification", data=json.dumps("99999"),
                          content_type="application/json")
    assert missing.status_code == 404
    assert body_of(missing) == '{"detail":"Object not found!"}'

    # A `category_id`/`object_id` pair naming no row is *not* a 400 either: the serializer's
    # "Invalid pk" error reaches the client as an HTTP 500 `detail` string.
    bad_object = client.post(API + "add-qualification",
                             data=json.dumps({"category_id": str(locked.id),
                                              "object_id": str(uuid.uuid4())}),
                             content_type="application/json")
    assert bad_object.status_code == 500
    assert "Invalid pk" in json.loads(body_of(bad_object))["detail"]


@pytest.mark.django_db
def test_the_equipment_cap_is_off_by_one(client_for, resource_users, resource_rows):
    """`count > 52` (views.py:469/562) allows a 53rd row and rejects the 54th — with HTTP 500."""
    from resources.models import Tool

    client = client_for(resource_users["controller"])
    # Two `object_type=0` rows come from `resource_rows`; 50 more bring the count to 52.
    Tool.objects.bulk_create([Tool(name=f"filler-{n:02d}", object_type=0) for n in range(50)])
    assert Tool.objects.filter(object_type=0).count() == 52

    accepted = client.post(API + "create-tool", data=json.dumps({"name": "the-53rd"}),
                           content_type="application/json")
    assert accepted.status_code == 200, body_of(accepted)[:160]

    rejected = client.post(API + "create-tool", data=json.dumps({"name": "the-54th"}),
                           content_type="application/json")
    assert rejected.status_code == 500
    assert body_of(rejected) == '{"detail":"Maximum amount of equipment reached!"}'
    assert Tool.objects.filter(object_type=0).count() == 53


@pytest.mark.django_db
def test_the_operator_cap_uses_a_different_message(client_for, resource_users, resource_rows):
    """Same off-by-one guard for `object_type=1`; only the wording differs (views.py:563)."""
    from resources.models import Tool

    client = client_for(resource_users["controller"])
    Tool.objects.bulk_create([Tool(name=f"op-filler-{n:02d}", object_type=1) for n in range(51)])
    assert Tool.objects.filter(object_type=1).count() == 52

    accepted = client.post(API + "create-operator", data=json.dumps({"name": "the-53rd"}),
                           content_type="application/json")
    assert accepted.status_code == 200, body_of(accepted)[:160]

    rejected = client.post(API + "create-operator", data=json.dumps({"name": "the-54th"}),
                           content_type="application/json")
    assert rejected.status_code == 500
    assert body_of(rejected) == '{"detail":"Maximum number of operators reached!"}'
    assert Tool.objects.filter(object_type=1).count() == 53


# ----------------------------------------------------------------------------------
# §6 of docs/api/resources.md — the access filter, as measured (prompt 09 fixes it)
# ----------------------------------------------------------------------------------


def visible(client, body=False):
    """The names `get-processcategories` shows for that session, in response order."""
    response = client.put(API + "get-processcategories", data=json.dumps(body),
                          content_type="application/json")
    assert response.status_code == 200, body_of(response)[:160]
    return [row["name"] for row in json.loads(body_of(response))]


@pytest.mark.django_db
def test_category_visibility_of_the_three_users(client_for, resource_users, resource_rows):
    """Prompt 08 measured the cascade as hiding a direct child **but not a grandchild**
    (`views.py:161-174`: the second loop reaches exactly one level). That measurement froze
    defect C1, so prompt 09 corrected the pin: `user_b` loses `Grandchild` as well, and
    `tests/test_resources_access.py` carries the leak reproduction that proves the
    old shape."""
    assert visible(client_for(resource_users["user_open"])) == [
        "Child", "Grandchild", "Locked", "Other", "OtherChild", "Root"]
    assert visible(client_for(resource_users["user_a"])) == [
        "Child", "Grandchild", "Other", "OtherChild", "Root"]
    # `user_b` (bit 1 only) loses `Root` and therefore its **whole** subtree; the
    # unrestricted `Other` branch stays.
    assert visible(client_for(resource_users["user_b"])) == [
        "Other", "OtherChild"]


@pytest.mark.django_db
def test_hiding_a_category_hides_its_recipes_and_qualifications(client_for, resource_users,
                                                                resource_rows):
    """The queryset-level `.exclude(category_id__in=...)` always worked; prompt 09 made
    the set it filters on transitively closed, so `user_b` now loses the recipes and
    the qualification hanging off the hidden subtree too (its own count drops from the
    prompt-08 pin (3, 1, 2) to (2, 0, 1))."""
    for user, counts in (("user_open", (6, 3, 4)), ("user_a", (5, 3, 4)), ("user_b", (2, 0, 1))):
        body = json.loads(body_of(
            client_for(resource_users[user]).get(API + "get-active-resources")))
        assert list(body) == ACTIVE_RESOURCES_KEYS
        assert [len(body[key]) for key in ("categories", "recipes", "qualifications")] == list(counts), (
            user, {key: len(body[key]) for key in ACTIVE_RESOURCES_KEYS})
        # `Tool` rows carry no category FK, so tools/operators are never filtered.
        assert [len(body[key]) for key in ("tools", "operators")] == [2, 1], user

    # `POST get-processrecipes` for a category the user may not see: the queryset filter
    # empties the list. Prompt 09 fixed the shape of that guard's comparison (a **str**
    # against a set of **UUIDs** was always False), which makes the
    # `return Response({}, 200)` branch at `views.py:486-488` *reachable* — and prompt 09
    # deliberately left it out: turning a JSON list `[]` into the object `{}` is a
    # response-shape change the frozen frontend was never asked for (`docs/api/resources.md`
    # §6, decision D2). The observable body stays the list.
    hidden = client_for(resource_users["user_b"]).post(
        API + "get-processrecipes",
        data=json.dumps({"category_id": str(resource_rows["categories"]["Root"].id)}),
        content_type="application/json")
    assert hidden.status_code == 200, body_of(hidden)[:160]
    assert body_of(hidden) == "[]"



# ----------------------------------------------------------------------------------
# §2 continuation — the missing-body matrix at staff level
#
# `check_authentication` runs inside `try:`/`except:`, but every *body access* in these
# views happens outside it, so a missing key escapes the view and Django answers its
# HTML `Server Error (500)` page instead of JSON. Measured for all 25 API
# (route, verb) pairs; `Client(raise_request_exception=False)` is what lets the test
# see it at all.
# ----------------------------------------------------------------------------------

# (route, verb, status, kind) — one row per API route and implemented verb.
NO_BODY_ROWS = [
    ("create-sampletype", "post", 500, "json"),
    ("get-sampletypes", "put", 200, "json"),
    ("edit-sampletypes", "put", 200, "json"),
    ("delete-sampletype", "put", 500, "html"),
    ("create-processcategory", "post", 500, "json"),
    ("get-processcategories", "put", 200, "json"),
    ("edit-processcategories", "put", 200, "json"),
    ("delete-processcategory", "put", 500, "html"),
    ("create-processrecipe", "post", 500, "html"),
    ("get-processrecipes", "get", 200, "json"),
    ("get-processrecipes", "post", 500, "html"),
    ("edit-processrecipes", "put", 500, "html"),
    ("edit-processrecipe", "put", 500, "html"),
    ("delete-processrecipe", "put", 404, "json"),
    ("get-tools", "put", 200, "json"),
    ("create-tool", "post", 500, "html"),
    ("edit-tools", "put", 200, "json"),
    ("delete-tool", "put", 500, "html"),
    ("get-operators", "put", 200, "json"),
    ("create-operator", "post", 500, "html"),
    ("edit-operators", "put", 200, "json"),
    ("delete-operator", "put", 500, "html"),
    ("add-qualification", "post", 500, "html"),
    ("delete-qualification", "post", 404, "json"),
    ("get-active-resources", "get", 200, "json"),
]

# `APIException(str(serializer.errors))` puts the **repr of the DRF error dict** into the
# 500 body, so this is the exact text a client sees for a missing required field.
REQUIRED_500_DETAIL = ("{'name': [ErrorDetail(string='This field is required.', "
                       "code='required')]}")
NO_BODY_EXACT_BODIES = {
    ('create-sampletype', 'post'): '{"detail":"' + REQUIRED_500_DETAIL + '"}',
    ('create-processcategory', 'post'): '{"detail":"' + REQUIRED_500_DETAIL + '"}',
    # `NotFound('...')` messages reach the client verbatim.
    ('delete-processrecipe', 'put'): '{"detail":"Recipe not found!"}',
    ('delete-qualification', 'post'): '{"detail":"Object not found!"}',
}


@pytest.mark.parametrize("route, verb, status, kind", NO_BODY_ROWS,
                         ids=[f"{route}-{verb.upper()}" for route, verb, _, _ in NO_BODY_ROWS])
@pytest.mark.django_db
def test_a_request_with_no_body_at_all(route, verb, status, kind, client_for, resource_users,
                                        resource_rows, sampletypes):
    """DRF hands an empty body to `request.data` as an empty `QueryDict`; the views index it
    outside their `try:` blocks, and nine of them answer with Django's HTML error page."""
    assert len(NO_BODY_ROWS) == 25  # 24 API routes, `get-processrecipes` serving two verbs

    client = client_for(resource_users["controller"])
    response = getattr(client, verb)(API + route)

    assert response.status_code == status, f"{route} {verb.upper()}: {body_of(response)[:120]}"
    if kind == "html":
        assert response["Content-Type"].startswith("text/html")
        assert HTML_500_MARKER in body_of(response)
    else:
        assert response["Content-Type"] == "application/json"
        if (route, verb) in NO_BODY_EXACT_BODIES:
            assert body_of(response) == NO_BODY_EXACT_BODIES[(route, verb)]


# ----------------------------------------------------------------------------------
# §6 of docs/api/resources.md — the per-request access guards are dead code (prompt 09)
#
# Every explicit check compares values of incompatible types: `request.data[...]` is a **str**,
# `instance.category_id` is a **`ProcessCategory` instance** (the FK attribute is `category_id`,
# its column `category_id_id`), and `getRestrictedCategories` returns a set of **UUID** objects
# (`excluded_categories.add(instance.id)`, views.py:159/168). `in` is therefore always False
# for the FK comparisons, and str-vs-UUID always False for the body comparisons: writes to
# categories the same session cannot **see** go through. Measured with a staff claim on
# `user_b` (`check_authentication_staff` trusts the `stf` claim — its DB re-read is commented
# out at `shared/views.py:48`).
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_restricted_controller_cannot_write_through_its_own_category_filter(client_for,
                                                                            resource_users,
                                                                            resource_rows):
    """Prompt 08 measured the eight category-scoped write guards as **dead code** —
    `str`/model instances compared to a set of `uuid.UUID` objects — and pinned every
    write below as accepted (`test_a_restricted_controller_writes_through_its_own_category_filter`).
    That was the leak prompt 09 §5 closes: the same calls are now refused with the
    envelope those routes already use for a prevented condition, HTTP 500 and
    `{"detail": "<the view's own message>"}`, and nothing is written.

    `tests/test_resources_access.py` carries the same matrix plus the proof that an
    unrestricted session still performs all of it."""
    from resources.models import ProcessCategory, ProcessRecipe, ToolQualification

    client = client_for(resource_users["user_b"], stf=True)
    categories = resource_rows["categories"]
    recipes = resource_rows["recipes"]

    def refusal(route, verb, payload, message):
        response = getattr(client, verb)(API + route, data=json.dumps(payload),
                                        content_type="application/json")
        assert response.status_code == 500, (route, body_of(response)[:160])
        assert json.loads(body_of(response)) == {"detail": message}, (route, body_of(response)[:160])

    # (1) create a recipe on `Locked`, a category this session cannot see: views.py:433-435.
    refusal("create-processrecipe", "post",
            {"selected_category": str(categories["Locked"].id), "name": "on-locked"},
            "No access to category selected for recipe!")

    # (2) qualify `Locked` with a tool: views.py:788-793.
    refusal("add-qualification", "post",
            {"category_id": str(categories["Locked"].id),
             "object_id": str(resource_rows["tools"]["tool_one"].id)},
            "No access to category selected for the qualification!")

    # (3) edit a recipe whose category is hidden, single and plural: views.py:540-546, 509-511.
    refusal("edit-processrecipe", "put",
            {"id": str(recipes["Child"].id), "active": False},
            "No access to category that the recipe belongs to!")
    refusal("edit-processrecipes", "put",
            [{"id": str(recipes["Root"].id), "active": False}, str(categories["Root"].id)],
            "No access to category that the recipe belongs to!")

    # (4) edit the hidden `Root` category itself: views.py:357-361.
    refusal("edit-processcategories", "put",
            [{"id": str(categories["Root"].id), "active": False}],
            "No access to one or more categories!")

    # (5) delete a recipe and a qualification on hidden categories: views.py:571-577, 825-831.
    refusal("delete-processrecipe", "put", str(recipes["Root"].id),
            "No access to category that the recipe belongs to!")
    refusal("delete-qualification", "post",
            str(resource_rows["qualifications"]["Child"].id),
            "No access to category that the qualification belongs to!")

    # (6) delete the hidden `Locked` category outright: views.py:395-406 — a str compared to
    # a set of UUIDs pre-fix, so the guard was dead and `Locked` disappeared.
    refusal("delete-processcategory", "put", {"category_id": str(categories["Locked"].id)},
            "No access to category selected for deletion!")

    # Nothing was written: the tables still hold exactly the fixture rows.
    assert ProcessCategory.objects.count() == 6, ProcessCategory.objects.values_list("name", flat=True)
    assert ProcessRecipe.objects.count() == 3
    assert ToolQualification.objects.count() == 4
    assert ProcessCategory.objects.get(name="Root").active is True
    assert not ProcessRecipe.objects.filter(name="on-locked").exists()


# ----------------------------------------------------------------------------------
# §8 of docs/api/resources.md — the N+1 costs, pinned as measured (prompt 10 fixes them)
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_restricted_category_scan_costs_one_query_per_level_not_one_per_row(
        client_for, resource_users, resource_rows, django_assert_num_queries):
    """Prompt 08 pinned the scan as `1 + 1 + 3 + 1 = 6` queries for the 6-row fixture tree
    (the queryset iterated twice at `views.py:147`/`:162`, then one SELECT per FK hop at
    `:166` with no `select_related`). That N+1 shape was part of defect C1's cost, and
    prompt 09 §7 removed it: the shape of the tree is read with a single `.values()`
    query and the parent is joined, so the budget is flat in the number of rows.
    `tests/test_resources_access.py::test_the_query_budget_of_a_100_category_tree_...`
    pins the flat budget for a 100-row tree (was 200, now the same 2)."""
    client = client_for(resource_users["user_a"])
    open_client = client_for(resource_users["user_open"])

    with django_assert_num_queries(1):  # no scan at all for an unrestricted session
        open_client.put(API + "get-processcategories", data=json.dumps(False),
                        content_type="application/json")

    # 1 (the tree: id, parent, masks in one query) + 1 (the response queryset).
    with django_assert_num_queries(2):
        client.put(API + "get-processcategories", data=json.dumps(False),
                   content_type="application/json")


@pytest.mark.django_db
def test_qualification_object_type_costs_no_extra_query(client_for, resource_users,
                                                       resource_rows, django_assert_num_queries):
    """`ToolQualification.object_type` is a property over the `object_id` FK
    (`resources/models.py:104-106`), so serialising N qualifications used to issue N extra
    SELECTs. That N+1 was prompt 10 §5's, and the join is declared now
    (`.select_related('object_id')` in every queryset that serialises them), so the cost
    is one query per response **section**, flat in the number of rows: the unrestricted
    session goes from the prompt-08 pin of 9 (5 response querysets + 4 `object_type` hops)
    to 5, and `user_b` from 7 (5 + 1 scan + 1 hop) to 6 (5 + 1 scan)."""
    # An unrestricted session: 5 querysets (categories, recipes, qualifications, tools,
    # operators); the `object_type` property resolves from the join.
    with django_assert_num_queries(5):
        client_for(resource_users["user_open"]).get(API + "get-active-resources")

    # `user_b` keeps 1 qualification after the transitive category filter -> 5 + 1 scan.
    with django_assert_num_queries(6):
        client_for(resource_users["user_b"]).get(API + "get-active-resources")


# ----------------------------------------------------------------------------------
# §2 continuation, backup level — what the `spr` claim unlocks
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_superuser_claim_reaches_the_backup_views(client_for, resource_users, resource_rows):
    """`spr=true` clears `check_authentication_superuser` (the claim is what is read), and the
    three read-only backup routes answer 200 with the shapes `shared/backup.py` produces for
    an empty `Backup*` table set. No file work happens on these three routes."""
    client = client_for(resource_users["user_a"], spr=True)

    status_body = client.get(API + "get-resources-backup-status")
    assert status_body.status_code == 200, body_of(status_body)[:200]
    assert status_body["Content-Type"] == "application/json"
    assert json.loads(body_of(status_body)) == {
        "internal": {"last_update": ""}, "external": {"last_update": ""}}

    log_body = client.get(API + "get-resources-backup-event-log-data")
    assert log_body.status_code == 200, body_of(log_body)[:200]
    assert log_body["Content-Type"] == "application/json"
    assert body_of(log_body) == "[]"

    # The clear route is the same bare-success shape as `edit/delete-processrecipe`:
    # 200, empty body, **no Content-Type header**.
    cleared = client.get(API + "clear-resources-backup-event-log-data")
    assert cleared.status_code == 200, body_of(cleared)[:200]
    assert body_of(cleared) == "" and "Content-Type" not in cleared.headers
    assert body_of(client.get(API + "get-resources-backup-event-log-data")) == "[]"
