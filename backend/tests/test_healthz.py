"""Tests for the additive GET /healthz probe (Phase 7, prompts/19 §4).

The endpoint is infrastructure, not contract, so these tests assert the properties that
make it safe to expose unauthenticated: read-only, non-caching, non-leaking, and verb-
restricted. They also pin that it lives at the ROOT of the URLconf and not under /api/,
because that is what keeps the frozen API contract untouched.
"""

import pytest
from django.db.utils import InterfaceError, OperationalError, ProgrammingError
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_healthz_is_registered_at_the_root_not_under_api():
    """/api/ is the frozen contract; healthz must not have been added to it."""
    url = reverse("healthz")
    assert url == "/healthz", f"healthz moved under the frozen /api/ prefix: {url}"
    assert not url.startswith("/api/"), f"healthz must stay out of the /api/ contract: {url}"


def test_healthz_returns_200_when_the_database_is_reachable(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_healthz_forbids_every_verb_but_get(client):
    """ "Read-only" has to be enforced, not just documented: a POST must not reach the DB."""
    for verb in ("post", "put", "patch", "delete"):
        response = getattr(client, verb)("/healthz")
        assert response.status_code == 405, f"{verb.upper()} /healthz returned {response.status_code}, expected 405"


@pytest.mark.parametrize("verb", ["get"])
def test_healthz_sets_no_store(verb, client):
    """A proxy that cached a healthy reply would hide a database outage."""
    response = client.get("/healthz")
    assert response.headers.get("Cache-Control") == "no-store"


def test_healthz_returns_503_without_leaking_driver_details(client, monkeypatch):
    """The body is a fixed string; the host, port and driver message stay in the log."""

    def explode(*args, **kwargs):
        raise OperationalError(
            "(connection failed) host=db.internal port=5432 user=azura password=hunter2 detail=authentication failed"
        )

    monkeypatch.setattr("django.db.connection.cursor", explode)

    response = client.get("/healthz")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
    body = response.content.decode()
    # None of the connection details may appear in an unauthenticated response.
    for leaked in ("db.internal", "5432", "azura", "hunter2", "authentication failed"):
        assert leaked not in body, f"healthz leaked {leaked!r} to an unauthenticated caller"


@pytest.mark.parametrize("error_class", [OperationalError, ProgrammingError, InterfaceError])
def test_healthz_answers_503_for_every_database_error_class(client, monkeypatch, error_class):
    """The 503 covers the whole `django.db.utils.Error` family, not one class (prompt 25 §5).

    A dead finding said `/healthz` "catches `django.db.DatabaseError` and so misses psycopg
    errors". Measured, it does not: `backend/health.py:37` imports
    `django.db.utils.Error as DatabaseError` - the base class every Django database failure
    descends from - and `backend/health.py:63-67` documents that psycopg3's `QueryCanceled`
    arrives as an `OperationalError`. This test makes the claim durable for the three classes
    a reviewer is most likely to name. `InterfaceError` is the sharpest case: it sits
    directly under `Error` and OUTSIDE the narrower `DatabaseError` subtree (measured:
    `InterfaceError.__mro__` = Error, Exception), so only a handler that catches `Error`
    covers it. Each case also asserts the connection survives the failure, so a pooled
    session is usable by whoever borrows it next.
    """
    from django.db import connection

    def explode(*args, **kwargs):
        raise error_class("simulated database failure")

    monkeypatch.setattr("django.db.connection.cursor", explode)

    response = client.get("/healthz")

    assert response.status_code == 503, f"{error_class.__name__} must surface as 503, not {response.status_code}"
    assert response.json() == {"status": "unavailable"}

    monkeypatch.undo()
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        assert cursor.fetchone()[0] == 1, f"{error_class.__name__} left the connection unusable"


def test_healthz_does_not_swallow_non_database_exceptions(client, monkeypatch):
    """The negative: a programming error must not masquerade as a database outage (prompt 25 §5.3).

    The handler catches `django.db.utils.Error` and nothing else, so an exception outside
    that family - a bug in the probe code itself - propagates to the caller. A health
    endpoint that turns a programming error into "database is down" sends the operator to
    the wrong console. Measured, the code already propagates it; this test pins the
    property rather than changing it (the test client raises request exceptions by
    default, which is what makes the propagation observable here).
    """

    def explode(*args, **kwargs):
        raise RuntimeError("not a database error")

    monkeypatch.setattr("django.db.connection.cursor", explode)

    with pytest.raises(RuntimeError, match="not a database error"):
        client.get("/healthz")


def test_healthz_issues_exactly_one_data_statement(client):
    """The probe must stay cheap: it is called on every health check interval.

    `CaptureQueriesContext` forces the debug cursor on, because `connection.queries` is
    only recorded when DEBUG or force_debug_cursor is set and the test suite runs with
    DEBUG=False.
    """
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as captured:
        response = client.get("/healthz")

    assert response.status_code == 200
    sql = [q["sql"] for q in captured.captured_queries]
    # The bound costs statements (read the old cap, narrow it, restore it), so "exactly one
    # statement" is no longer the property under test. What still is: exactly one statement
    # touches anything other than this session's GUCs, and it is `SELECT 1`.
    data_statements = [s for s in sql if "statement_timeout" not in s]
    assert data_statements == ["SELECT 1"], f"healthz must issue only the probe at the data level, issued: {sql}"
    assert len(captured.captured_queries) == 4, f"healthz grew beyond the probe and its timeout pair: {sql}"
    for statement in sql:
        assert statement.upper().startswith("SELECT"), f"healthz must be read-only, issued: {statement!r}"


def test_healthz_bounds_the_probe_statement_and_restores_the_session(client):
    """The cap goes on before `SELECT 1`, and the session is left exactly as it was found.

    This is the half that is easy to break: a probe that narrows `statement_timeout` and
    puts back the *server* default instead of what it found would quietly un-configure a
    database whose operator set a global timeout, or a session some other layer had
    narrowed. So the test plants a distinctive value first and demands to see it again.
    """
    from django.conf import settings
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    planted = "5s"
    with connection.cursor() as cursor:
        cursor.execute(f"SET statement_timeout = '{planted}'")

    cap = settings.HEALTH_CHECK_STATEMENT_TIMEOUT_MS
    with CaptureQueriesContext(connection) as captured:
        response = client.get("/healthz")

    assert response.status_code == 200
    sql = [q["sql"] for q in captured.captured_queries]
    # 1. read the old cap, 2. narrow it, 3. probe, 4. put the old cap back.
    assert sql == [
        "SELECT current_setting('statement_timeout')",
        f"SELECT set_config('statement_timeout', '{cap}', false)",
        "SELECT 1",
        f"SELECT set_config('statement_timeout', '{planted}', false)",
    ], f"healthz statement order changed: {sql}"

    with connection.cursor() as cursor:
        cursor.execute("SELECT current_setting('statement_timeout')")
        after = cursor.fetchone()[0]
    assert after == planted, f"healthz left the pooled connection capped at {after!r}, expected {planted!r}"


def test_bound_is_lifted_when_the_probe_fails():
    """The `finally` is not decoration: a failed probe must not leave the cap behind.

    The condition this defends against is a database that answers slowly rather than not at
    all, so the failure path is the bound's normal path. The inner statement is made to fail
    *without* the server aborting the surrounding test transaction, which is what the
    production probe does: `ATOMIC_REQUESTS` is not enabled, so a request runs in autocommit
    and a cancelled statement leaves the session usable and the restore intact.
    """
    from django.db import connection

    from backend.health import bounded_statement_timeout

    planted = "7s"
    with connection.cursor() as cursor:
        cursor.execute(f"SET statement_timeout = '{planted}'")

    with pytest.raises(RuntimeError, match="probe failed"), bounded_statement_timeout(120):
        raise RuntimeError("probe failed")

    with connection.cursor() as cursor:
        cursor.execute("SELECT current_setting('statement_timeout')")
        after = cursor.fetchone()[0]
    assert after == planted, f"a failed probe left the connection capped at {after!r}, expected {planted!r}"


def test_the_statement_bound_actually_cancels_a_slow_statement():
    """The cap must be a real bound, not a hint: a 5 s statement dies in milliseconds.

    `SELECT pg_sleep(5)` stands in for a wedged database. Two things are pinned. The wall
    clock is bounded by the cap rather than by the statement - the promise the probe makes
    to a watchdog. And the exception is a `django.db.utils.DatabaseError`, which is the only
    thing `healthz` catches: a cancellation of any other class would surface as a 500 that
    no load balancer acts on, instead of the 503 it does.
    """
    import time

    from django.db import connection
    from django.db.utils import DatabaseError

    from backend.health import bounded_statement_timeout

    started = time.monotonic()
    with (
        pytest.raises(DatabaseError) as caught,
        bounded_statement_timeout(50),
        connection.cursor() as cursor,
    ):
        cursor.execute("SELECT pg_sleep(5)")
        cursor.fetchone()
    elapsed = time.monotonic() - started

    assert elapsed < 1.0, f"the bound did not bite: a capped 5 s statement took {elapsed:.3f} s"
    assert "cancel" in str(caught.value).lower(), f"unexpected cancellation error: {caught.value}"


def test_healthz_ignores_the_bound_when_it_is_turned_off(client):
    """`AZURA_HEALTH_CHECK_STATEMENT_TIMEOUT_MS=0` is documented as "no bound"."""
    from django.db import connection
    from django.test import override_settings
    from django.test.utils import CaptureQueriesContext

    with override_settings(HEALTH_CHECK_STATEMENT_TIMEOUT_MS=0), CaptureQueriesContext(connection) as captured:
        response = client.get("/healthz")

    assert response.status_code == 200
    sql = [q["sql"] for q in captured.captured_queries]
    assert sql == ["SELECT 1"], f"with the bound disabled, healthz must issue only the probe: {sql}"
