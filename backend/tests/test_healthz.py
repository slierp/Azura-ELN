"""Tests for the additive GET /healthz probe (Phase 7, prompts/19 §4).

The endpoint is infrastructure, not contract, so these tests assert the properties that
make it safe to expose unauthenticated: read-only, non-caching, non-leaking, and verb-
restricted. They also pin that it lives at the ROOT of the URLconf and not under /api/,
because that is what keeps the frozen API contract untouched.
"""

import pytest
from django.db.utils import OperationalError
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


def test_healthz_issues_exactly_one_query(client):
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
    # A successful probe issues exactly one statement. Anything more means the probe grew
    # a dependency that can itself fail, which is what a probe is supposed to avoid.
    assert len(captured.captured_queries) == 1, (
        f"healthz issued {len(captured.captured_queries)} queries: {[q['sql'] for q in captured.captured_queries]}"
    )
    assert captured.captured_queries[0]["sql"].upper().startswith("SELECT"), (
        f"healthz must be read-only, issued: {captured.captured_queries[0]['sql']!r}"
    )
