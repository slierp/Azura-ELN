"""Referential integrity and ordering for the `resources` app (prompt 10 §1-§3).

One module owns three things the CRUD views previously had none of:

* **ordering** - `previous_id` becomes a maintained column: contiguous `0..n-1` inside
  each model's own ordering group, written under row locks (`select_for_update()`)
  inside the caller's `transaction.atomic()` block;
* **guards** - the destructive `on_delete=CASCADE` edges, and the self-FK cycle
  prompt 09 had to defend against at read time;
* **repairs** - the data migration in `resources/migrations/0002_integrity_repairs.py`
  calls the functions at the bottom. They are written as plain SQL against the *column* names
  (`category_id_id`, `object_id_id`, `parent_id_id`), so they do not depend on the
  Python model definitions - which is what a migration needs, and what makes them
  directly testable (`tests/test_resources_crud.py`).

Every count and report goes through the `azura.resources` logger configured in
`backend/settings/base.py`; nothing here prints (defect C20).
"""

import json
import logging

from django.db import connection

from .models import ProcessCategory, ProcessRecipe, SampleType, Tool, ToolQualification

logger = logging.getLogger("azura.resources")

# `previous_id` is a `PositiveSmallIntegerField`: 32767 is the last value it can
# hold, so an ordering group one row larger would silently wrap. Nothing in this app
# comes near that (the write routes cap tools and operators at 53), but the boundary
# is declared rather than assumed.
PREVIOUS_ID_LIMIT = 32767

# `Tool.week_days` is a bit mask over the scheduler's 7-day grid: bit 0 is Monday
# (`scheduling/utils.py`: `isoweekday() - 1`, and `convert_weekdays` reverses `bin()`).
WEEKDAY_ALL = 0b1111111

# The ordering group of each model - the rows whose `previous_id` must form a
# contiguous sequence - and the order that sequence follows. These mirror the order
# the endpoints return rows in (`resources/views.py` reads `order_by('name')`
# everywhere). `ProcessRecipe.name` is not unique, so its group is a category and
# the order adds `id` to stay deterministic.
ORDERING_GROUPS = {
    SampleType: (),                       # the whole table
    ProcessCategory: (),                  # the whole table
    Tool: ("object_type",),               # tools and operators are listed apart
    ProcessRecipe: ("category_id",),      # one list per category
}
ORDERING_TIES = {
    SampleType: ("name",),
    ProcessCategory: ("name",),
    Tool: ("name",),
    ProcessRecipe: ("name", "id"),
}


def _group_filter(model, instance, field_name):
    """The `filter()` kwarg that pins `instance` to its ordering group."""
    field = model._meta.get_field(field_name)
    # An FK's group value is its raw pk (`category_id_id`), never the related object.
    return {field_name: getattr(instance, field.attname if field.is_relation else field_name)}


def _group_lock(model, group):
    """Serialize the renumbering of **one ordering group** for the rest of the
    transaction (PostgreSQL advisory lock).

    `select_for_update()` alone is not enough, and the reason is a phantom: the
    statement can only lock the rows its own snapshot sees. Two sessions that each
    insert a row and then renumber therefore run into each other like this -

        A: insert race-00        B: insert race-01
        A: lock+read -> 3 rows   B: lock+read -> 3 rows   (blocks, does not see race-00)
        A: race-00 -> 2          B: race-01 -> 2          duplicate position

    because a row another session commits **while** this statement waits on a lock is
    not part of this statement's snapshot. The advisory lock is taken over the group
    rather than over rows, so the second session waits until the first one has
    committed and then reads a snapshot that already holds its row.

    Row locks are kept on top of it (`select_for_update()` below): they still guard
    the rows against an update that does not go through this helper.
    """
    if connection.vendor != "postgresql":
        return  # `select_for_update()` is the only primitive the backend offers.

    key = f"{model._meta.db_table}:" + ",".join(f"{name}={group[name]}"
                                                for name in sorted(group))
    with connection.cursor() as cursor:
        # Transaction-scoped: released at commit/rollback, so it cannot outlive the
        # request that took it, and it never blocks a read.
        cursor.execute("select pg_advisory_xact_lock(hashtextextended(%s, 0))", (key,))


def renumber_previous_ids(model, *, instance=None, group=None):
    """Rewrite `previous_id` to `0..n-1` over one ordering group of `model`.

    Must run inside `transaction.atomic()`: it takes the group's advisory lock
    (`_group_lock`) and `select_for_update()` row locks, which together make two
    concurrent writes serialise instead of interleaving - that is what keeps the
    sequence free of duplicates and gaps (prompt 10 §3, defect class of C3). Returns
    the number of rows whose position actually changed.
    """
    group = dict(group) if group else {}

    for field_name in ORDERING_GROUPS[model]:
        if field_name in group:
            continue
        if instance is None:
            raise ValueError(
                f"{model.__name__} is grouped by {field_name!r}: pass instance= "
                f"or an explicit group= so that only that group is locked and renumbered")
        group.update(_group_filter(model, instance, field_name))

    _group_lock(model, group)

    queryset = model.objects.filter(**group) if group else model.objects.all()
    rows = list(queryset.select_for_update().order_by(*ORDERING_TIES[model]))

    if len(rows) > PREVIOUS_ID_LIMIT + 1:
        # Refuse rather than write a wrapped sequence into a small int column.
        raise ValueError(
            f"{model.__name__} ordering group holds {len(rows)} rows, past the "
            f"{PREVIOUS_ID_LIMIT} values `previous_id` can name")

    changed = []
    for position, row in enumerate(rows):
        if row.previous_id != position:
            row.previous_id = position
            changed.append(row)

    if changed:
        model.objects.bulk_update(changed, ["previous_id"])
        logger.debug("ordering model=%s group=%s renumbered=%d rows=%d",
                     model.__name__, group or "all", len(changed), len(rows))

    return len(changed)


def renumber_touched(model, instances):
    """Renumber every ordering group the written rows belong to, once per group.

    A bulk `edit-*` body may touch rows of several groups (`edit-tools` looks its id
    up in `Tool` without filtering `object_type`, so an operator row is editable
    through it - pinned by `tests/test_resources_contract.py`), so the groups are
    derived from the rows rather than assumed from the route.

    The groups are renumbered in a **sorted** order, not in body order: the advisory
    lock of `_group_lock` is held until the request's transaction ends, so two bodies
    that touch the same two groups in opposite order would otherwise deadlock.
    """
    by_group = {}
    for instance in instances:
        key = tuple(_group_filter(model, instance, name)[name]
                    for name in ORDERING_GROUPS[model])
        by_group.setdefault(key, instance)

    count = 0
    for instance in (by_group[key] for key in sorted(by_group, key=repr)):
        count += renumber_previous_ids(model, instance=instance)

    return count


def is_own_ancestor(instance):
    """True when a `ProcessCategory` is its own ancestor - the self-FK cycle (A -> B -> A).

    `parent_id` has no constraint preventing it, and prompt 09 §3 made the read-time
    walk fail closed because the old one spun forever. This is the write-time half:
    it refuses the request that creates the cycle. A cycle that does not contain
    `instance` can exist in already-broken data and is reported, not followed.
    """
    seen = {instance.id}
    node = instance.parent_id

    while node is not None:
        if node.id == instance.id:
            return True
        if node.id in seen:
            logger.warning("category event=self_fk_cycle detail=pre_existing_cycle "
                           "category=%s", instance.id)
            return False
        seen.add(node.id)
        node = node.parent_id

    return False


def category_dependencies(category):
    """What one `delete-processcategory` of `category` would take with it.

    Every edge below is `on_delete=CASCADE` (`resources/models.py:16, 30, 56`): a
    row is a leaf only because nothing hangs off it *right now*.
    """
    return {
        "children": ProcessCategory.objects.filter(parent_id=category).count(),
        "recipes": ProcessRecipe.objects.filter(category_id=category).count(),
        "qualifications": ToolQualification.objects.filter(category_id=category).count(),
    }


def qualification_loss(tool):
    """The `ToolQualification` rows a `delete-tool`/`delete-operator` cascades away."""
    return ToolQualification.objects.filter(object_id=tool).count()


# --------------------------------------------------------------------------------------
# Data repairs: called by `resources/migrations/0002..0004` and by the tests
# --------------------------------------------------------------------------------------


def dedupe_qualification_pairs():
    """Delete the redundant rows of a duplicated `(category_id, object_id)` pair (C31).

    `ToolQualification` had no uniqueness constraint at all, so the same tool could be
    qualified for the same category twice, and
    `scheduling/utils.py::get_qualified_resources` would return that resource once per
    duplicate row and skew resource selection. The lowest `id` of a pair is kept: the
    duplicates are interchangeable by definition. Returns `(pairs, rows_deleted)`.
    """
    with connection.cursor() as cursor:
        cursor.execute("""
            select count(*) from (
                select category_id_id, object_id_id
                from resources_toolqualification
                group by 1, 2 having count(*) > 1
            ) duplicated
        """)
        pairs = cursor.fetchone()[0]

        cursor.execute("""
            delete from resources_toolqualification target
            using (
                select category_id_id, object_id_id, min(id) as keep_id
                from resources_toolqualification
                group by 1, 2 having count(*) > 1
            ) redundant
            where target.category_id_id = redundant.category_id_id
              and target.object_id_id = redundant.object_id_id
              and target.id <> redundant.keep_id
        """)
        deleted = cursor.rowcount

    if pairs:
        logger.warning("integrity event=qualification_duplicates_removed pairs=%s rows=%s",
                       pairs, deleted)
    return pairs, deleted


def case_colliding_names():
    """Report names in the three `unique=True` columns that differ only by case.

    PostgreSQL compares `CharField` values case-sensitively, so `Tool` and `tool` both
    insert into the same table, and the frontend then shows two rows a user cannot tell
    apart. `shared.User` already prevents exactly this with
    `UniqueConstraint(Lower(...))`; the constraints added in prompt 10 are the same
    decision. A collision has to be resolved by hand before the index can be built, so
    this function **reports** it and never renames a row - a name is what every other
    row and the frontend point at. One row per collision:
    `(table, lowered, occurrences, names)`.
    """
    with connection.cursor() as cursor:
        cursor.execute("""
            select source.table_name, lower(source.name) as lowered,
                   count(*) as occurrences,
                   string_agg(source.name, ', ' order by source.name) as names
            from (
                select 'resources_sampletype' as table_name, name from resources_sampletype
                union all
                select 'resources_processcategory' as table_name, name from resources_processcategory
                union all
                select 'resources_tool' as table_name, name from resources_tool
            ) source
            group by source.table_name, lower(source.name)
            having count(*) > 1
            order by 1, 2
        """)
        return cursor.fetchall()


def normalise_recipe_batch_size():
    """`batch_size < 1` -> 1 (defect C9's data half).

    The scheduler computes `amount / batch_size`, and a 0 yields `inf`, not `NaN`, so
    the existing `fillna(0)` guard never fires and the step duration becomes nonsense.
    `MinValueValidator(1)` stops new rows; this repairs the old ones and reports how
    many it had to.
    """
    with connection.cursor() as cursor:
        cursor.execute("select count(*) from resources_processrecipe where batch_size < 1")
        found = cursor.fetchone()[0]
        if found:
            cursor.execute("update resources_processrecipe set batch_size = 1 "
                           "where batch_size < 1")

    if found:
        logger.warning("integrity event=batch_size_normalised rows=%s detail=zero_set_to_one",
                       found)
    return found


def decode_double_encoded_custom_settings():
    """Turn a JSON *string* holding serialised JSON back into a real JSON array.

    `custom_settings` is a `JSONField`, and the deployed data - measured in
    `prompts/developmentdb_backup.sql`, 8 of the 14 `resources_processrecipe` rows -
    stores `"[{\"parameter\": …}]"`, a string, instead of `[{…}]`. That is the same
    double encoding as defect C21 in `runsheets`; the writer is not in this app, so the
    repair is made here and the writer is reported for prompt 13. A value that does not
    parse into a list is left alone and reported: prompt 10's validator must not reject
    a row the frontend can still read.
    """
    with connection.cursor() as cursor:
        cursor.execute("""
            select id, custom_settings::jsonb #>> '{}'
            from resources_processrecipe
            where jsonb_typeof(custom_settings::jsonb) = 'string'
        """)
        candidates = cursor.fetchall()

    decoded = []
    for pk, text in candidates:
        try:
            value = json.loads(text)
        except ValueError:
            logger.warning("integrity event=custom_settings_unparsable id=%s", pk)
            continue
        if not isinstance(value, list):
            logger.warning("integrity event=custom_settings_wrong_shape id=%s detail=%s",
                           pk, type(value).__name__)
            continue
        decoded.append((pk, json.dumps(value)))

    for pk, payload in decoded:
        with connection.cursor() as cursor:
            cursor.execute("update resources_processrecipe set custom_settings = %s::json "
                           "where id = %s", (payload, pk))

    if decoded:
        logger.warning("integrity event=custom_settings_decoded rows=%s "
                       "detail=json_string_replaced_by_array", len(decoded))
    return len(decoded)


def report_tool_availability_values():
    """Report - without rewriting - the `Tool` rows outside the domain the new validators
    declare.

    Deliberately not repaired: `week_days = 0` means "no day selected" and a
    `week_days IS NULL` row means "every day" after prompt 10. Silently flipping one
    into the other would start or stop scheduling real equipment in production, so the
    counts and the choice are reported and the operator decides per row.
    """
    with connection.cursor() as cursor:
        cursor.execute("""
            select count(*) filter (where week_days is null)         as null_week_days,
                   count(*) filter (where week_days = 0)             as no_day_selected,
                   count(*) filter (where week_days > %s)            as out_of_domain,
                   count(*) filter (where (start_time = '00:00:00')
                                        <> (end_time = '00:00:00'))  as partial_time_pair
            from resources_tool
        """, (WEEKDAY_ALL,))
        null_week_days, no_day, out_of_domain, partial_pair = cursor.fetchone()

    if no_day or out_of_domain or partial_pair:
        logger.warning("integrity event=tool_availability_out_of_domain week_days_zero=%s "
                       "week_days_over_%s=%s partial_time_pair=%s",
                       no_day, WEEKDAY_ALL, out_of_domain, partial_pair)
    if null_week_days:
        logger.info("integrity event=week_days_null_is_unrestricted rows=%s "
                    "detail=scheduler_treats_them_as_every_day", null_week_days)

    return {"null_week_days": null_week_days, "week_days_zero": no_day,
            "week_days_out_of_domain": out_of_domain, "partial_time_pair": partial_pair}

