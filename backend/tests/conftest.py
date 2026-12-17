"""pytest configuration (Phase 2, prompts/03-phase-2-migrations.md §8).

Phase 0 left this file empty on purpose; Phase 1 shipped the settings package; Phase 2
wires the suite onto a **real PostgreSQL database** through pytest-django.

Two things are pinned here, and both matter because the developer database
(`localhostdb`) lives on a server shared with other machines (00-CONTEXT §2):

1. **Flavour.** `pyproject.toml` names `DJANGO_SETTINGS_MODULE = "backend.settings.test"`
   directly, and has to: pytest-django forces the settings import inside
   `pytest_load_initial_conftests`, i.e. before this file is imported, so the flavour cannot be
   selected from a conftest (prompts/03 §8; pinned by `tests/test_settings.py:366`).
   `backend.settings` — the flavour shim, which reads `AZURA_SETTINGS_FLAVOUR` — still resolves
   for `manage.py` / `wsgi.py` / `asgi.py` (pinned at `tests/test_settings.py:361`), and the
   `setdefault` below keeps the test flavour selected when someone overrides
   `DJANGO_SETTINGS_MODULE` to the shim on the command line; an explicit
   `AZURA_SETTINGS_FLAVOUR=dev python -m pytest` still wins either way.
2. **Test database name.** `backend/settings/test.py` maps `AZURA_TEST_DB_NAME` onto
   `DATABASES["default"]["TEST"]["NAME"]`. Re-applying the pin in `pytest_configure`
   keeps it independent of settings-module import order, and the guard below refuses a
   configuration in which the test database *is* the development database — the one
   case where a test run would destroy real data.

pytest-django creates and drops the test database on the configured host. On a machine
with no reachable database the DB-backed tests fail and everything else stays green.
"""

import os

import pytest
from datetime import UTC

# Dedicated scratch database for the test run (prompts/03 §3). Created and dropped by
# pytest-django; it is never a name that holds real data.
DEFAULT_TEST_DB_NAME = "azura_scratch_test"

# Names a test run must never own: pytest-django DROPs the test database when the
# session ends (prompt 03 §2 forbids a test run mutating the development database).
FORBIDDEN_TEST_DB_NAMES = {"localhostdb", "azura_scratch", "azura_prodcopy"}

os.environ.setdefault("AZURA_SETTINGS_FLAVOUR", "test")
os.environ.setdefault("AZURA_TEST_DB_NAME", DEFAULT_TEST_DB_NAME)


def pytest_configure(config):
    """Pin the settings flavour and the test database, then sanity-check both."""
    from django.conf import settings

    database = settings.DATABASES["default"]
    test_name = os.environ.get("AZURA_TEST_DB_NAME") or DEFAULT_TEST_DB_NAME
    database.setdefault("TEST", {})["NAME"] = test_name

    if test_name == database["NAME"]:
        raise RuntimeError(
            "AZURA_TEST_DB_NAME must not equal DATABASES['default']['NAME'] "
            f"(both are '{test_name}'): a test run drops and recreates the test "
            "database, so that name must never hold real data."
        )
    if test_name in FORBIDDEN_TEST_DB_NAMES:
        raise RuntimeError(
            f"AZURA_TEST_DB_NAME is '{test_name}', which names a database holding real "
            "data on the dev server. A pytest session drops its database on exit "
            "(prompts/03 §2): use a name outside "
            f"{sorted(FORBIDDEN_TEST_DB_NAMES)}."
        )


def pytest_report_header(config):
    """Print, on every run, which settings and which database the tests will use."""
    from django.conf import settings

    database = settings.DATABASES["default"]
    return [
        f"azura settings flavour: {getattr(settings, 'FLAVOUR', 'unknown')}",
        "azura test database: "
        f"{database['TEST']['NAME']} (source database: {database['NAME']}, "
        f"host: {database['HOST']})",
    ]


# ----------------------------------------------------------------------------------
# §4 of prompts/08-phase-4-resources.md - the `resources` fixture set.
#
# Prompts 09 (`tests/test_resources_access.py`) and 10 (`tests/test_resources_crud.py`)
# build on these fixtures and must be able to use them **unmodified**, so they live
# here rather than in `tests/test_resources_contract.py`. Every fixture below needs a
# database: request it from a test that carries `@pytest.mark.django_db` (or mark the
# test with `use_fixture_names`, the pytest-django spelling), exactly as the
# `resources` suites do.
#
# The bitmask convention is `ProcessCategory.runsheet_access` read as bits, bit 0 <->
# prefix 'A' - see `get_prefix_list` at `resources/views.py:10-24`. Values used here
# (and stated in `docs/api/resources.md` §5):
#
# | user          | `restrict_access` | `runsheet_access` |
# |---------------|-------------------|-----------------|
# | `user_open`   | False           | 0b000 (0)         | no restriction: sees everything |
# | `user_a`      | True            | 0b001 (1)         | bit 0 only                    |
# | `user_b`      | True            | 0b010 (2)         | bit 1 only                    |
#
# and the two restricted categories: `Root` requires bit 0 (`0b001`, so `user_a` may
# see it and `user_b` may not) and `Locked` requires bit 2 (`0b100`, visible to **neither**).
# ----------------------------------------------------------------------------------


@pytest.fixture
def resource_users():
    """The three §5 users, plus a staff (`is_staff=True`) controller row.

    `password` is stored verbatim: these rows are never authenticated through
    `LoginView`, they only exist so the session cookie can carry a real user UUID and
    so the privilege claims (`stf`/`spr`) can mirror a real row. `check_authentication_staff`
    and `check_authentication_superuser` read the **claims** - their database re-read is
    commented out in `shared/views.py` - so a test may also override a claim.
    """
    from shared.models import User

    spec = {
        # name (<=4 chars, unique), email, restrict_access, runsheet_access
        "user_open": ("opn", "user-open@example.com", False, 0b000),
        "user_a": ("ua", "user-a@example.com", True, 0b001),
        "user_b": ("ub", "user-b@example.com", True, 0b010),
        # used by the prompt 08 contract tests for the write endpoints
        "controller": ("ctrl", "controller@example.com", False, 0b000),
    }

    made = {}
    for key, (name, email, restrict_access, runsheet_access) in spec.items():
        made[key] = User.objects.create(
            name=name,
            email=email,
            username=email,
            password="unused",
            is_active=True,
            is_staff=key == "controller",
            restrict_access=restrict_access,
            runsheet_access=runsheet_access,
        )
    return made


@pytest.fixture
def category_tree():
    """`Root` -> `Child` -> `Grandchild` (three levels) and a second tree `Other` ->
    `OtherChild`, plus the top-level `Locked` category (prompts/08 §4, prompts/09 §2).

    Only `Root` and `Locked` carry `restrict_access=True`; `Child` and `Grandchild` are
    unrestricted, so the cascade through `RestrictedCategoriesMixin` is what is under
    test. Measured today (before prompt 09's fix): `user_b` sees neither `Root` nor
    `Child` but **does** see `Grandchild` - the C1 leak.
    """
    from resources.models import ProcessCategory

    root = ProcessCategory.objects.create(name="Root", restrict_access=True, runsheet_access=0b001)
    child = ProcessCategory.objects.create(name="Child", parent_id=root, runsheet_access=0)
    grandchild = ProcessCategory.objects.create(name="Grandchild", parent_id=child, runsheet_access=0)
    other = ProcessCategory.objects.create(name="Other")
    other_child = ProcessCategory.objects.create(name="OtherChild", parent_id=other)
    locked = ProcessCategory.objects.create(name="Locked", restrict_access=True, runsheet_access=0b100)
    return {
        "Root": root,
        "Child": child,
        "Grandchild": grandchild,
        "Other": other,
        "OtherChild": other_child,
        "Locked": locked,
    }


@pytest.fixture
def resource_rows(category_tree):
    """Rows hanging off the tree: one recipe and one qualification per level, plus tools.

    `ProcessRecipe` and `ToolQualification` exist on `Root`, `Child` and `Grandchild`
    so prompt 09 can measure whether hiding a category also hides the rows that point
    at it (it does not - see `docs/api/resources.md` §6).
    """
    from resources.models import ProcessRecipe, Tool, ToolQualification

    recipes = {
        name: ProcessRecipe.objects.create(
            category_id=category_tree[name],
            name=f"rec-{name}",
            protocol=f"protocol of {name}",
            custom_settings=[{"a": 1}],
        )
        for name in ("Root", "Child", "Grandchild")
    }
    tools = {
        "tool_one": Tool.objects.create(name="tool-one", object_type=0),
        "tool_two": Tool.objects.create(name="tool-two", object_type=0, availability_set=True, week_days=0b101),
        "operator": Tool.objects.create(name="oper-one", object_type=1),
    }
    qualifications = {}
    for name in ("Root", "Child", "Grandchild"):
        qualifications[name] = ToolQualification.objects.create(
            category_id=category_tree[name], object_id=tools["tool_one"]
        )
    qualifications["Other"] = ToolQualification.objects.create(
        category_id=category_tree["Other"], object_id=tools["tool_two"]
    )

    return {"categories": category_tree, "recipes": recipes, "tools": tools, "qualifications": qualifications}


@pytest.fixture
def session_headers():
    """The auth cookie, minted the way `LoginMixin.make_jwt` does.

    Same shape `tests/test_shared_auth.py`, `tests/test_shared_files.py` and
    `tests/test_backup.py` settled on: HS256 JWT signed with `settings.SECRET_KEY`,
    carrying the seven claims `check_authentication` requires
    (`id, tag, exp, stf, spr, res, acc`), with `stf`/`spr`/`res`/`acc` copied from the
    row so a claim cannot drift from the user it stands for.
    """
    import jwt
    from datetime import datetime, timedelta

    from django.conf import settings

    def make(user, **claim_overrides):
        payload = {
            "id": str(user.id),
            "tag": user.name,
            "exp": (datetime.now(UTC) + timedelta(hours=8)).timestamp(),
            "stf": user.is_staff,
            "spr": user.is_superuser,
            "res": user.restrict_access,
            "acc": user.runsheet_access,
        }
        payload.update(claim_overrides)
        return {"Cookie": f"{settings.HTTP_ONLY_COOKIE}=" + jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")}

    return make


@pytest.fixture
def client_for(session_headers):
    """One `Client` per session.

    `claims=` is not used by the fixtures themselves, but it is how a test can be staff
    without a staff row - `check_authentication_staff` trusts the `stf` claim, its
    database re-read being commented out in `shared/views.py:48`.
    `raise_request_exception=False` is required: several `resources` views answer HTTP
    500 with Django's HTML error page (measured; see `docs/api/resources.md` §4).
    """
    from django.test import Client

    def make(user, **claim_overrides):
        return Client(headers=session_headers(user, **claim_overrides), raise_request_exception=False)

    return make


# ----------------------------------------------------------------------------------
# §4 of prompts/15-phase-6-scheduling.md - the deterministic scheduling fixture that
# prompts 16 (algorithm) and 17 (jobs/transactions) both build on.
# ----------------------------------------------------------------------------------


@pytest.fixture
def scheduling_fixture():
    """Deterministic scheduling input: categories, qualified resources, two sheets.

    Three categories (Beta is a child of Alpha, so the category-tree walk is exercised),
    one tool and one operator each qualified for exactly one category, two ACTIVE
    runsheets with known step graphs, a `ScheduleCreationSettings` row and a frozen start.
    The scheduler core has no randomness (resource choice is `np.intersect1d`, sorted);
    `random.seed`/`DELAY_SEED` are pinned anyway so 16/17 cannot add an un-pinned random
    dependency by accident.

    Two properties make the run reproducible: **every step resolves to exactly ONE
    qualified resource** (Beta steps see only `tool_beta`, Alpha carries no qualification;
    the Gamma operator step sees only `oper_gamma`), so the schedule does not depend on
    which UUID `np.intersect1d` sorts first (defect C23); and **business hours are off**
    (`start_time == end_time`), the frozen start is a Thursday inside `week_days=31`, and
    every step is `groups=False` with the whole duration in `time_fixed`, so
    `duration == time_fixed` exactly. `schedule_start` is `auto_now_add`, pinned with
    `.update()` (bypasses `pre_save`) after creation.

    The consuming run must be `@pytest.mark.django_db(transaction=True)`: `_run_scheduling`
    calls `django.db.connections.close_all()`, and only committed rows survive that on the
    scheduler's fresh connection.
    """
    import random
    from datetime import datetime, time, timedelta

    from django.conf import settings

    from resources.models import ProcessCategory, Tool, ToolQualification
    from runsheets.enums import HeaderState
    from runsheets.models import Group, Header, Step
    from scheduling.models import ScheduleCreationSettings
    from shared.models import Globals
    from shared.utils import ensure_globals_row

    random.seed(settings.DELAY_SEED)  # the only randomness is mule.py's job delay

    ensure_globals_row()
    globals_row = Globals.objects.get(pk=1)
    globals_row.globe_area = 6  # 'Europe'
    globals_row.timezone = 0  # first sorted Europe zone = Europe/Amsterdam (UTC+1 in Jan)
    globals_row.save()

    cat_alpha = ProcessCategory.objects.create(name="Alpha")
    cat_beta = ProcessCategory.objects.create(name="Beta", parent_id=cat_alpha)
    cat_gamma = ProcessCategory.objects.create(name="Gamma")

    tool_beta = Tool.objects.create(name="sched-tool-beta", object_type=0)
    oper_gamma = Tool.objects.create(name="sched-oper-gamma", object_type=1)
    ToolQualification.objects.create(category_id=cat_beta, object_id=tool_beta)
    ToolQualification.objects.create(category_id=cat_gamma, object_id=oper_gamma)

    frozen_start = datetime(2026, 1, 15, 8, 0, tzinfo=UTC)  # a Thursday
    schedule_settings = ScheduleCreationSettings.objects.create(
        id=1,
        start_time=time(0, 0),
        end_time=time(0, 0),
        week_days=31,
        schedule_duration=1,
        schedule_start_now=False,
        business_block=True,
        strict_prioritization=False,
        replace_existing=True,
    )
    ScheduleCreationSettings.objects.filter(id=1).update(schedule_start=frozen_start)
    schedule_settings.refresh_from_db()

    def make_header(code, prefix):
        return Header.objects.create(
            code=code,
            prefix=prefix,
            name="opn",
            title=f"title-{code}",
            created=frozen_start,
            last_update=frozen_start,
            earliest_date=frozen_start,
            completion_date=frozen_start,
            activation_date=frozen_start,
            state=HeaderState.ACTIVE,  # the scheduler refuses anything else
        )

    header_one = make_header(101, "A")
    header_two = make_header(102, "B")

    # Two sample groups per sheet. The steps below are `groups=False`, so these are
    # inert for `amount` (it stays 0); they exist because `process_runsheets` reads
    # `groups_query['header_id']` before its "allow groups.empty" guard, and a column-
    # less empty frame raises KeyError (utils.py:908 - reported for prompt 16).
    def make_groups(header):
        return [Group.objects.create(header_id=header, label=lbl, size=1, prefix=header.prefix) for lbl in ("G1", "G2")]

    make_groups(header_one)
    make_groups(header_two)

    sentinel = datetime(1990, 1, 1, tzinfo=UTC)  # the "not started" marker
    half_hour = timedelta(minutes=30)

    def make_step(header, previous_id, category, tool=False, tool_needed=False, operator=False, operator_needed=False):
        return Step.objects.create(
            header_id=header,
            previous_id=previous_id,
            process_category=category,
            prefix=header.prefix,
            tool=tool,
            tool_needed=tool_needed,
            operator=operator,
            operator_needed=operator_needed,
            time_fixed=half_hour,
            start=sentinel,
            stop=sentinel,
        )

    steps = {
        # sheet one: a Beta tool step, a Gamma operator step, an Alpha wait step
        "s1_0": make_step(header_one, 0, "Beta", tool=True, tool_needed=True),
        "s1_1": make_step(header_one, 1, "Gamma", operator=True, operator_needed=True),
        "s1_2": make_step(header_one, 2, "Alpha"),
        # sheet two: a Beta tool step and an Alpha wait step
        "s2_0": make_step(header_two, 0, "Beta", tool=True, tool_needed=True),
        "s2_1": make_step(header_two, 1, "Alpha"),
    }

    return {
        "categories": {"alpha": cat_alpha, "beta": cat_beta, "gamma": cat_gamma},
        "tools": {"beta": tool_beta},
        "operators": {"gamma": oper_gamma},
        "headers": {"one": header_one, "two": header_two},
        "steps": steps,
        "settings": schedule_settings,
        "frozen_start": frozen_start,
        "selected_ids": [header_one.id, header_two.id],
    }
