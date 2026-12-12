"""Phase 4c regression net for prompt 10 (`prompts/10-sub-resources-crud.md`).

Where `tests/test_resources_contract.py` freezes what the frozen frontend sees today
(verbs, status codes, bodies) and `tests/test_resources_access.py` owns prompt 09's
category masks, this file pins what **prompt 10 changes**:

* §1 — the `on_delete=CASCADE` edges are refused or reported instead of silent;
* §2 — `Lower()` name uniqueness, the `(category_id, object_id)` uniqueness of
  `ToolQualification`, and the data-repair helpers that make the constraint buildable;
* §3 — `previous_id` as a maintained, contiguous column per ordering group, written
  under `select_for_update()` locks inside `transaction.atomic()`, plus the self-FK
  cycle refused at write time;
* §4 — the validators whose absence corrupted scheduling (`week_days`, the
  `start_time`/`end_time` pair, `batch_size`, `custom_settings`, `protocol`);
* §5 — one transaction per write request: a failing item leaves no earlier item behind.

The API-level tests reuse `tests/conftest.py`'s `resource_users` / `category_tree`
/ `resource_rows` / `client_for` fixtures, so every write goes through the real URL
routes with a real JWT cookie, exactly as the contract file does.
"""

import json
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import connection, connections, transaction
from django.db.utils import DatabaseError, IntegrityError

API = "/api/"


def body_of(response):
    return response.content.decode("utf-8", "replace")


def detail_of(response):
    return json.loads(body_of(response))["detail"]


def positions(model, **filters):
    """`previous_id` of one ordering group, in the order that group is listed by."""
    rows = model.objects.filter(**filters) if filters else model.objects.all()
    return list(rows.order_by("name", "id").values_list("previous_id", flat=True))


# ------------------------------------------------------------------------------------
# §1 — the cascade deletes are destructive, and now guarded
# ------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_delete_processcategory_refuses_a_category_that_is_not_empty(client_for, resource_users,
                                                                   resource_rows):
    """Prompt 10 §1: `Root` holds a child, a recipe and a qualification, and the call
    that used to take all of them now answers the app's own error envelope and writes
    nothing (`resources/integrity.py::category_dependencies` counts the damage)."""
    from resources.models import ProcessCategory, ProcessRecipe, ToolQualification

    client = client_for(resource_users["controller"])
    root = resource_rows["categories"]["Root"]

    response = client.put(API + "delete-processcategory",
                          data=json.dumps({"category_id": str(root.id)}),
                          content_type="application/json")

    assert response.status_code == 500, body_of(response)[:200]
    assert response["Content-Type"] == "application/json", "the envelope the frontend parses"
    detail = detail_of(response)
    assert detail.startswith("Category object is not empty!"), detail
    assert "1 children, 1 recipes and 1 qualifications" in detail, detail

    # Nothing was written.
    assert ProcessCategory.objects.count() == 6
    assert ProcessRecipe.objects.count() == 3
    assert ToolQualification.objects.count() == 4
    assert ProcessCategory.objects.filter(name="Root").exists()


@pytest.mark.django_db
def test_delete_processcategory_cascade_removes_the_whole_subtree(client_for, resource_users,
                                                                 resource_rows):
    """With `"cascade": true` the delete is exactly the cascade prompt 08 measured —
    three levels, their recipes and the qualifications pointing at them — and the rows
    that survive are renumbered in the same transaction (§3)."""
    from resources.models import ProcessCategory, ProcessRecipe, ToolQualification

    client = client_for(resource_users["controller"])
    root = resource_rows["categories"]["Root"]

    response = client.put(API + "delete-processcategory",
                          data=json.dumps({"category_id": str(root.id), "cascade": True}),
                          content_type="application/json")

    assert response.status_code == 200, body_of(response)[:200]
    assert not ProcessCategory.objects.filter(
        name__in=("Root", "Child", "Grandchild")).exists()
    assert not ProcessRecipe.objects.filter(
        name__in=("rec-Root", "rec-Child", "rec-Grandchild")).exists()
    assert list(ToolQualification.objects.values_list("category_id__name",
                                                     flat=True)) == ["Other"]
    assert positions(ProcessCategory) == [0, 1, 2]


@pytest.mark.django_db
def test_delete_processcategory_still_deletes_a_leaf_without_the_flag(client_for, resource_users,
                                                                     resource_rows):
    """The guard refuses a category that is **not** empty; `OtherChild` has no child,
    recipe or qualification, so the plain call still works and the rest of the table is
    renumbered (§3's contiguity through a delete)."""
    from resources.models import ProcessCategory

    client = client_for(resource_users["controller"])
    leaf = resource_rows["categories"]["OtherChild"]

    response = client.put(API + "delete-processcategory",
                          data=json.dumps({"category_id": str(leaf.id)}),
                          content_type="application/json")

    assert response.status_code == 200, body_of(response)[:200]
    assert not ProcessCategory.objects.filter(name="OtherChild").exists()
    assert positions(ProcessCategory) == [0, 1, 2, 3, 4]


@pytest.mark.django_db
def test_deleting_a_tool_reports_the_qualifications_it_takes_with_it(client_for, resource_users,
                                                                   resource_rows, caplog):
    """Prompt 10 §1.3: `ToolQualification.object_id` is `on_delete=CASCADE`, so retiring
    a piece of equipment removes its qualifications. The delete itself stays (it is the
    only way the frontend has, and refusing it would be a response-shape change); what
    is added is the count, logged **before** the rows go."""
    from resources.models import Tool, ToolQualification

    client = client_for(resource_users["controller"])
    tool = resource_rows["tools"]["tool_one"]  # qualified for Root, Child, Grandchild
    assert ToolQualification.objects.filter(object_id=tool).count() == 3

    with caplog.at_level("WARNING", logger="azura.resources"):
        response = client.put(API + "delete-tool",
                              data=json.dumps({"tool_id": str(tool.id)}),
                              content_type="application/json")

    assert response.status_code == 200, body_of(response)[:200]
    assert not Tool.objects.filter(name="tool-one").exists()
    assert ToolQualification.objects.count() == 1, "the three qualifications cascaded away"

    events = [record.message for record in caplog.records
              if "tool_delete_loses_qualifications" in record.message]
    assert len(events) == 1, events
    assert f"tool={tool.id} qualifications=3" in events[0], events


def test_every_cascade_edge_of_the_resources_schema_is_known():
    """Prompt 10 §1.4 spelled out as a test: a new `on_delete=CASCADE` in
    `resources/models.py` has to be accounted for here, because each of them is a
    delete the frontend can trigger through a different route."""
    from resources.models import (ProcessCategory, ProcessRecipe, SampleType, Tool,
                                  ToolQualification)

    edges = set()
    for model in (SampleType, ProcessCategory, ProcessRecipe, Tool, ToolQualification):
        for field in model._meta.get_fields():
            # Django 6.1 keeps `on_delete` on the relation object, not the column:
            # for a forward FK that is `field.remote_field` (a `ManyToOneRel`), and the
            # reverse entries carry the *column* as `remote_field`, so the concrete
            # forward FKs are the only ones counted here.
            relation = field.remote_field
            on_delete = getattr(relation, "on_delete", None) if relation else None
            if field.concrete and field.is_relation and on_delete is not None \
                    and on_delete.__name__ == "CASCADE":
                edges.add(f"{model.__name__}.{field.name}")
                edges.add(f"{model.__name__}.{field.name}")

    assert edges == {"ProcessCategory.parent_id",       # the whole subtree
                     "ProcessRecipe.category_id",       # a category delete takes its recipes
                     "ToolQualification.category_id",   # ... and its qualifications
                     "ToolQualification.object_id"}, edges  # a tool delete takes those



# ------------------------------------------------------------------------------------
# §2 — uniqueness semantics: `Lower()` names, the qualification pair, the repairs
# ------------------------------------------------------------------------------------


@pytest.fixture
def sample_types():
    """Two sample-type rows, so the sample endpoints have something to collide with.

    The names are lower-case on purpose: the case-insensitive rule of prompt 10 §2 is
    about what a *differently cased* body does to a row that already exists.
    """
    from resources.models import SampleType

    return {"alpha": SampleType.objects.create(name="alpha"),
            "beta": SampleType.objects.create(name="beta", active=False, unit="ml")}


@pytest.mark.django_db
def test_a_name_colliding_only_in_case_is_refused(client_for, resource_users, sample_types):
    """Prompt 10 §2: `unique=True` is case-**sensitive** in PostgreSQL, so `ALPHA` next to
    `alpha` used to insert a second row the frontend renders as the first one. The
    `UniqueConstraint(Lower('name'))` (`resources/models.py`, migration `0003_...`) is the
    decision; the refusal keeps the envelope this route already uses for a duplicate
    name — HTTP 500 JSON `{"detail": "{'name': […]}"}` — because DRF cannot turn an
    **expression** constraint into a field validator, so `SampleTypeSerializer.validate_name`
    reproduces it and the constraint stays the backstop for the race."""
    from resources.models import SampleType

    client = client_for(resource_users["controller"])

    response = client.post(API + "create-sampletype",
                           data=json.dumps({"name": "ALPHA"}),
                           content_type="application/json")

    assert response.status_code == 500, body_of(response)[:200]
    assert response["Content-Type"] == "application/json", "the envelope the frontend parses"
    detail = detail_of(response)
    assert "'name'" in detail, detail
    assert "already exists" in detail and "ignoring case" in detail, detail

    assert SampleType.objects.count() == 2, "and nothing was written"


@pytest.mark.django_db
def test_a_category_name_colliding_only_in_case_is_refused(client_for, resource_users,
                                                          resource_rows):
    """The same rule for `ProcessCategory.name` (`unique_processcategory_name_ci`): two
    categories that differ only by case would split the tree the access mask of prompt 09
    walks, so one user would see `Root`'s restriction and another user `root`'s."""
    from resources.models import ProcessCategory

    client = client_for(resource_users["controller"])

    response = client.post(API + "create-processcategory",
                           data=json.dumps({"name": "ROOT"}),
                           content_type="application/json")

    assert response.status_code == 500, body_of(response)[:200]
    assert "A category with this name already exists, ignoring case!" in detail_of(response)
    assert ProcessCategory.objects.count() == 6


@pytest.mark.django_db
def test_an_operator_cannot_reuse_the_name_of_a_tool(client_for, resource_users, resource_rows):
    """Prompt 10 §2 asked whether `Tool.name` being unique **across** tools and operators
    is intended. Kept as intended — one table, one name space — and the refusal says so,
    because `create-operator` otherwise collides with a row the caller does not consider
    the same kind of object. A `(name, object_type)` constraint is a schema change and is
    therefore only proposed, never shipped."""
    from resources.models import Tool

    client = client_for(resource_users["controller"])

    same_as_tool = client.post(API + "create-operator",
                               data=json.dumps({"name": "TOOL-ONE"}),
                               content_type="application/json")
    assert same_as_tool.status_code == 500, body_of(same_as_tool)[:200]
    assert "A tool or operator with this name already exists, ignoring case!" in \
        detail_of(same_as_tool)

    # A differently cased tool name is refused too, by `ToolSerializer.validate_name`;
    # the **exact**-case duplicate keeps DRF's own `UniqueValidator` wording, which
    # `tests/test_resources_contract.py` pins and prompt 10 §5 says must not change.
    renamed = client.put(API + "edit-tools",
                         data=json.dumps([{"id": str(resource_rows["tools"]["tool_two"].id),
                                          "name": "TOOL-ONE"}]),
                         content_type="application/json")
    assert renamed.status_code == 500, body_of(renamed)[:200]
    assert "ignoring case" in detail_of(renamed), detail_of(renamed)

    exact = client.put(API + "edit-tools",
                       data=json.dumps([{"id": str(resource_rows["tools"]["tool_two"].id),
                                        "name": "tool-one"}]),
                       content_type="application/json")
    assert exact.status_code == 500, body_of(exact)[:200]
    assert "with this name already exists" in detail_of(exact), detail_of(exact)

    assert Tool.objects.count() == 3


@pytest.mark.django_db
def test_an_edit_of_a_row_keeps_its_own_name(client_for, resource_users, resource_rows):
    """The guard must not turn into "you may not edit a row that has a name": editing any
    other attribute of a named row, and editing the name to one that only **that** row
    holds, both still answer 200."""
    from resources.models import Tool

    client = client_for(resource_users["controller"])
    tool = resource_rows["tools"]["tool_one"]

    response = client.put(API + "edit-tools",
                          data=json.dumps([{"id": str(tool.id), "name": "Tool-One"}]),
                          content_type="application/json")

    assert response.status_code == 200, body_of(response)[:200]
    # `unique_tool_name_ci` holds the write back: `Tool-One` and `tool-one` cannot coexist,
    # so the row is renamed, not duplicated.
    assert Tool.objects.count() == 3
    assert Tool.objects.filter(name="Tool-One").exists()


@pytest.mark.django_db
def test_the_new_unique_constraints_are_in_the_database_and_not_only_in_python():
    """The `Lower()` and pair constraints are what holds under concurrency; a serializer
    check is only ever a read. So the four indexes created by
    `resources/migrations/0003_integrity_constraints.py` are asserted against
    PostgreSQL's own catalog, and a missing one is a migration bug rather than a
    passing test."""
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("""
            select tablename, indexname
            from pg_indexes
            where tablename in ('resources_sampletype', 'resources_processcategory',
                                'resources_tool', 'resources_toolqualification')
        """)
        rows = cursor.fetchall()

    indexed = {}
    for table, index in rows:
        indexed.setdefault(table, set()).add(index)

    assert "unique_sampletype_name_ci" in indexed["resources_sampletype"], indexed
    assert "unique_processcategory_name_ci" in indexed["resources_processcategory"], indexed
    assert "unique_tool_name_ci" in indexed["resources_tool"], indexed
    assert "unique_qualification_pair" in indexed["resources_toolqualification"], indexed


@pytest.mark.django_db
def test_the_database_refuses_what_the_serializer_check_cannot(resource_rows):
    """The serializer's `name__iexact` lookup and the removed
    `if len(found_items)` duplicate test are both reads: two sessions can pass them at
    once. Inside one rolled-back transaction, the constraints are what answer instead —
    an `IntegrityError` naming the constraint, so the table cannot be left holding
    `Beta`/`beta` or the same `(category_id, object_id)` pair twice (C31)."""
    from resources.models import SampleType, Tool, ToolQualification

    with transaction.atomic():
        SampleType.objects.create(name="gamma")

        try:
            with transaction.atomic():
                SampleType.objects.create(name="GAMMA")
            raise AssertionError("a case-insensitive name collision inserted")
        except IntegrityError as error:
            assert "unique_sampletype_name_ci" in str(error), str(error)

        pair = {"category_id": resource_rows["categories"]["Locked"],
                "object_id": resource_rows["tools"]["tool_two"]}
        ToolQualification.objects.create(**pair)
        try:
            with transaction.atomic():
                ToolQualification.objects.create(**pair)
            raise AssertionError("a duplicate qualification pair inserted")
        except IntegrityError as error:
            assert "unique_qualification_pair" in str(error), str(error)

        # A `Tool` name colliding with an operator's name across `object_type`.
        try:
            with transaction.atomic():
                Tool.objects.create(name="OPER-ONE", object_type=0)
            raise AssertionError("a tool reused an operator's name")
        except IntegrityError as error:
            assert "unique_tool_name_ci" in str(error), str(error)

        # Everything above is the shape the test has to leave behind: the transaction
        # is rolled back instead of committed, so the fixture rows stay exactly as they
        # were created.
        transaction.set_rollback(True)


@pytest.fixture
def repair_probe():
    """A scratch schema shadowing the `resources` tables, so the raw-SQL repair helpers
    of `resources/integrity.py` can be exercised on the data shapes the live
    constraints forbid - without dropping or touching anything real.

    Every helper in that module is raw SQL against **unqualified** table names, which is
    what lets a migration run it independently of the model state, and it is the same
    property PostgreSQL uses to resolve a name through `search_path`. `create table
    ... (like public.x including defaults)` copies the column definitions and their
    defaults but **no** constraint or index, so the probe holds exactly the rows the
    fixtures made plus whatever bad shape a test writes. The `finally` puts the
    session's `search_path` back, because the connection outlives the test.
    """
    from django.db import connection

    tables = ("resources_sampletype", "resources_processcategory", "resources_tool",
              "resources_processrecipe", "resources_toolqualification")

    with connection.cursor() as cursor:
        cursor.execute("create schema repair_probe")
        for table in tables:
            cursor.execute(f"create table repair_probe.{table} "
                           f"(like public.{table} including defaults)")

        # `ProcessRecipe.id`/`ToolQualification.id` are `AutoField`s, i.e. **identity**
        # columns, and `like ... including defaults` does not copy an identity - so the
        # copy would reject Django's `INSERT`, which supplies no pk. A sequence of its
        # own, started above the copied rows, replaces it. The other four pks are UUIDs
        # Django generates client-side, so they need nothing.
        for table in ("resources_processrecipe", "resources_toolqualification"):
            sequence = f"repair_probe.{table}_id_seq"
            cursor.execute(f"create sequence {sequence}")
            cursor.execute(f"select setval('{sequence}', "
                           f"coalesce((select max(id) from repair_probe.{table}), 0) + 1)")
            cursor.execute(f"alter table repair_probe.{table} alter column id "
                           f"drop identity if exists")
            cursor.execute(f"alter table repair_probe.{table} alter column id "
                           f"set default nextval('{sequence}')")

        cursor.execute("set search_path to repair_probe, public")

    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("reset search_path")
            cursor.execute("drop schema repair_probe cascade")


@pytest.mark.django_db
def test_the_migration_reports_a_case_collision_it_cannot_resolve(repair_probe,
                                                                 resource_rows):
    """Prompt 10 §2, the half that decides **not** to rename a row: a name is what every
    other row and the frontend point at, so `0002_...` names the colliding rows and stops
    with a `RuntimeError` instead of letting `0003_...` die with an opaque
    `IntegrityError`. Report is per table: a tool named like a sample type is not a
    collision, because no route could confuse the two."""
    from resources.integrity import case_colliding_names
    from resources.models import SampleType, Tool

    Tool.objects.create(name="Beta", object_type=0)
    Tool.objects.create(name="BETA", object_type=0)
    SampleType.objects.create(name="Beta")

    assert case_colliding_names() == [("resources_tool", "beta", 2, "Beta, BETA")]

    # The migration's own wording, so the operator can see table, name and row count.
    # `repair_rows` takes `(apps, schema_editor)` and ignores both - every helper it
    # calls is raw SQL against the column names - which is what lets the same function
    # run against the probe tables here. The module name starts with a digit, so it
    # can only be reached through `importlib`.
    from importlib import import_module

    repairs = import_module("resources.migrations.0002_integrity_repairs")
    try:
        repairs.repair_rows(None, None)
    except RuntimeError as error:
        assert "case-insensitive name collisions" in str(error), str(error)
        assert "resources_tool" in str(error) and "collide as 'beta' in 2 rows" in \
            str(error), str(error)
    else:
        pytest.fail("the migration repaired a collision silently instead of reporting it")


@pytest.mark.django_db
def test_the_repair_of_duplicate_qualifications_keeps_the_lowest_id(repair_probe,
                                                                   resource_rows):
    """`dedupe_qualification_pairs` (defect C31's data half) keeps the lowest `id` of a
    pair and removes the rest, so the pair the scheduler would otherwise count twice
    survives exactly once - and running the repair again answers `(0, 0)`, which is
    what lets the migration be replayed against a copy of deployed data."""
    from resources.integrity import dedupe_qualification_pairs
    from resources.models import ToolQualification

    category = resource_rows["categories"]["Locked"]
    tool = resource_rows["tools"]["tool_two"]
    for _ in range(3):
        ToolQualification.objects.create(category_id=category, object_id=tool)

    assert dedupe_qualification_pairs() == (1, 2)
    assert ToolQualification.objects.filter(category_id=category).count() == 1
    assert dedupe_qualification_pairs() == (0, 0), "idempotent"

    # Only the redundant members of a pair are deleted: every fixture row survives.
    assert ToolQualification.objects.count() == 5


@pytest.mark.django_db
def test_the_recipe_repairs_fix_what_the_new_validators_would_refuse(repair_probe,
                                                    resource_rows):
    """`batch_size = 0` and a `custom_settings` JSON **string** holding JSON are both
    reachable in the deployed data (`prompts/developmentdb_backup.sql`: 8 of the 14
    recipe rows), and both are what the new validators refuse. The migration repairs
    them; the repair is counted, idempotent, and never touches a good row."""
    from resources.integrity import (decode_double_encoded_custom_settings,
                                     normalise_recipe_batch_size)
    from resources.models import ProcessRecipe

    before = ProcessRecipe.objects.count()

    # No `full_clean()` call: no `save()` runs one either, which is exactly how the
    # deployed rows got these shapes and what the migration therefore has to survive.
    ProcessRecipe.objects.create(
        category_id=resource_rows["categories"]["Other"], name="rec-bad",
        batch_size=0, custom_settings=json.dumps([{"parameter": "x"}]))

    assert normalise_recipe_batch_size() == 1, "the C9 data half"
    assert ProcessRecipe.objects.filter(batch_size__lt=1).count() == 0
    assert decode_double_encoded_custom_settings() == 1, "the C21 shape"
    assert ProcessRecipe.objects.get(name="rec-bad").custom_settings == \
        [{"parameter": "x"}]

    assert (normalise_recipe_batch_size(),
            decode_double_encoded_custom_settings()) == (0, 0), "idempotent"
    assert ProcessRecipe.objects.count() == before + 1

# ------------------------------------------------------------------------------------
# §3 — previous_id as a maintained, contiguous column, and the self-FK cycle
# ------------------------------------------------------------------------------------


def sequence_rows(model, column="id", **filters):
    """One column of every row of `model`, in `previous_id` order."""
    rows = model.objects.filter(**filters) if filters else model.objects.all()
    return list(rows.order_by("previous_id").values_list(column, flat=True))


@pytest.mark.django_db
def test_write_routes_number_the_rows_the_response_lists(client_for, resource_users,
                                                        resource_rows, sample_types):
    """Prompt 10 §3: `previous_id` used to be `0` for every row the backend wrote
    (`docs/previous-id.md` §3, pinned by `tests/test_resources_contract.py`), while
    `docs/previous-id.md` §5 asks the sub-apps for a contiguous sequence. Two new
    rows and two new routes, checked against the sequence both the response body
    and the column now carry."""
    from resources.models import SampleType, Tool

    client = client_for(resource_users["controller"])

    created = client.post(API + "create-sampletype",
                          data=json.dumps({"name": "gamma"}),
                          content_type="application/json")
    assert created.status_code == 200, body_of(created)[:200]
    assert positions(SampleType) == [0, 1, 2], "two fixture rows and one new one"
    assert [row["previous_id"] for row in json.loads(body_of(created))] == [0, 1, 2], \
        "the refreshed list answers the numbering too"

    edited = client.put(API + "edit-sampletypes",
                        data=json.dumps([{"id": str(sample_types["beta"].id), "name": "zeta"}]),
                        content_type="application/json")
    assert edited.status_code == 200, body_of(edited)[:200]
    # The sequence follows `name`, so `beta` -> `zeta` moves the row to the end.
    assert positions(SampleType) == [0, 1, 2]
    assert sequence_rows(SampleType, "name") == ["alpha", "gamma", "zeta"]

    # `Tool` numbers inside its `object_type` group: `get-tools` and `get-operators`
    # list the two families apart, so the new tool closes the tool sequence at 2
    # (`tool-one` and `tool-two` were sitting at the column default together, and the
    # same call renumbered them to 0 and 1) while the new operator joins a sequence
    # of its own that has only just begun.
    client.post(API + "create-tool", data=json.dumps({"name": "tool-four"}),
                content_type="application/json")
    client.post(API + "create-operator", data=json.dumps({"name": "oper-two"}),
                content_type="application/json")
    assert positions(Tool, object_type=0) == [0, 1, 2]
    assert positions(Tool, object_type=1) == [0, 1]

@pytest.mark.django_db
def test_delete_renumbers_the_group_it_just_left_a_hole_in(client_for, resource_users,
                                                         sample_types):
    """§3's second bullet: the routes used to answer a table with a hole or a
    duplicated position, because nothing else in the app keeps `previous_id`
    contiguous. The renumbering runs inside the same `transaction.atomic()` as the
    delete (`resources/views.py::DeleteSampleTypeView`), so no intermediate state
    is visible to the client or to another session."""
    from resources.models import SampleType

    client = client_for(resource_users["controller"])

    response = client.put(API + "delete-sampletype",
                          data=json.dumps({"sampletype_id": str(sample_types["alpha"].id)}),
                          content_type="application/json")
    assert response.status_code == 200, body_of(response)[:200]
    assert positions(SampleType) == [0], "the survivor was pulled up to 0"

    # The body answers the numbering the column holds, not the one it had before.
    assert [row["previous_id"] for row in json.loads(body_of(response))] == [0]

    client.post(API + "create-sampletype", data=json.dumps({"name": "delta"}),
                content_type="application/json")
    assert positions(SampleType) == [0, 1]


@pytest.mark.django_db
def test_renumbering_is_per_ordering_group_and_writes_only_what_moved(resource_rows):
    """The two shapes of the helper the views call. `renumber_previous_ids` refuses
    to renumber a **grouped** model unless it is told which group, because a
    `Tool`/`ProcessRecipe` row has no position outside its `object_type`/`category_id`;
    `renumber_touched` derives the groups from the written rows, which is what
    `edit-tools` needs because it looks its ids up in `Tool` **unfiltered**
    (`resources/views.py:790`)."""
    from resources.integrity import renumber_previous_ids, renumber_touched
    from resources.models import ProcessRecipe, Tool

    # What the fixtures leave behind is exactly the state `docs/previous-id.md` §3
    # describes: every row the backend wrote sits at the column default, so both tools
    # of one group and the operator of the other all claim position 0.
    assert positions(Tool) == [0, 0, 0]
    assert positions(Tool, object_type=0) == [0, 0]
    assert positions(Tool, object_type=1) == [0]

    with transaction.atomic():
        # A group holding one row at 0 is already `0..0`: nothing is written.
        assert renumber_previous_ids(Tool, group={"object_type": 1}) == 0
        # Two rows at 0: exactly one of them has to move to position 1.
        assert renumber_previous_ids(Tool, group={"object_type": 0}) == 1
        # Both groups are contiguous now, so a body that touched rows of both
        # renumbers each group exactly once and writes nothing more.
        assert renumber_touched(Tool, list(Tool.objects.all())) == 0

    # The groups stayed apart: an operator's position is not a tool's position.
    # `positions()` orders by `name`, so the operator (`oper-one`) comes first here even
    # though its own group holds position 0 and `tool-two` the position 1 it moved to.
    assert positions(Tool) == [0, 0, 1]
    assert positions(Tool, object_type=0) == [0, 1]
    assert positions(Tool, object_type=1) == [0]

    # A grouped model and no group named: it says so rather than locking the whole
    # table, which is the difference between renumbering one category's recipes and
    # renumbering every recipe of every category the app has.
    with pytest.raises(ValueError, match="grouped by 'category_id'"):
        renumber_previous_ids(ProcessRecipe)

    # Rows whose position did not change are never written: `bulk_update` is only
    # reached when something moved, so renumbering a contiguous group is a read
    # (`select_for_update`) and nothing else. The fixture recipes are one per
    # category, i.e. every ordering group is already `0..0`.
    untouched = [(row.id, row.previous_id) for row in ProcessRecipe.objects.all()]
    for category_pk in ProcessRecipe.objects.values_list("category_id",
                                                        flat=True).distinct():
        with transaction.atomic():
            assert renumber_previous_ids(ProcessRecipe,
                                         group={"category_id": category_pk}) == 0
    assert [(row.id, row.previous_id)
            for row in ProcessRecipe.objects.all()] == untouched


@pytest.mark.django_db(transaction=True)
def test_concurrent_creates_cannot_both_take_one_position(resource_rows):
    """Prompt 10 §3's first bullet, measured against PostgreSQL: `previous_id` is not a
    sequence, so a position is something a request **reads, computes and writes**,
    and two sessions used to be able to answer the same number (the class of defect
    C3). Six sessions create a tool of one ordering group at the same moment, each
    renumbering itself inside its own `transaction.atomic()` under the group advisory
    lock and the `select_for_update()` row locks of `resources/integrity.py`. Whatever
    PostgreSQL decides about the interleaving, the invariant the sub-apps depend on has
    to hold afterwards: one position per row, neither a duplicate nor a gap. A session
    PostgreSQL breaks off instead (its own deadlock/lock-timeout detection is what
    protects the table) is reported here, and contributes **neither** a row nor a
    position - insert and numbering are one transaction.

    This test is what found the phantom: with row locks only, two of these six sessions
    both answered position `2`, because a row committed by another session *while* a
    locking `SELECT` waits is outside that statement's snapshot. `_group_lock` closes
    the window by serialising the numbering of one ordering group.
    """
    errors: list[BaseException] = []

    def create_a_tool(index):
        # `connections` is thread-local, so this is a real second session on a real
        # second connection, which is the only way the row locks are visible at all
        # (`transaction=True`: an ordinary `django_db` test would hide the rows of
        # another connection behind its own transaction).
        from django.db import connection as own
        from django.db import transaction as own_transaction

        try:
            with own_transaction.atomic(using="default"):
                saved = Tool.objects.create(name=f"race-{index:02d}", object_type=0)
                renumber_previous_ids(Tool, instance=saved)
        except Exception as error:  # noqa: BLE001 - the error *is* the result
            errors.append(error)
        finally:
            own.close()

    from resources.integrity import renumber_previous_ids
    from resources.models import Tool

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(create_a_tool, range(6)))

    for error in errors:
        assert isinstance(error, DatabaseError), errors
        assert "lock" in str(error).lower(), errors

    rows = list(Tool.objects.filter(object_type=0))
    # `resource_rows` makes two tools of this group, and every session that was not
    # broken off by the database added exactly one row.
    assert len(rows) == 2 + 6 - len(errors), (rows, errors)
    assert positions(Tool, object_type=0) == list(range(len(rows))), (
        "duplicate or lost position", positions(Tool, object_type=0), errors)


@pytest.mark.django_db(transaction=True)
def test_renumbering_locks_its_group_and_holds_a_row_lock_on_the_rows_it_numbers(resource_rows):
    """§3's mechanism, measured against PostgreSQL rather than read off the source. Two
    locks cooperate in `resources/integrity.py`, and this test tells them apart:

    * **the group advisory lock** (`_group_lock`) is what makes a second session that
      numbers the *same* ordering group wait until the first has committed. Row locks
      alone cannot do it: the second session's locking `SELECT` can only lock the rows
      its own snapshot sees, so a row the first session commits while it waits is
      invisible and both sessions answer the same position - exactly the duplicate
      `test_concurrent_creates_cannot_both_take_one_position` used to catch;
    * **`select_for_update()`** is what keeps a session that never calls the helper (a
      plain `UPDATE`, another app writing the table) out of the numbered rows. Probed
      here by a `SELECT ... FOR UPDATE` of the group, which must wait too;
    * and the advisory lock is scoped to **one group**, so numbering the operator group
      next to a locked tool group does not wait at all.

    The other sessions run on real second connections (`django_db(transaction=True)`:
    locks are only visible across connections) and are told not to spin, with
    `lock_timeout = 200`. Every wait is asserted as a `DatabaseError` mentioning a lock;
    a session that never returns is caught by `thread.join(timeout=10)`. Either way: no
    hang, and a removed lock fails an assertion instead of passing quietly.
    """
    from threading import Thread

    from resources.integrity import renumber_previous_ids
    from resources.models import Tool

    def run(name, statement):
        """One second session, `lock_timeout = 200`, one statement. Returns its outcome."""
        outcomes: dict[str, object] = {}

        def worker():
            # `django.db.connection` is a thread-local wrapper, so inside the thread
            # this is an independent session; `own.close()` keeps a later test from
            # inheriting a connection left in an aborted transaction.
            from django.db import connection as own

            try:
                with own.cursor() as cursor:
                    cursor.execute("set lock_timeout = '200'")
                    cursor.execute(statement)
                    outcomes["rows"] = cursor.fetchall()
            except Exception as error:  # noqa: BLE001 - the error *is* the result
                outcomes["error"] = error
            finally:
                own.close()

        thread = Thread(target=worker, name=name)
        thread.start()
        thread.join(timeout=10)
        assert not thread.is_alive(), f"{name} never returned"
        return outcomes

    def waited(outcomes, label):
        error = outcomes.get("error")
        assert isinstance(error, DatabaseError), (label, outcomes)
        assert "lock" in str(error).lower(), (label, outcomes)

    tools_locked = "select id from resources_tool where object_type = 0 for update"
    operators_locked = "select id from resources_tool where object_type = 1 for update"

    with transaction.atomic():
        saved = Tool.objects.create(name="tool-locked", object_type=0)
        renumber_previous_ids(Tool, instance=saved)

        # (1) the rows the helper numbered are still locked by this transaction.
        waited(run("rows", tools_locked), "the rows of the numbered group were not locked")

        # (2) numbering the same group from another session has to wait for this one.
        def number_the_same_group_again():
            from django.db import connection as own
            from django.db import transaction as own_transaction

            try:
                with own_transaction.atomic(using="default"):
                    with own.cursor() as cursor:
                        cursor.execute("set lock_timeout = '200'")
                    renumber_previous_ids(Tool, group={"object_type": 0})
            except Exception as error:  # noqa: BLE001 - the error *is* the result
                outcomes["error"] = error
            finally:
                own.close()

        outcomes: dict[str, object] = {}
        thread = Thread(target=number_the_same_group_again)
        thread.start()
        thread.join(timeout=10)
        assert not thread.is_alive(), "the second renumber never returned"
        waited(outcomes, "renumbering the same group did not have to wait")

        # (3) but the lock is per group: the operators of the other group are free, so
        # the guard does not serialise the whole table behind one category's list.
        operators = run("operators", operators_locked)
        assert "error" not in operators, operators

    # The committed result: the three tools of the group hold one position each,
    # in the order the `get-tools` response lists them.
    assert positions(Tool, object_type=0) == [0, 1, 2]


@pytest.mark.django_db
def test_an_ordering_group_cannot_walk_past_the_smallint_it_is_stored_in(sample_types,
                                                                        monkeypatch):
    """`previous_id` is a `PositiveSmallIntegerField`, so position 32768 would wrap
    into a negative value silently. The helper declares the boundary
    (`resources/integrity.py::PREVIOUS_ID_LIMIT`) and refuses the whole renumbering
    instead of writing half of a wrapped sequence."""
    from resources.integrity import PREVIOUS_ID_LIMIT, renumber_previous_ids
    from resources.models import SampleType

    assert PREVIOUS_ID_LIMIT == 32767, "the last value `previous_id` can name"

    SampleType.objects.create(name="gamma")

    # The guard reads the boundary, so the guard is exercised at the boundary rather
    # than by inserting 32768 rows into the test database.
    monkeypatch.setattr("resources.integrity.PREVIOUS_ID_LIMIT", 1)

    with pytest.raises(ValueError, match="past the 1 values `previous_id` can name"):
        renumber_previous_ids(SampleType)

    # Refused before a single row was written: the group is exactly as it was.
    assert positions(SampleType) == [0, 0, 0]


@pytest.mark.django_db
def test_a_cascade_category_delete_keeps_the_numbering_contiguous(client_for, resource_users,
                                                                 resource_rows):
    """§1 and §3 in one request: deleting `Root` with `cascade` removes three levels
    of the tree, and the categories that survive are renumbered in the same
    transaction instead of being left at the positions they happened to hold."""
    from resources.models import ProcessCategory

    client = client_for(resource_users["controller"])
    root = resource_rows["categories"]["Root"]

    response = client.put(API + "delete-processcategory",
                          data=json.dumps({"category_id": str(root.id), "cascade": True}),
                          content_type="application/json")
    assert response.status_code == 200, body_of(response)[:200]
    assert positions(ProcessCategory) == [0, 1, 2]

    body = json.loads(body_of(response))
    assert len(body) == 3
    assert sorted(row["previous_id"] for row in body) == [0, 1, 2], \
        "the list the frontend re-reads carries the new numbering too"


@pytest.mark.django_db
def test_a_category_cannot_be_made_its_own_ancestor(client_for, resource_users,
                                                     resource_rows):
    """§3's third bullet, at the routes that reach it: `parent_id` is a self-FK with
    no shape rule, so `edit-processcategories` could set `Root.parent_id = Child` -
    the `A -> B -> A` cycle prompt 09 §3 had to defend against at read time. The
    write is refused and the transaction rolled back, so the cycle never reaches
    the database (`resources/integrity.py::is_own_ancestor`)."""
    from resources.models import ProcessCategory

    client = client_for(resource_users["controller"])
    root = resource_rows["categories"]["Root"]
    child = resource_rows["categories"]["Child"]

    response = client.put(API + "edit-processcategories",
                          data=json.dumps([{"id": str(root.id), "parent_id": str(child.id)}]),
                          content_type="application/json")

    assert response.status_code == 500, body_of(response)[:200]
    assert detail_of(response) == "Category cannot be its own ancestor!", detail_of(response)

    root.refresh_from_db()
    assert root.parent_id is None, "the self-FK was not written"

    # A legal parent is still legal, and the same guard closes the cycle the other
    # way round: make `Cycle` a child of `Root`, then try to put `Root` under `Cycle`.
    made = client.post(API + "create-processcategory",
                       data=json.dumps({"name": "Cycle", "parent_id": str(root.id)}),
                       content_type="application/json")
    assert made.status_code == 200, body_of(made)[:200]
    assert ProcessCategory.objects.count() == 7

    closing = client.put(API + "edit-processcategories",
                         data=json.dumps([{"id": str(root.id),
                          "parent_id": str(ProcessCategory.objects.get(name="Cycle").id)}]),
                         content_type="application/json")
    assert closing.status_code == 500, body_of(closing)[:200]
    assert ProcessCategory.objects.count() == 7, "the refused edit wrote nothing"
    root.refresh_from_db()
    assert root.parent_id is None


@pytest.mark.django_db
def test_an_already_broken_cycle_is_reported_and_not_followed(resource_rows, caplog):
    """The walk in `is_own_ancestor` has to survive a cycle that does **not** contain
    the row being edited: it stops on a category it has already seen, logs
    `self_fk_cycle / pre_existing_cycle`, and answers "not my own ancestor" instead
    of spinning. Written through raw SQL because no route can create that shape
    any more - which is why prompt 09 §3's fail-closed read-time rule has to
    outlive prompt 10's write-time guard. A row that **is** inside the cycle still
    answers True: that is what the write guard refuses, and the two answers are
    deliberately different."""
    from resources.integrity import is_own_ancestor
    from resources.models import ProcessCategory

    categories = resource_rows["categories"]
    root, locked = categories["Root"], categories["Locked"]
    child, grandchild = categories["Child"], categories["Grandchild"]

    # `Root` and `Locked` are made each other's parent: a cycle that neither
    # `Child` nor `Grandchild` is part of, and `Grandchild` walks into it.
    with connection.cursor() as cursor:
        cursor.execute("update resources_processcategory set parent_id_id = %s where id = %s",
                       (locked.id, root.id))
        cursor.execute("update resources_processcategory set parent_id_id = %s where id = %s",
                       (root.id, locked.id))
    for row in (root, locked, child, grandchild):
        row.refresh_from_db()

    assert ProcessCategory.objects.get(id=root.id).parent_id == locked
    assert ProcessCategory.objects.get(id=locked.id).parent_id == root

    # A member of the cycle is its own ancestor, and the walk notices after two
    # steps rather than looping: this is the answer the §3 guard refuses a write on.
    assert is_own_ancestor(root) is True
    assert is_own_ancestor(locked) is True

    with caplog.at_level("WARNING", logger="azura.resources"):
        # Outside the cycle the guard must stay open: `Child` and `Grandchild` are
        # legal categories whose tree merely happens to be broken further up.
        assert is_own_ancestor(child) is False, "the walk stopped at the cycle"
        assert is_own_ancestor(grandchild) is False
        assert is_own_ancestor(categories["OtherChild"]) is False

    events = [record.message for record in caplog.records
              if "pre_existing_cycle" in record.message]
    assert len(events) == 2, events
    assert f"category={child.id}" in events[0], events
    assert f"category={grandchild.id}" in events[1], events

    # The rest of the tree keeps resolving: `Other` -> null, so no walk repeats an
    # id, and the broken pair cannot make an unrelated category look cyclic.
    assert is_own_ancestor(categories["Other"]) is False


# ----------------------------------------------------------------------------------
# §4 — the validators whose absence corrupted scheduling
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_week_days_zero_is_refused_and_null_means_every_day(client_for, resource_users,
                                                           resource_rows):
    """The semantics decision prompt 10 §4 had to make, pinned from both sides.

    `week_days` is a bit mask over the scheduler's 7-day grid (`bit 0 = Monday`,
    `scheduling/utils.py::convert_weekdays` reverses `bin()`), so `0` means "no day
    selected" and `NULL` means "no weekday restriction" - opposite things, and prompt
    10 chose to **refuse** the first and **keep** the second. That changes which
    equipment gets scheduled, so the scheduler's own reading is asserted here too:
    `bin(None)` used to raise `TypeError` and kill the whole scheduling run."""
    from scheduling.utils import WorkerProcess

    from resources.models import Tool

    client = client_for(resource_users["controller"])
    tools = resource_rows["tools"]

    # (1) `0` is refused where the frontend can only ask for it: on the way in.
    zeroed = client.post(API + "create-tool",
                         data=json.dumps({"name": "never-available", "week_days": 0}),
                         content_type="application/json")
    assert zeroed.status_code == 500, body_of(zeroed)[:200]
    assert "week_days = 0 selects no day at all" in detail_of(zeroed), detail_of(zeroed)
    assert not Tool.objects.filter(name="never-available").exists()

    # (2) out of the mask's domain: the model's own `MaxValueValidator(0b1111111)`,
    # which DRF carries over to the generated field, so no extra code is needed.
    over = client.put(API + "edit-tools",
                      data=json.dumps([{"id": str(tools["tool_two"].id), "week_days": 128}]),
                      content_type="application/json")
    assert over.status_code == 500, body_of(over)[:200]
    assert "'week_days'" in detail_of(over), detail_of(over)
    assert Tool.objects.get(name="tool-two").week_days == 0b101, "nothing was written"

    # (3) `null` is accepted and stored as null: "every weekday", not "no day".
    nulled = client.put(API + "edit-tools",
                        data=json.dumps([{"id": str(tools["tool_two"].id), "week_days": None}]),
                        content_type="application/json")
    assert nulled.status_code == 200, body_of(nulled)[:200]
    assert Tool.objects.get(name="tool-two").week_days is None

    # (4) the scheduler agrees: the missing mask becomes the every-day mask
    # (`0b1111111`) instead of raising, and so does the `NaN` a nullable integer
    # column reaches pandas as.
    assert WorkerProcess.convert_weekdays(None, None) == "1111111"
    assert WorkerProcess.convert_weekdays(None, float("nan")) == "1111111"
    assert WorkerProcess.convert_weekdays(None, 0b101) == "101"


@pytest.mark.django_db
def test_the_business_hours_pair_is_only_ever_written_whole(client_for, resource_users,
                                                           resource_rows):
    """`start_time == end_time` is the scheduler's "no restriction" reading
    (`scheduling/utils.py:239` disables the window when the pair is inverted), and
    both columns default to `'00:00'`. So a body that sets one side only -
    `09:00`/`00:00` - means **no restriction at all**, the opposite of what its
    caller asked for; prompt 10 §4 refuses that pair, and the inverted one with it.
    A `partial` edit reads the side it did not send from the row being edited, which
    is what makes case (4) a refusal instead of a reset to midnight."""
    from resources.models import Tool

    client = client_for(resource_users["controller"])
    tools = resource_rows["tools"]

    half = client.post(API + "create-tool",
                       data=json.dumps({"name": "half-window", "start_time": "09:00"}),
                       content_type="application/json")
    assert half.status_code == 500, body_of(half)[:200]
    assert "start_time and end_time are set together" in detail_of(half), detail_of(half)
    assert not Tool.objects.filter(name="half-window").exists()

    inverted = client.post(API + "create-tool",
                           data=json.dumps({"name": "overnight", "start_time": "17:00",
                                            "end_time": "08:00"}),
                           content_type="application/json")
    assert inverted.status_code == 500, body_of(inverted)[:200]
    assert "start_time must not be later than end_time!" in detail_of(inverted)
    assert not Tool.objects.filter(name="overnight").exists()

    legal = client.post(API + "create-tool",
                        data=json.dumps({"name": "banking-hours", "start_time": "09:00",
                                         "end_time": "17:00"}),
                        content_type="application/json")
    assert legal.status_code == 200, body_of(legal)[:200]
    window = [(row["start_time"], row["end_time"])
              for row in json.loads(body_of(legal)) if row["name"] == "banking-hours"]
    assert window == [("09:00", "17:00")], window

    set_pair = client.put(API + "edit-tools",
                          data=json.dumps([{"id": str(tools["tool_one"].id),
                                           "start_time": "09:00", "end_time": "17:00"}]),
                          content_type="application/json")
    assert set_pair.status_code == 200, body_of(set_pair)[:200]

    one_side = client.put(API + "edit-tools",
                          data=json.dumps([{"id": str(tools["tool_one"].id),
                                           "end_time": "00:00"}]),
                          content_type="application/json")
    assert one_side.status_code == 500, body_of(one_side)[:200]
    assert "set together" in detail_of(one_side), detail_of(one_side)
    stored = Tool.objects.get(name="tool-one")
    assert (stored.start_time.strftime("%H:%M"), stored.end_time.strftime("%H:%M")) == \
        ("09:00", "17:00")


@pytest.mark.django_db
def test_the_recipe_fields_the_scheduler_reads_are_validated_on_write(client_for,
                                                                   resource_users,
                                                                   resource_rows):
    """Four shapes reach `scheduling/utils.py` as nonsense and none of them used to be
    refused: `batch_size = 0` (`amount / batch_size` is `inf`, not `NaN`, so the
    scheduler's `fillna(0)` guard never fires - defect C9), a negative duration, a
    `custom_settings` **dict**, and a `protocol` longer than its column. Each answer
    goes through the `APIException(str(serializer.errors))` envelope the contract pins,
    and a refused body writes no row."""
    from datetime import timedelta

    from rest_framework.exceptions import ValidationError

    from resources.models import ProcessRecipe
    from resources.serializers import ProcessRecipeSerializer

    client = client_for(resource_users["controller"])
    category = resource_rows["categories"]["Other"]
    before = ProcessRecipe.objects.count()

    def body(name, **extra):
        payload = {"selected_category": str(category.id), "name": name}
        payload.update(extra)
        return payload

    # (1) `batch_size = 0`: the model's `MinValueValidator(1)`, which DRF turns into
    # the field's own `min_value`, so the guard is in the schema as well as here.
    zero = client.post(API + "create-processrecipe",
                       data=json.dumps(body("rec-batch-zero", batch_size=0)),
                       content_type="application/json")
    assert zero.status_code == 500, body_of(zero)[:200]
    assert "'batch_size'" in detail_of(zero), detail_of(zero)

    # (2) a negative duration: unlike a plain `IntegerField`, DRF *does* carry
    # `MinValueValidator(timedelta(0))` (`resources/models.py:62`) over to the generated
    # `DurationField`, so that is what the endpoint answers with. `validate_time_fixed`
    # and `validate_time_per_batch` are the second line, for a value that reaches the
    # serializer without going through the field's own check - and the only one that
    # speaks the app's wording, so it is pinned directly here.
    negative = client.post(API + "create-processrecipe",
                           data=json.dumps(body("rec-negative", time_per_batch="-1:00:00")),
                           content_type="application/json")
    assert negative.status_code == 500, body_of(negative)[:200]
    assert "'time_per_batch'" in detail_of(negative), detail_of(negative)
    assert "greater than or equal to 0:00:00" in detail_of(negative), detail_of(negative)

    serializer = ProcessRecipeSerializer()
    guards = (("time_fixed", serializer.validate_time_fixed),
              ("time_per_batch", serializer.validate_time_per_batch))
    for message, guard in guards:
        try:
            guard(timedelta(seconds=-1))
        except ValidationError as error:
            assert f"{message} cannot be negative!" in [str(item) for item in error.detail], \
                error.detail
        else:
            pytest.fail(f"{message} accepted a negative duration")

    # (3) `custom_settings`: exactly one shape, null or a JSON array. A dict is the
    # shape nothing in this backend or the frontend reads.
    dict_settings = client.post(API + "create-processrecipe",
                                data=json.dumps(body("rec-dict", custom_settings={"a": 1})),
                                content_type="application/json")
    assert dict_settings.status_code == 500, body_of(dict_settings)[:200]
    assert "custom_settings must be a JSON array or null!" in detail_of(dict_settings)

    unparsable = client.post(API + "create-processrecipe",
                             data=json.dumps(body("rec-text", custom_settings="[{")),
                             content_type="application/json")
    assert unparsable.status_code == 500, body_of(unparsable)[:200]
    assert "custom_settings must be a JSON array or null!" in detail_of(unparsable)

    # (4) the double-encoded shape of the deployed rows
    # (`prompts/developmentdb_backup.sql`, 8 of 14) is accepted and **decoded**, so
    # those rows stay editable before the `0002_...` repair has run.
    decoded = client.post(API + "create-processrecipe",
                          data=json.dumps(body("rec-decoded",
                                               custom_settings=json.dumps([{"parameter": "x"}]))),
                          content_type="application/json")
    assert decoded.status_code == 200, body_of(decoded)[:200]
    assert ProcessRecipe.objects.get(name="rec-decoded").custom_settings == \
        [{"parameter": "x"}]

    # (5) the 8192 characters of `protocol` are enforced on write, and the boundary
    # itself still fits.
    too_long = client.post(API + "create-processrecipe",
                           data=json.dumps(body("rec-protocol", protocol="p" * 8193)),
                           content_type="application/json")
    assert too_long.status_code == 500, body_of(too_long)[:200]
    assert "'protocol'" in detail_of(too_long), detail_of(too_long)

    fitting = client.post(API + "create-processrecipe",
                          data=json.dumps(body("rec-protocol", protocol="p" * 8192)),
                          content_type="application/json")
    assert fitting.status_code == 200, body_of(fitting)[:200]
    assert len(ProcessRecipe.objects.get(name="rec-protocol").protocol) == 8192

    # Only the two legal bodies of this test wrote rows.
    assert ProcessRecipe.objects.count() == before + 2


@pytest.mark.django_db
def test_a_dead_tool_is_reported_and_left_alone(resource_rows, caplog):
    """Prompt 10 §4 chose **not** to rewrite the bad rows the validators now refuse.

    `week_days = 0` (never available), a mask outside the 7-day domain and a half-set
    time pair are all reachable in already-deployed rows, and turning a
    permanently-unavailable tool into an every-day one - or the other way round -
    starts or stops scheduling real equipment in production. That is an operator
    decision per row, so `report_tool_availability_values` counts the shapes, logs them
    and touches nothing."""
    from resources.integrity import WEEKDAY_ALL, report_tool_availability_values
    from resources.models import Tool

    dead = Tool.objects.create(name="dead-tool", object_type=0, week_days=0,
                               start_time="09:00")
    assert dead.week_days == 0, ("no `save()` runs `full_clean()`, which is how the "
                                 "deployed rows got these shapes in the first place")

    with caplog.at_level("INFO", logger="azura.resources"):
        report = report_tool_availability_values()

    # `tool-one` and the operator carry a null mask ("every day"), `tool-two` a legal
    # mask, `dead-tool` one day-less row and a half-set window.
    assert report == {"null_week_days": 2, "week_days_zero": 1,
                      "week_days_out_of_domain": 0, "partial_time_pair": 1}, report

    events = [record.message for record in caplog.records
              if "tool_availability_out_of_domain" in record.message]
    assert len(events) == 1, events
    assert "week_days_zero=1" in events[0] and "partial_time_pair=1" in events[0], events
    assert WEEKDAY_ALL == 0b1111111

    dead.refresh_from_db()
    assert dead.week_days == 0, "reported, not repaired"
    assert dead.start_time.strftime("%H:%M") == "09:00"


# ----------------------------------------------------------------------------------
# §5 — one transaction per write request
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_failed_item_of_a_multi_write_body_rolls_the_earlier_items_back(client_for,
                                                                        resource_users,
                                                                        resource_rows):
    """§3 and §5 together: `previous_id` is not a database sequence, so a request
    that fails halfway must leave behind neither the rows it wrote **nor** the
    positions they took. The second item of one `edit-tools` body collides with an
    existing operator's name, so the first item's rename is rolled back with it."""
    from resources.models import Tool

    client = client_for(resource_users["controller"])

    response = client.put(API + "edit-tools",
                          data=json.dumps([
                              {"id": str(resource_rows["tools"]["tool_one"].id),
                               "name": "tool-renamed"},
                              {"id": str(resource_rows["tools"]["tool_two"].id),
                               "name": "OPER-ONE"},
                          ]),
                          content_type="application/json")

    assert response.status_code == 500, body_of(response)[:200]
    assert "ignoring case" in detail_of(response), detail_of(response)
    assert not Tool.objects.filter(name="tool-renamed").exists(), "item 1 rolled back too"
    assert Tool.objects.filter(name="tool-one").exists()
    # The fixture rows are all at `previous_id = 0` (the pre-fix state, and the reason
    # the first write of a group renumbers): nothing was written, so nothing moved.
    assert positions(Tool) == [0, 0, 0], "the numbering is exactly as it was"


@pytest.mark.django_db
def test_a_404_in_the_middle_of_a_multi_write_body_rolls_the_body_back(client_for,
                                                                      resource_users,
                                                                      resource_rows):
    """`edit-tools` reaches for `get_object_or_404()` per item, so a body can also fail
    halfway without a serializer error at all. That path has to be inside the same
    `transaction.atomic()` as the writes: otherwise a stale frontend - the one that
    still holds an id it deleted in another tab - renames half of the equipment it did
    not manage to change and gets a 404 as a receipt."""
    from resources.models import Tool

    client = client_for(resource_users["controller"])
    tools = resource_rows["tools"]

    response = client.put(API + "edit-tools",
                          data=json.dumps([
                              {"id": str(tools["tool_one"].id), "name": "tool-renamed"},
                              {"id": str(uuid.uuid4()), "name": "tool-phantom"},
                          ]),
                          content_type="application/json")

    assert response.status_code == 404, body_of(response)[:200]
    assert not Tool.objects.filter(name="tool-renamed").exists(), "item 1 rolled back"
    assert Tool.objects.filter(name="tool-one").exists()
    assert Tool.objects.count() == 3, "and no `tool-phantom` either"

