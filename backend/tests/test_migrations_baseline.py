"""Phase 2 migration-baseline integration test (prompts/03 §8).

Creates one row of every model in `shared`, `resources`, `runsheets` and
`scheduling`, reads every one of them back, and checks the things a reconstructed
migration baseline is most likely to get wrong:

* that every application table actually exists (the failure mode prompt 02 recorded:
  `migrate` exited 0 while silently skipping apps without a `migrations/` package);
* that every primary key really is the type the models ask for — `bigint` for the
  auto pks, which is what `DEFAULT_AUTO_FIELD = BigAutoField` promises, and `uuid`
  for the six models that declare their own (`00-CONTEXT.md` §6.1 B9, §6.4 Q7);
* that every foreign key resolves and round-trips across app boundaries
  (`scheduling` -> `runsheets` -> `resources` / `shared`);
* that `Step` has `process_category` and **no** `name` column, which closes the
  unverified C22 claim in `00-CONTEXT.md` §6.3 / §8.

It needs a real database: `pytest -q` runs it against the scratch test database named
by `tests/conftest.py`.
"""

# `import uuid` was dropped in the Phase 7 lint sweep: this file's only references to
# the name were then string literals - "uuid" as the expected db_type() for a declared
# UUIDField (§6, measured below), never the module itself. prompts/23 §3 needs the
# real module (the migration test mints duplicate openids with `uuid.uuid4`), so it
# is back.

import uuid

import pytest
from django.apps import apps
from django.conf import settings
from django.db import connection
from django.db.models import AutoField
from django.utils import timezone

APPS = ("shared", "resources", "runsheets", "scheduling")

# Models registered per app, measured 2026-12-08 (26 application models in total).
# The count is asserted so that adding a model without extending this baseline fails.
EXPECTED_MODEL_COUNTS = {
    "shared": 6,
    "resources": 8,
    "runsheets": 6,
    "scheduling": 6,
}

pytestmark = pytest.mark.django_db


def _app_models():
    """(app_label, model) for every concrete model of the four project apps."""
    pairs = []
    for label in APPS:
        for model in apps.get_app_config(label).get_models():
            pairs.append((label, model))
    return pairs


def _column_types(table: str) -> dict[str, str]:
    with connection.cursor() as cursor:
        cursor.execute(
            "select column_name, data_type from information_schema.columns "
            "where table_schema = 'public' and table_name = %s",
            [table],
        )
        return dict(cursor.fetchall())


def _required_without_default(model):
    """Fields that must be supplied explicitly on `Model.objects.create(...)`.

    `blank=True` only relaxes form validation, it does not make the column nullable
    and does not give it a database default — which is exactly the trap C30 describes
    for the `runsheets` date columns.
    """
    names = []
    for field in model._meta.fields:
        if field.primary_key or isinstance(field, AutoField) or field.null:
            continue
        if getattr(field, "auto_now", False) or getattr(field, "auto_now_add", False):
            continue  # pre_save() fills these in on every save
        if field.get_default() is not None:
            continue  # CharField/TextField default to '' even with no explicit default
        names.append(field.name)
    return tuple(sorted(names))


@pytest.fixture()
def baseline():
    """Create exactly one row of every model of the four apps, in dependency order."""
    from resources.models import BackupEventLog as ResourceEventLog
    from resources.models import BackupExternal as ResourceExternal
    from resources.models import BackupInternal as ResourceInternal
    from resources.models import ProcessCategory, ProcessRecipe, SampleType, Tool
    from resources.models import ToolQualification
    from runsheets.models import BackupEventLog as RunsheetEventLog
    from runsheets.models import BackupExternal as RunsheetExternal
    from runsheets.models import BackupInternal as RunsheetInternal
    from runsheets.models import Group, Header, Step
    from scheduling.models import (
        RecurringAutomaticUpdate,
        ScheduleCreationSettings,
        SchedulingEventLog,
        SchedulingPriorityItem,
        ToolItem,
        WaitItem,
    )
    from shared.models import BackupEventLog as SharedEventLog
    from shared.models import BackupExternal as SharedExternal
    from shared.models import BackupInternal as SharedInternal
    from shared.models import Globals, Message, User

    now = timezone.now()
    created = []

    def add(obj):
        created.append(obj)
        return obj

    # --- shared -------------------------------------------------------------------
    user = add(User.objects.create_user(email="baseline@example.com", name="base", username="baseline", password="x"))
    # Phase 3d (prompt 07 §4) seeds this singleton at pk=1 inside
    # `shared/migrations/0002_globals_singleton.py`, so in every migrated database
    # (this fixture runs after `migrate`) the row already exists and a second
    # `create()` collides with it: measured `UniqueViolation … shared_globals_pkey
    # Key (id)=(1) already exists`. The baseline therefore claims the row the
    # migration created — which also proves the seeding really is applied at
    # `migrate` time, and the app's own idiom is `pk=1`, so that is the row the
    # application code reads (`Globals.objects.get(pk=1)`).
    add(Globals.objects.get(pk=1))
    add(Message.objects.create(from_user="base", to_user_id=user, message="baseline row"))
    add(SharedInternal.objects.create())
    add(SharedExternal.objects.create())
    add(SharedEventLog.objects.create(message="baseline row"))

    # --- resources ----------------------------------------------------------------
    sample_type = add(SampleType.objects.create(name="buffer"))
    category = add(ProcessCategory.objects.create(name="prep"))
    add(ProcessCategory.objects.create(name="prep.sub", parent_id=category))
    add(ProcessRecipe.objects.create(category_id=category, name="standard"))
    tool = add(Tool.objects.create(name="shaker"))
    operator = add(Tool.objects.create(name="technician", object_type=1))
    add(ToolQualification.objects.create(category_id=category, object_id=tool))
    add(ResourceInternal.objects.create())
    add(ResourceExternal.objects.create())
    add(ResourceEventLog.objects.create(message="baseline row"))

    # --- runsheets ----------------------------------------------------------------
    header = add(
        Header.objects.create(
            code=900001,
            title="baseline runsheet",
            created=now,
            last_update=now,
            earliest_date=now,
            completion_date=now,
            activation_date=now,
        )
    )
    group = add(Group.objects.create(header_id=header, label="A1"))
    step = add(Step.objects.create(header_id=header, start=now, stop=now))
    add(RunsheetInternal.objects.create())
    add(RunsheetExternal.objects.create())
    add(RunsheetEventLog.objects.create(message="baseline row"))

    # --- scheduling ---------------------------------------------------------------
    add(ScheduleCreationSettings.objects.create())
    add(RecurringAutomaticUpdate.objects.create())
    # `schedule_start` is NOT NULL with neither null=True nor a default - see C30 and
    # test_fields_that_need_explicit_values_are_recorded() below.
    add(SchedulingEventLog.objects.create(schedule_start=now))
    add(SchedulingPriorityItem.objects.create(header_id=header))
    tool_item = add(ToolItem.objects.create(step_id=step, object_id=tool))
    wait_item = add(WaitItem.objects.create(step_id=step))

    # Keep the objects the FK assertions need reachable by name.
    context = {
        "user": user,
        "category": category,
        "tool": tool,
        "operator": operator,
        "sample_type": sample_type,
        "header": header,
        "group": group,
        "step": step,
        "tool_item": tool_item,
        "wait_item": wait_item,
    }
    return created, context


def test_the_test_settings_flavour_is_in_effect():
    """§8: the DB-backed tests must run on `backend.settings.test`, not on dev."""
    assert getattr(settings, "FLAVOUR", None) == "test", (
        "the loaded settings report flavour "
        f"'{getattr(settings, 'FLAVOUR', 'unset')}'; pyproject.toml pins "
        "DJANGO_SETTINGS_MODULE to the test settings module for pytest"
    )
    # Behaviour, not only the label: the test flavour swaps in the MD5 password hasher
    # and the locmem mail backend, so a run is fast and cannot reach the network.
    assert settings.PASSWORD_HASHERS == ["django.contrib.auth.hashers.MD5PasswordHasher"]
    assert settings.EMAIL_BACKEND.endswith("locmem.EmailBackend")


@pytest.mark.django_db
def test_db_tests_run_on_the_pinned_scratch_database():
    """The database the tests actually reached must be the scratch one (§8).

    Django rewrites DATABASES['default']['NAME'] to the test database for the duration
    of a test run, so the assertion is made against `current_database()` - the value the
    session is really connected to.
    """
    from django.db import connection

    configured = settings.DATABASES["default"]["TEST"]["NAME"]
    assert configured, "DATABASES['default']['TEST']['NAME'] is empty"
    assert configured != "localhostdb", "the pytest database would be the real one"
    assert connection.settings_dict["NAME"] == configured
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database()")
        current = cursor.fetchone()[0]
    assert current == configured, f"tests ran against '{current}', expected '{configured}'"


def test_every_app_declares_an_applied_initial_migration():
    """`migrate` must really have recorded something for all four apps (§1 guard)."""
    with connection.cursor() as cursor:
        cursor.execute("select app, name from django_migrations order by app, name")
        rows = cursor.fetchall()
    by_app: dict[str, list[str]] = {}
    for app, name in rows:
        by_app.setdefault(app, []).append(name)
    assert set(APPS) <= set(by_app), f"apps with no recorded migration: {sorted(set(APPS) - set(by_app))}"
    for app in APPS:
        assert "0001_initial" in by_app[app], f"{app}: no 0001_initial applied"


# Tables the migration creates but `AppConfig.get_models()` does not report: the implicit
# many-to-many through tables inherited from `AbstractUser`. Measured 2026-12-08 — 26
# registered models + these 2 = the 28 application-prefixed tables of the deployed schema.
AUTO_CREATED_THROUGH_TABLES = {"shared_user_groups", "shared_user_user_permissions"}

# prompts/22 §4.4 (migration-free note): the DatabaseCache table (`azura_cache` in
# production, `azura_cache_h1_test` in this suite) is deliberately OUTSIDE the
# migration graph - `migrate` will never create it, `manage.py createcachetable`
# does. It carries no app prefix, so the `app_prefixed` assertion below never sees
# it; its absence from the baseline is correct, not a gap to "fix".


def test_every_application_table_exists():
    """The 28 application tables must physically exist — `migrate --check` cannot say that."""
    with connection.cursor() as cursor:
        cursor.execute("select table_name from information_schema.tables where table_schema = 'public'")
        present = {row[0] for row in cursor.fetchall()}
    expected = {model._meta.db_table for _, model in _app_models()}
    assert len(expected) == sum(EXPECTED_MODEL_COUNTS.values())
    missing = sorted(expected - present)
    assert not missing, f"tables missing from the migrated database: {missing}"
    missing_through = sorted(AUTO_CREATED_THROUGH_TABLES - present)
    assert not missing_through, f"m2m through tables missing: {missing_through}"
    assert "shared_user" in present, "the custom AUTH_USER_MODEL table is missing"
    # Nothing carrying an app prefix may be unknown to the baseline: this is what would
    # catch a legacy table that the deployed schema carries and the models do not describe.
    app_prefixed = {table for table in present if table.startswith(APPS)}
    assert app_prefixed == expected | AUTO_CREATED_THROUGH_TABLES, (
        f"app-prefixed tables and the baseline disagree: "
        f"{sorted(app_prefixed ^ (expected | AUTO_CREATED_THROUGH_TABLES))}"
    )


def test_one_row_of_every_model_round_trips(baseline):
    """Insert and re-read one row per model, then count per model (§8).

    Two models deliberately get two rows - a second `ProcessCategory` to exercise the
    self-referencing `parent` FK and a second `Tool` to exercise `object_type` - so the
    assertion is coverage per model, not a raw row count.
    """
    created, _ = baseline
    by_model: dict[type, int] = {}
    for obj in created:
        by_model[type(obj)] = by_model.get(type(obj), 0) + 1
    registered = {model for _, model in _app_models()}
    missing = sorted(f"{model._meta.app_label}.{model.__name__}" for model in registered if model not in by_model)
    assert not missing, f"the baseline created no row for: {missing}"
    assert len(registered) == sum(EXPECTED_MODEL_COUNTS.values())
    for obj in created:
        model = type(obj)
        reloaded = model.objects.get(pk=obj.pk)
        assert reloaded.pk == obj.pk, f"{model.__name__}: pk did not round-trip"
    empty = []
    for label, model in _app_models():
        if not model.objects.exists():
            empty.append(f"{label}.{model.__name__}")
    assert not empty, f"models with no baseline row: {empty}"


def test_primary_key_types_match_what_the_models_declare():
    """`bigint` for auto pks, `uuid` for declared ones — the fake-initial landmine (§6)."""
    problems = []
    for label, model in _app_models():
        pk = model._meta.pk
        actual = _column_types(model._meta.db_table).get(pk.attname)
        expected = "uuid" if pk.get_internal_type() == "UUIDField" else "bigint"
        if actual != expected:
            problems.append(
                f"{label}.{model.__name__} ({model._meta.db_table}.{pk.attname}): expected {expected}, found {actual}"
            )
    assert not problems, "primary key type mismatch:\n  " + "\n  ".join(problems)


def test_cross_app_foreign_keys_resolve(baseline):
    """The FK chains that span apps must work: scheduling -> runsheets -> shared."""
    from resources.models import ToolQualification

    _, ctx = baseline
    header, step, tool = ctx["header"], ctx["step"], ctx["tool"]

    assert step.header_id.pk == header.pk
    assert ctx["group"].header_id.pk == header.pk
    assert ctx["tool_item"].step_id.pk == step.pk
    assert ctx["tool_item"].object_id.pk == tool.pk
    assert ctx["wait_item"].step_id_id == step.pk

    # AbstractItem exposes header-level data through the step: those are property
    # chains, not columns, and they break the moment an FK is renamed.
    tool_item = ctx["tool_item"]
    assert tool_item.header_id == header.pk
    assert tool_item.name == header.name
    assert tool_item.prefix == header.prefix
    assert tool_item.code == header.code
    assert tool_item.object_type == tool.object_type
    assert tool_item.tool_name == tool.name

    qualification = ToolQualification.objects.get()
    assert qualification.category_id.pk == ctx["category"].pk
    assert qualification.object_id.pk == tool.pk
    assert qualification.object_type == tool.object_type

    message = ctx["user"].message_set.get()
    assert message.to_user_id.pk == ctx["user"].pk


def test_step_has_no_stray_name_column_c22_is_false(baseline):
    """Closes 00-CONTEXT §6.3 C22 / §8: the chained assignment creates ONE column.

    `runsheets/models.py:52` reads `process_category = name = models.CharField(...)`
    and the old Windows-host measurement claimed the second binding is harmless. That
    measurement could not be reproduced in this checkout, so Phase 2 re-measured it
    from two independent sources: the generated `runsheets/0001_initial.py` contains
    `process_category` and no `name`, and the restored production schema dump has
    `process_category` and no `name`. This test is the permanent guard.
    """
    from runsheets.models import Step

    model_fields = {field.name for field in Step._meta.fields}
    assert "process_category" in model_fields
    assert "name" not in model_fields, (
        "Step now has a second `name` field: the chained assignment at runsheets/models.py:52 is binding after all."
    )
    columns = _column_types("runsheets_step")
    assert "process_category" in columns
    assert "name" not in columns, f"runsheets_step has a `name` column in the database; columns are {sorted(columns)}"
    assert Step.objects.get().process_category == ""


# Measured 2026-12-08 against the migrated scratch database: the models whose INSERT
# fails unless the caller supplies these fields. Foreign keys are structural, but the
# date columns are the C30 finding — `blank=True` with neither `null=True` nor a
# default only silences form validation, so a client that omits them is rejected by
# the database, not by Django.
FIELDS_REQUIRING_EXPLICIT_VALUES = {
    "resources.ProcessRecipe": ("category_id",),
    "resources.ToolQualification": ("category_id", "object_id"),
    "runsheets.Group": ("header_id",),
    "runsheets.Header": (
        "activation_date",
        "code",
        "completion_date",
        "created",
        "earliest_date",
        "last_update",
    ),
    "runsheets.Step": ("header_id", "start", "stop"),
    "scheduling.SchedulingEventLog": ("schedule_start",),
    "scheduling.SchedulingPriorityItem": ("header_id",),
    "scheduling.ToolItem": ("object_id", "step_id"),
    "scheduling.WaitItem": ("step_id",),
    "shared.Message": ("to_user_id",),
}

# The subset of the above that is a defect rather than a design choice (C30). When C30
# is fixed these columns gain `null=True` or a default and this list shrinks - update it
# and 00-CONTEXT.md §6.3 in the same commit.
C30_DATE_COLUMNS_WITHOUT_DEFAULT = {
    "runsheets.Header": (
        "activation_date",
        "completion_date",
        "created",
        "earliest_date",
        "last_update",
    ),
    "runsheets.Step": ("start", "stop"),
    "scheduling.SchedulingEventLog": ("schedule_start",),
}


def test_fields_that_need_explicit_values_are_recorded():
    """§8: "if a model cannot be instantiated with minimal arguments, that is a finding"."""
    found = {}
    for label, model in _app_models():
        names = _required_without_default(model)
        if names:
            found[f"{label}.{model.__name__}"] = names
    assert found == FIELDS_REQUIRING_EXPLICIT_VALUES, (
        "the set of model fields that must be supplied explicitly has changed; "
        "measured now:\n  " + "\n  ".join(f"{key}: {value}" for key, value in sorted(found.items()))
    )


def test_c30_date_columns_still_have_no_default():
    """Pins the C30 measurement so a fix is recorded rather than silently absorbed."""
    for dotted, expected_columns in C30_DATE_COLUMNS_WITHOUT_DEFAULT.items():
        label, model_name = dotted.split(".")
        model = apps.get_app_config(label).get_model(model_name)
        columns = _column_types(model._meta.db_table)
        missing = [
            column
            for column in expected_columns
            if column not in columns or columns[column] != "timestamp with time zone"
        ]
        assert not missing, f"{dotted}: unexpected date columns {missing}"
        still_required = [column for column in expected_columns if column in _required_without_default(model)]
        assert tuple(still_required) == expected_columns, (
            f"{dotted}: C30 status changed - {still_required} vs {expected_columns}. "
            "If the columns gained null=True or a default, update this guard and "
            "the C30 row in 00-CONTEXT.md §6.3."
        )


# ----------------------------------------------------------------------------------
# H2 (prompts/23 §3) — `shared/migrations/0003_user_openid_unique.py`.
#
# The migration has two halves: a `RunPython` data pass that repairs duplicates
# before the constraint lands, and an `AlterField` that adds `unique=True`. Both
# are tested here on a database that actually holds duplicates, forward and
# backward, plus the model/column flags the data pass's NULL argument relies on.
# ----------------------------------------------------------------------------------


def _openid_unique_index_names():
    """Unique index names on `shared_user.openid` alone, from the live schema.

    (`connection.introspection.get_indexes` — the spelling older prompts suggest —
    no longer exists in Django 6.1; `get_constraints` is its replacement.)
    """
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, "shared_user")
    return sorted(name for name, info in constraints.items() if info["columns"] == ["openid"] and info["unique"])


def test_user_openid_is_unique_not_null_and_indexed():
    """Pins the flags `shared/migrations/0003`'s dedup pass argues from.

    The migration's docstring says no NULL duplicates can exist because the column
    is NOT NULL, and that the unique index is what makes the auto-login lookup
    unambiguous. Both arguments are only as good as this pin: if `openid` ever
    became nullable, PostgreSQL would treat NULLs as distinct and the constraint
    would silently stop protecting `AutoLoginView`'s lookup. Pinned at three
    layers — the model flags, the live column's nullability, and the migrated
    schema's unique index.
    """
    from shared.models import User

    field = User._meta.get_field("openid")
    assert field.unique is True, "the auto-login credential column must be unique"
    assert field.null is False, "0003's dedup argument assumes the column is NOT NULL"
    assert field.editable is False, "openid is generated, never accepted from input"
    assert field.db_index is False, (
        "unique=True already creates a unique index in PostgreSQL; a second db_index "
        "would be redundant (deliberate decision, prompts/23 §3)"
    )

    columns = _column_types("shared_user")
    assert columns.get("openid") == "uuid"
    with connection.cursor() as cursor:
        cursor.execute(
            "select is_nullable from information_schema.columns "
            "where table_schema = 'public' and table_name = 'shared_user' and column_name = 'openid'"
        )
        assert cursor.fetchone()[0] == "NO", "the live column is nullable; 0003's argument no longer holds"

    assert _openid_unique_index_names(), "the migrated schema carries no unique index on shared_user.openid"


def test_openid_unique_migration_repairs_duplicates_forward_and_backward():
    """prompts/23 §3: migration 0003 forward *and* backward on duplicate data.

    Forward: with 0003 un-applied (so duplicates can be created at all), three rows
    share one openid. Applying 0003 keeps the value on the smallest-pk row,
    re-assigns a fresh uuid4 to the other two (resetting their `openid_2fa`), logs
    every reassignment as `auth event=openid_duplicate_reassigned user=<name>
    migration=shared.0003` — the deploy-log trail the migration's docstring promises
    — and lands the unique index. Backward: un-applying again drops the index and
    the data step is a no-op (you cannot un-rotate a value you did not record), so
    duplicates are insertable again. The test finishes by re-applying 0003, leaving
    the schema exactly as the rest of the suite expects.
    """
    from django.core.management import call_command

    from shared.models import User

    # --- state before: 0003 is applied. Un-apply it so duplicates exist at all.
    call_command("migrate", "shared", "0002_globals_singleton", verbosity=0)
    assert not _openid_unique_index_names()

    shared = uuid.uuid4()
    dup_rows = [
        User.objects.create(
            name=f"d{i}",
            email=f"dup{i}@example.com",
            username=f"dup{i}@example.com",
            password="unused",
            openid=shared,
        )
        for i in range(3)
    ]
    keeper_pk = min(row.pk for row in dup_rows)
    # Every row claims a 2FA factor, so the reassignments' flag reset is observable
    # and the keeper's untouched flag is too.
    for row in dup_rows:
        User.objects.filter(pk=row.pk).update(openid_2fa=True)

    # --- forward: capture the `azura` log, then apply.
    import logging

    azura = logging.getLogger("azura")
    lines = []

    class Collector(logging.Handler):
        def emit(self, record):
            lines.append(record.getMessage())

    handler = Collector(level=logging.INFO)
    azura.addHandler(handler)
    previous_level, previous_propagation = azura.level, azura.propagate
    azura.setLevel(logging.INFO)
    azura.propagate = True
    try:
        call_command("migrate", "shared", verbosity=0)
    finally:
        azura.removeHandler(handler)
        azura.setLevel(previous_level)
        azura.propagate = previous_propagation

    reassignment_lines = [line for line in lines if "event=openid_duplicate_reassigned" in line]
    assert reassignment_lines, f"no reassignment was logged; azura lines: {lines}"
    assert all("migration=shared.0003" in line for line in reassignment_lines)
    logged_names = sorted(line.split("user=", 1)[1].split(" ", 1)[0] for line in reassignment_lines)
    expected_names = sorted(row.name for row in dup_rows if row.pk != keeper_pk)
    assert logged_names == expected_names, f"logged {logged_names}, expected {expected_names}"

    keeper = User.objects.get(pk=keeper_pk)
    assert keeper.openid == shared, "the smallest-pk row keeps the value"
    assert keeper.openid_2fa is True, "the keeper is not touched at all"
    for row in dup_rows:
        if row.pk == keeper_pk:
            continue
        fresh = User.objects.get(pk=row.pk)
        assert fresh.openid != shared, f"row {row.pk} was not re-assigned"
        assert fresh.openid_2fa is False, f"row {row.pk} kept a 2FA factor earned by the destroyed credential"
    assert _openid_unique_index_names(), "0003 must land the unique index"

    # --- backward: the index is gone and duplicates are insertable again.
    call_command("migrate", "shared", "0002_globals_singleton", verbosity=0)
    assert not _openid_unique_index_names()
    User.objects.create(
        name="dup9", email="dup9@example.com", username="dup9@example.com", password="unused", openid=shared
    )

    # --- and forward once more, leaving the schema as the rest of the suite expects.
    call_command("migrate", "shared", verbosity=0)
    assert _openid_unique_index_names()
