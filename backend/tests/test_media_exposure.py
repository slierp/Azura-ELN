"""Deployment exposure tests (Phase 7, prompts/19 §4).

prompts/19 §4 requires that `MEDIA_ROOT` is **not** served directly and that
`backend/files/backups/` is unreachable over HTTP, and says explicitly: **"Test that last
one against a running server; do not assume it."**

That live-server probe was run by hand (see docs/deployment.md §"Proof"). These tests are
the regression guard for it: they re-run the same assertions inside the suite so that a
future `urlpatterns` edit which mounts `MEDIA_ROOT` - the one-line change that would turn
every encrypted backup archive into a public download - fails CI instead of shipping.

The threat model is concrete. `MEDIA_ROOT/backups/` holds the internal plaintext archive
(`int_bu_users.json`) and the Fernet-encrypted external one. The internal archive is the
whole user table including 2FA seeds. Serving it is a full account compromise, and the
`tar.extractall()` finding from prompt 06 is how such a breach becomes persistent.
"""

from pathlib import Path

import pytest
from django.conf import settings
from django.urls import resolve

pytestmark = pytest.mark.django_db

# Paths a hostile client would try. Each one must not resolve to a view that can read
# anything outside MEDIA_ROOT/profile_pictures.
BACKUP_PATHS = [
    "/files/backups/int_bu_users.json",
    "/files/backups/",
    "/files/",
    "/api/files/backups/int_bu_users.json",
    "/api/files/backups/",
    "/files/profile_pictures/../../backups/int_bu_users.json",
]


def _resolves(path: str) -> bool:
    """True if the URLconf routes `path` to a view at all."""
    try:
        resolve(path)
    except Exception:
        return False
    return True


@pytest.mark.parametrize("path", BACKUP_PATHS)
def test_no_backup_path_is_routed(path):
    """Every backup URL must 404 at the router - not merely be refused by a view.

    A view-level refusal is one regex away from being wrong; an unrouted path cannot be
    served at all.
    """
    assert not _resolves(path), f"{path} is routed and could serve MEDIA_ROOT contents"


def test_media_root_is_not_mounted_in_the_urlconf():
    """No static() helper or document_root pointing at MEDIA_ROOT may appear.

    Mounting `static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)` is the
    conventional dev-server convenience and it is exactly what would expose backups/.
    """
    from backend import urls as backend_urls

    source = Path(backend_urls.__file__).read_text()
    assert "document_root" not in source, "backend/urls.py mounts a document_root"
    assert "MEDIA_ROOT" not in source, "backend/urls.py references MEDIA_ROOT"
    assert "static(settings.MEDIA_URL" not in source, "backend/urls.py serves MEDIA_URL statically"


def test_the_only_file_serving_route_is_the_authenticated_profile_picture_view():
    """Under the `files/` prefix exactly one route exists, and it is contract-frozen."""
    from django.urls import get_resolver

    resolver = get_resolver()
    file_routes = []

    def walk(patterns, prefix=""):
        for pattern in patterns:
            if hasattr(pattern, "url_patterns"):
                walk(pattern.url_patterns, prefix + str(pattern.pattern))
            else:
                file_routes.append(prefix + str(pattern.pattern))

    walk(resolver.url_patterns)
    under_files = [route for route in file_routes if "files/" in route]
    assert under_files == ["api/files/profile_pictures/<str:path>"], f"the files/ prefix grew a route: {under_files}"


def test_the_profile_picture_route_refuses_an_unauthenticated_request(client):
    """The single file route is gated. 401, not a body."""
    response = client.get("/api/files/profile_pictures/owner@example.com.jpg")
    assert response.status_code == 401


def test_collectstatic_target_is_separate_from_media_root():
    """STATIC_ROOT and MEDIA_ROOT must not overlap, or collectstatic writes into user data."""
    static_root = Path(settings.STATIC_ROOT)
    media_root = Path(settings.MEDIA_ROOT)
    assert static_root != media_root
    assert not static_root.is_relative_to(media_root), f"STATIC_ROOT {static_root} sits inside MEDIA_ROOT {media_root}"
    assert not media_root.is_relative_to(static_root), f"MEDIA_ROOT {media_root} sits inside STATIC_ROOT {static_root}"


def test_backups_directory_is_gitignored():
    """The archive must never be committed even if a route ever exposes it."""
    import subprocess

    repo = Path(__file__).resolve().parent.parent
    result = subprocess.run(
        ["git", "check-ignore", "-q", "backend/files/backups/int_bu_users.json"],
        cwd=repo,
        capture_output=True,
    )
    assert result.returncode == 0, "backend/files/backups/ is not gitignored"
