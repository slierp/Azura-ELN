"""pytest configuration (Phase 2, prompts/03-phase-2-migrations.md §8).

Phase 0 left this file empty on purpose; Phase 1 shipped the settings package; Phase 2
wires the suite onto a **real PostgreSQL database** through pytest-django.

Two things are pinned here, and both matter because the developer database
(`localhostdb`) lives on a server shared with other machines (00-CONTEXT §2):

1. **Flavour.** `pyproject.toml` keeps `DJANGO_SETTINGS_MODULE = "backend.settings"`
   (prompt 02 §4.3 requires that exact value to keep resolving, and
   `tests/test_settings.py:265` guards its presence). `backend.settings` is the flavour
   shim, which reads `AZURA_SETTINGS_FLAVOUR` — so the test flavour is selected here
   with `setdefault`, and `AZURA_SETTINGS_FLAVOUR=dev python -m pytest` still wins.
2. **Test database name.** `backend/settings/test.py` maps `AZURA_TEST_DB_NAME` onto
   `DATABASES["default"]["TEST"]["NAME"]`. Re-applying the pin in `pytest_configure`
   keeps it independent of settings-module import order, and the guard below refuses a
   configuration in which the test database *is* the development database — the one
   case where a test run would destroy real data.

pytest-django creates and drops the test database on the configured host. On a machine
with no reachable database the DB-backed tests fail and everything else stays green.
"""

import os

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
