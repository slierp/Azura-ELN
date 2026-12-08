"""Phase 3a contract regression net (prompts/04-phase-3-shared.md §5.4).

Every route in `shared/urls.py` is replayed **unauthenticated** — no cookies at all —
with five verbs and two body variants, and the status code, content type and body
must match what the app returns today. The expectations are frozen in
`tests/fixtures/shared_unauthenticated_matrix.json`: 35 routes x 5 verbs x 2 variants
= 350 rows, captured 2026-12-08 against the scratch PostgreSQL database by the
throwaway `tests/test_zz_capture.py` probe (that probe has been deleted; this file
is what replaces it). PATCH is included because DRF offers `partial_update` on every
`APIView`; no view in `shared` defines one, so PATCH is HTTP 405 on all 35 routes.

Why two body variants: a request whose media type DRF has no parser for (the
`no-body` variant — one opaque byte, media type `application/octet-stream`) makes
DRF's parser fail **before** the view can guard it, so the answer is HTTP 415
`Unsupported media type "application/octet-stream" in request.` whenever the view
touches `request.data` outside a `try:` block. A JSON body, on the other hand,
parses cleanly and the view's own `except:` handlers turn the missing keys into
`APIException('Invalid input!')`, which is HTTP 500. Only three of the 350
rows differ between the variants (`auto-login` PUT, `reset-password/...` PUT and
the timestamp inside `get-time`), which is itself part of the contract.

`Client(raise_request_exception=False)` is required: several routes answer HTTP
500 with Django's HTML error page instead of raising into the test harness, and
those 500s are part of the frozen behaviour (see `docs/api/shared.md` §4/§8).

This is the net prompts 05-07 (auth, backup, files refactors) must not break.
"""

import json
import re
from pathlib import Path

import pytest
from django.test import Client

MATRIX_PATH = Path(__file__).resolve().parent / "fixtures" / "shared_unauthenticated_matrix.json"
MATRIX = json.loads(MATRIX_PATH.read_text(encoding="utf-8"))

# backend/urls.py:21 mounts shared.urls under `api/`.
API_PREFIX = "api/"

# The junk body used by the capture. It parses as JSON, so the view runs and fails
# on its own missing keys - unlike the no-body variant, which DRF rejects up front.
JUNK_BODY = '{"junk": "junk"}'

# GET carries no body: Django's test client turns `data` into a query string, which
# is how the capture sent its junk on GET requests. A query string never reaches
# DRF's parser, so GET rows are variant-independent - pinned both ways anyway.
JUNK_QUERY = {"junk": "junk"}

# The "no-body" variant: a body DRF has no parser for. DRF only consults a
# parser when the body is non-empty, hence the single opaque byte.
OPAQUE_BODY = b"-"
OPAQUE_MEDIA_TYPE = "application/octet-stream"

VERBS = ("GET", "POST", "PUT", "PATCH", "DELETE")
VARIANTS = ("no-body", "json-junk")

# Stand-in values for the URL-embedded token flows, as used during the capture.
PROBE_ARGS = {
    "<uidb64>": "xxxxxxxx",
    "<token>": "1a-2b",
    "<str:path>": "x.png",
}

# TimeView answers with the current UTC timestamp, so its body cannot be pinned
# byte-for-byte; the status code and shape can.
TIME_PATTERN = re.compile(r'"time":"[^"]*"')
TIMESTAMP_ROUTES = {"get-time"}


def _ctype(content_type):
    """Strip parameters (`; charset=utf-8`) from both sides of the comparison."""
    return content_type.split(";")[0].strip()


def _row_id(row):
    return f"{row['route']}-{row['verb']}-{row['variant']}"


def _probe_path(pattern):
    """`activate/<uidb64>/<token>` -> `activate/xxxxxxxx/1a-2b`."""
    return re.sub(
        r"<[^>]+>",
        lambda match: PROBE_ARGS.get(match.group(0), "probe"),
        pattern,
    )


@pytest.mark.django_db
@pytest.mark.parametrize("row", MATRIX, ids=[_row_id(row) for row in MATRIX])
def test_unauthenticated_contract(row):
    """Same request as the capture: no cookies, one verb, one body variant."""
    client = Client(raise_request_exception=False)
    method = getattr(client, row["verb"].lower())
    url = "/" + API_PREFIX + row["route"]
    junk = row["variant"] == "json-junk"

    if row["verb"] == "GET":
        # No body on GET: the capture sent its junk as a query string.
        response = method(url, data=JUNK_QUERY) if junk else method(url)
    elif junk:
        response = method(url, data=JUNK_BODY, content_type="application/json")
    else:
        # The capture's "no-body" variant: a body whose media type DRF cannot
        # parse. DRF only consults a parser when the body is non-empty, so one
        # opaque byte is sent; what the contract records (HTTP 415
        # `Unsupported media type "application/octet-stream" in request.`) comes
        # from the media type, not from those bytes.
        response = method(url, data=OPAQUE_BODY, content_type=OPAQUE_MEDIA_TYPE)

    assert response.status_code == row["status"], (
        f"{row['route']} {row['verb']} ({row['variant']}): expected "
        f"{row['status']}, got {response.status_code}; captured body was "
        f"{row['body'][:120]!r}"
    )
    assert _ctype(response["Content-Type"]) == _ctype(row["ctype"]), (
        f"{row['route']} {row['verb']} content type drift: got "
        f"{response['Content-Type']!r}, captured {row['ctype']!r}"
    )

    if row["route"] in TIMESTAMP_ROUTES:
        # TimeView embeds the current clock: compare the shape, not the timestamp.
        assert TIME_PATTERN.sub('"time":"<now>"', response.content.decode()) == TIME_PATTERN.sub(
            '"time":"<now>"', row["body"]
        )
        if row["status"] == 200:
            assert set(json.loads(response.content)) == {"time"}, "get-time response keys are part of the contract"
    else:
        assert response.content.decode() == row["body"], (
            f"{row['route']} {row['verb']} ({row['variant']}) body drift"
        )


def test_matrix_covers_every_route_declared_in_shared_urls():
    """A new route in `shared/urls.py` must come with a contract row, not a free pass."""
    from shared.urls import urlpatterns

    patterns = [str(pattern.pattern) for pattern in urlpatterns]
    assert len(patterns) == 35, f"shared/urls.py declares {len(patterns)} routes"

    routes = {row["route"] for row in MATRIX}
    probes = {_probe_path(pattern) for pattern in patterns}

    missing = [probe for probe in probes if probe not in routes]
    assert not missing, f"no contract row for: {sorted(missing)}"

    extra = routes - probes
    assert not extra, f"contract rows for routes that no longer exist: {sorted(extra)}"


def test_matrix_covers_the_full_verb_cross_product():
    """Every route x every verb x both body variants; nothing was skipped."""
    routes = {row["route"] for row in MATRIX}

    for route in routes:
        for verb in VERBS:
            for variant in VARIANTS:
                hits = [
                    row
                    for row in MATRIX
                    if (row["route"], row["verb"], row["variant"]) == (route, verb, variant)
                ]
                assert len(hits) == 1, f"missing row for {route} {verb} {variant}"

    assert len(MATRIX) == len(routes) * len(VERBS) * len(VARIANTS) == 350


def test_unauthenticated_matrix_uses_no_credentials():
    """The capture never sent cookies, headers or an Authorization value."""
    for row in MATRIX:
        assert row["cookies"] == [], f"{_row_id(row)} sent cookies"
