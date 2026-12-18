"""Prompt 07 (Phase 3d) files suite — §1 the profile-picture read (S15/S5), extended by
§2 the write side, §3 serializer field exposure, §4 the `Globals` singleton and §5
`MessageView`. Each section below is headed by the measurements that motivated it.

Everything asserted here was measured against the code that shipped in v1.34
(`shared/tools.py:405-412`), which did::

    profile_dir = os.path.join(settings.MEDIA_ROOT, 'profile_pictures')
    joined_request_path = os.path.join(profile_dir, path)
    response = FileResponse(open(joined_request_path, 'rb'))

Measured answers of that code, with a valid session cookie and a MEDIA_ROOT that
holds `backups/int_bu_users.json` plus a symlink `profile_pictures/link.png` pointing
at it:

    `..` / `.` / `%2e%2e`      -> HTTP 500 HTML (uncaught IsADirectoryError)
    `x%00.png`                -> HTTP 500 (uncaught ValueError: embedded NUL byte)
    `..\\backups\\int_bu...`   -> HTTP 500, and so is `..%252f...`
    `link.png`                -> HTTP **200**, body = the internal user backup
    `svg-as-png.png`           -> HTTP 200 `image/png` for SVG bytes (type from name)
    `big.png` (2 Mb)           -> HTTP 200, no size cap, no Cache-Control
    `..%2fbackups%2f...`       -> HTTP 404 — by the URL matcher, not by the view

so the spelling that actually disclosed data was the one a containment check kills,
and the spellings the prompt lists were unhandled exceptions rather than refusals.

This file covers task 1 (§1) of prompts/07-sub-shared-files.md, and §2-§5 of the
same prompt extend it below — one section per task, each headed by what was measured
against the shipped code before that task ran. The frozen contract is untouched:
same paths, same verbs, the same 401 body and the same error envelopes; the only
deliberate contract-adjacent change is recorded in `docs/api/shared.md` §9 (the
route's authenticated 500-HTML on an unresolvable name is now the one 404).
"""

import io
import json
import os
import re
from pathlib import Path

import pytest
from django.conf import settings
from django.test import Client
from datetime import UTC

API = "/api/"
ROUTE = "files/profile_pictures/"

# `authentication_failed` in shared/views.py, byte-for-byte as the 350-row matrix
# captured it (tests/fixtures/shared_unauthenticated_matrix.json).
AUTH_FAILED_BODY = '{"detail":["Login credentials expired or not accepted! Please log out and in again!"]}'

# DRF's NotFound body: the ONE refusal every rejected name now shares.
REFUSAL_BODY = '{"detail":"Not found."}'

BACKUP_SENTINEL = b"SECRET-INTERNAL-BACKUP-PAYLOAD"


def png_bytes(fmt="PNG", size=(8, 8)):
    """A real image, written by Pillow, so the sniffers have a real header to read."""
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", size, "red").save(buffer, format=fmt)
    return buffer.getvalue()


def svg_bytes():
    return b"<?xml version='1.0'?><svg onload=\"alert(1)\"><circle r='9'/></svg>"


def html_bytes():
    return b"<html><script>alert(1)</script></html>"


def polyglot_png():
    """Valid PNG first, so the magic bytes say PNG, HTML appended after IEND."""
    return png_bytes() + b"<html><script>alert(1)</script></html>"


def cookie_header_for(user, **claim_overrides):
    """The access cookie, minted the way `LoginMixin.make_jwt` does — the same shape
    tests/test_shared_auth.py::cookie_header and tests/test_backup.py settled on."""
    import jwt
    from datetime import datetime, timedelta

    payload = {
        "id": str(user.id),
        "tag": user.name,
        "exp": (datetime.now(UTC) + timedelta(hours=8)).timestamp(),
        "stf": False,
        "spr": False,
        "res": False,
        "acc": 0,
    }
    payload.update(claim_overrides)
    return {"Cookie": f"{settings.HTTP_ONLY_COOKIE}=" + jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")}


def client_for(user, **claims):
    """A client carrying that user's cookie; `spr=True` for the superuser-only routes
    (§3/§4 need both halves, and `check_authentication_superuser` reads the claim, not
    the row - see `check_authentication_superuser`, which has its database read commented
    out)."""
    return Client(headers=cookie_header_for(user, **claims), raise_request_exception=False)


def anonymous_client():
    return Client(raise_request_exception=False)


def get(client, supplied):
    """One GET of one spelling of one supplied path segment."""
    return client.get(API + ROUTE + supplied)


def body_of(response):
    if response.streaming:
        return b"".join(response.streaming_content)
    return response.content


def picture_tree(tmp_path, settings):
    """A MEDIA_ROOT laid out the way the app lays it out, plus the target an escape
    wants to reach: `backups/` is where the internal user backup lives."""
    media = tmp_path / "media"
    (media / "profile_pictures").mkdir(parents=True)
    (media / "backups").mkdir(parents=True)
    settings.MEDIA_ROOT = media

    pictures = media / "profile_pictures"
    pictures.joinpath("boss-at-example-com.png").write_bytes(png_bytes())
    # A PNG under a `.jpg` name: the extension may not decide the content type.
    pictures.joinpath("jpeg-named-wrong.jpg").write_bytes(png_bytes())
    pictures.joinpath("svg-as-png.png").write_bytes(svg_bytes())
    pictures.joinpath("page.png").write_bytes(html_bytes())
    pictures.joinpath("polyglot.png").write_bytes(polyglot_png())
    pictures.joinpath("big.png").write_bytes(png_bytes(size=(1, 1)) + b"0" * (2 * 1024 * 1024))

    backup = media / "backups" / "int_bu_users.json"
    backup.write_bytes(BACKUP_SENTINEL)
    outside_picture = media / "backups" / "outside.png"
    outside_picture.write_bytes(png_bytes())

    # The single-segment escape that worked: a symlink inside the base whose name
    # needs no `..` and no slash at all.
    pictures.joinpath("link.png").symlink_to(backup)
    pictures.joinpath("direct.png").symlink_to(outside_picture)

    return media


@pytest.fixture
def media(tmp_path, settings):
    return picture_tree(tmp_path, settings)


@pytest.fixture
def user(db):
    from shared.models import User

    return User.objects.create(
        name="boss", email="boss@example.com", username="boss@example.com", password="unused", is_active=True
    )


@pytest.fixture
def helper(db, user):
    """The second account §3/§5 need: the non-superuser half of every ownership test."""
    from shared.models import User

    return User.objects.create(
        name="help", email="helper@example.com", username="helper@example.com", password="unused", is_active=True
    )


# Spellings that reach the view: the matcher lets a single segment through, so each
# one used to hit `open()` and answer 500 HTML.
VIEW_LEVEL_REFUSALS = [
    "..",
    ".",
    "%2e%2e",  # decoded to `..` before the view sees it
    "...",
    "x%00.png",  # decoded to an embedded NUL byte
    "..\\backups\\int_bu_users.json",
    "..%252fbackups%252fint_bu_users.json",
    "..;",
]

# Spellings the URL matcher already refused: `<str:path>` is `[^/]+`, and an encoded
# `/` decodes before the match. That is the route refusing them, not the view — they
# stay refused here, because the containment check has to hold even if the converter
# is ever widened to `<path:path>`.
MATCHER_REFUSALS = [
    "..%2f",
    "%2e%2e%2fbackups%2fint_bu_users.json",
    "....//backups/int_bu_users.json",
    "/etc/passwd",
    "%2Fetc%2Fpasswd",
    "a/b.png",
]


@pytest.mark.django_db
def test_the_route_authenticates_before_it_touches_the_filesystem(user, media):
    """§1.1, first line of the report: the route does authenticate —
    `check_authentication(request)` in a `try:` whose handler returns
    `authentication_failed(request)` (401 + the frozen body + cookie deletion).

    Order is what is under test: a hostile name with no cookie must be a 401, never
    a read and never the 500 the old `open()` produced for the same name."""
    for supplied in ("boss-at-example-com.png", "..", "link.png", "x%00.png"):
        response = get(anonymous_client(), supplied)
        assert response.status_code == 401, f"{supplied!r}: {response.status_code}"
        assert response.content.decode() == AUTH_FAILED_BODY, supplied


@pytest.mark.django_db
def test_traversal_spellings_that_reach_the_view_are_refused(user, media):
    """§1.2. Against the original code every one of these was HTTP 500 HTML —
    the uncaught `IsADirectoryError`, `FileNotFoundError` or NUL-byte `ValueError`.
    Each is now the single 404 refusal, and none of them discloses anything."""
    client = client_for(user)

    for supplied in VIEW_LEVEL_REFUSALS:
        response = get(client, supplied)
        body = body_of(response)
        assert response.status_code == 404, f"{supplied!r}: {response.status_code}"
        assert body.decode() == REFUSAL_BODY, f"{supplied!r}: {body[:120]!r}"
        assert BACKUP_SENTINEL not in body, supplied


@pytest.mark.django_db
@pytest.mark.parametrize("supplied", MATCHER_REFUSALS)
def test_encoded_slash_and_absolute_spellings_stay_refused(user, media, supplied):
    """The `%2f` spellings decode before the URL match, so `<str:path>` is what
    refused them — the route, not the view. They stay refused, and the containment
    check has to hold even if the converter is ever widened to `<path:path>`:
    the view must not be one regex away from `MEDIA_ROOT/backups/`."""
    response = get(client_for(user), supplied)
    body = body_of(response)
    assert response.status_code == 404, f"{supplied!r}: {response.status_code}"
    assert BACKUP_SENTINEL not in body, supplied


@pytest.mark.django_db
def test_a_symlink_inside_the_base_cannot_read_the_internal_backup(user, media):
    """S15 as measured: one segment, no `..`, no slash. The old join happily opened
    it and the response body was the internal user backup — a full user-table
    disclosure, which is exactly what §1 warns about. `realpath` containment is what
    closes it."""
    client = client_for(user)

    for supplied in ("link.png", "direct.png"):
        response = get(client, supplied)
        body = body_of(response)
        assert response.status_code == 404, f"{supplied!r}: {response.status_code}"
        assert body.decode() == REFUSAL_BODY, supplied
        assert BACKUP_SENTINEL not in body, supplied

    # A refusal is a refusal, not a delete: the operator's backup is still there.
    assert (media / "backups" / "int_bu_users.json").read_bytes() == BACKUP_SENTINEL


@pytest.mark.django_db
def test_the_content_type_comes_from_the_bytes_not_the_name(user, media):
    """§1.3. The old `FileResponse(open(...))` guessed the type from the filename,
    which answered `image/png` for SVG bytes and would have answered `image/jpeg`
    for this file. A PNG named `.jpg` is now `image/png`, byte for byte."""
    response = get(client_for(user), "jpeg-named-wrong.jpg")
    assert response.status_code == 200, body_of(response)[:200]
    assert response["Content-Type"] == "image/png", response["Content-Type"]
    served = (media / "profile_pictures" / "jpeg-named-wrong.jpg").read_bytes()
    assert body_of(response) == served


@pytest.mark.django_db
@pytest.mark.parametrize("supplied", ["svg-as-png.png", "page.png"])
def test_an_svg_or_html_upload_is_never_served_into_the_origin(user, media, supplied):
    """§1.3, second half. Measured before: HTTP 200, `image/png`, body
    `<svg onload='alert(1)'>...` — the bytes of a marked-up document out of a
    route the browser can be pointed at. Now the sniff refuses, so there is nothing
    for a browser to render or sniff."""
    response = get(client_for(user), supplied)
    body = body_of(response)
    assert response.status_code == 404, f"{supplied}: {response.status_code}"
    assert body.decode() == REFUSAL_BODY, supplied
    assert b"<svg" not in body and b"<script" not in body, supplied


@pytest.mark.django_db
def test_a_polyglot_png_is_served_as_png_and_cannot_be_re_typed(user, media):
    """A PNG header with HTML appended after IEND: the magic bytes are PNG, so it
    is served as PNG — pinned here so no later change can serve it as
    `text/html` or `image/svg+xml`, and `nosniff` is what stops a browser from
    re-typing the same bytes."""
    response = get(client_for(user), "polyglot.png")
    assert response.status_code == 200, body_of(response)[:200]
    assert response["Content-Type"] == "image/png", response["Content-Type"]
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Content-Disposition"].startswith("inline;"), response.headers


@pytest.mark.django_db
def test_a_served_picture_carries_the_headers_the_frontend_needs(user, media):
    """§1.4: `Cache-Control`, `Content-Disposition: inline` with a sanitised name,
    a content length, and `nosniff`. Inline is load-bearing — the Angular client
    puts this URL straight into an `<img>`."""
    response = get(client_for(user), "boss-at-example-com.png")
    assert response.status_code == 200, body_of(response)[:200]
    assert response["Content-Type"] == "image/png"
    assert response["Content-Disposition"] == 'inline; filename="boss-at-example-com.png"'
    assert response["Cache-Control"] == f"private, max-age={settings.PROFILE_PICTURE_CACHE_MAX_AGE}"
    assert response["X-Content-Type-Options"] == "nosniff"

    served = (media / "profile_pictures" / "boss-at-example-com.png").read_bytes()
    assert body_of(response) == served
    assert int(response["Content-Length"]) == len(served)


@pytest.mark.django_db
def test_an_oversized_file_is_not_served(user, media, settings):
    """§1.4: a byte cap. Measured before: a 2 Mb file was streamed with no cap and
    no `Cache-Control`. The cap answers the same 404 as every other refusal, so it
    cannot be used to learn that a big file exists; the reason goes to the log."""
    settings.PROFILE_PICTURE_MAX_SERVE_BYTES = 4096

    response = get(client_for(user), "big.png")
    assert response.status_code == 404, response.status_code
    assert body_of(response).decode() == REFUSAL_BODY


@pytest.mark.django_db
def test_no_refusal_shape_reveals_what_exists_outside_the_base(user, media, settings):
    """§1.1's non-disclosure requirement: the missing file inside the base, the
    symlink out of it, `..`, a NUL byte, a refused SVG and an oversized file are
    indistinguishable — one status, one body. (Before the fix these were a 200,
    a 500 HTML page and a FileNotFoundError traceback in the server log.)"""
    settings.PROFILE_PICTURE_MAX_SERVE_BYTES = 4096
    client = client_for(user)

    seen = set()
    for supplied in ("missing.png", "link.png", "..", "x%00.png", "svg-as-png.png", "big.png", "int_bu_users.json"):
        response = get(client, supplied)
        seen.add((response.status_code, body_of(response).decode()))

    assert seen == {(404, REFUSAL_BODY)}, sorted(seen)


@pytest.mark.django_db
def test_the_containment_helper_resolves_nothing_outside_the_base(media):
    """§1.2 at unit level, because the HTTP layer cannot always carry the byte a
    check has to reject: a NUL byte, an absolute path, a drive path, a UNC share,
    a separator, an empty name, the base itself."""
    from shared.utils import resolve_profile_picture_path

    for hostile in (
        "",
        ".",
        "..",
        "...",
        "/etc/passwd",
        "C:\\WINDOWS\\win.ini",
        "//server/share",
        "\\\\server\\share",
        "a/b.png",
        "..\\x",
        "x\x00.png",
        "missing.png",
        "link.png",
        "direct.png",
        "int_bu_users.json",
        "./x.png",
    ):
        assert resolve_profile_picture_path(hostile) is None, hostile

    good = resolve_profile_picture_path("boss-at-example-com.png")
    assert good == os.path.realpath(os.path.join(str(media / "profile_pictures"), "boss-at-example-com.png"))
    assert os.path.commonpath(
        [os.path.realpath(os.path.join(str(media / "profile_pictures"))), good]
    ) == os.path.realpath(os.path.join(str(media / "profile_pictures")))

    # The size cap and the content sniff, without the HTTP layer.
    from shared.utils import profile_picture_content_type

    assert profile_picture_content_type(good) == "image/png"
    assert profile_picture_content_type(str(media / "profile_pictures" / "svg-as-png.png")) is None
    assert profile_picture_content_type(str(media / "backups" / "int_bu_users.json")) is None


@pytest.mark.django_db
def test_the_route_is_still_mounted_and_still_get_only():
    """§1.5 was a proposal, not a change: the route, its path and its verb are
    frozen contract (`00-CONTEXT.md` §4), so removal of the route in favour of
    static `MEDIA_URL` serving or a signed URL is recorded in docs and left to the
    frontend team. Nothing may have drifted."""
    from django.urls import resolve

    from shared.tools import GetProfilePictureView

    match = resolve("/api/files/profile_pictures/x.png")
    assert match.kwargs == {"path": "x.png"}, match.kwargs
    assert getattr(match.func, "cls", None) is GetProfilePictureView

    verbs = [verb for verb in ("get", "put", "post", "patch", "delete") if hasattr(GetProfilePictureView, verb)]
    assert verbs == ["get"], verbs


def test_the_view_no_longer_joins_the_supplied_name_onto_media_root():
    """The §1.2 grep, as a test rather than as a promise: no `os.path.join` is left
    in `shared/tools.py`, and the one containment check that replaced it compares
    `realpath` results with `commonpath`."""
    import ast

    tools = Path("shared/tools.py").read_text(encoding="utf-8")
    tree = ast.parse(tools)
    joins = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and ast.unparse(node.func) == "os.path.join"]
    assert joins == [], [ast.unparse(node) for node in joins]

    utils = Path("shared/utils.py").read_text(encoding="utf-8")
    assert "os.path.realpath" in utils
    assert "os.path.commonpath([base, target]) != base" in utils


# ==================================================================================
# §2 — the write side: `PUT edit-profile-picture` (prompts/07 §2).
#
# Measured against the code before this phase (`shared/serializers.py:228-239`,
# `shared/tools.py:373-376`), with a correctly encoded multipart body:
#
#   `validate_profile_picture` was the whole enforcement:
#       if value.size > 64 * 1024: raise ValidationError("File size is too large! Max 64 kb!")
#       value.name = str(instance).replace('@','-at-') + '.' + value.name.rsplit('.', 1)[1]
#   so the extension - and only the extension - was client-controlled, and DRF's
#   `ImageField`, whose extension list is Pillow's *registered format* list
#   (`bmp, dib, gif, jfif, jpe, jpg, jpeg, pbm, pgm, ppm, pnm, pfm, png, apng, tif,
#   tiff, avif, avifs, blp, bufr, cur, pcx, dcx, dds, ps, eps, fit, fits, ...`),
#   was the only gate in front of MEDIA_ROOT.
#
#   accepted and stored verbatim: `x.ps` (PostScript), `x.eps`, `x.tif`, a PNG with
#   an appended `<html>` payload (113 bytes, tail intact), a JPEG with EXIF (699
#   bytes in, 699 bytes out, tag `0x0131 = 'Azura-ELN camera'` readable back);
#   refused by DRF rather than by this code: `evil.svg`, `page.html`, and a name
#   with no extension (its `File extension “” is not allowed` message);
#   the old file was deleted *before* `serializer.save()`, so a write that failed
#   left the user with an empty column and no picture;
#   `FILE_UPLOAD_MAX_MEMORY_SIZE` / `DATA_UPLOAD_MAX_MEMORY_SIZE` were absent from
#   every settings module, so Django's 2 621 440 default governed.
#
# One trap this section exists to pin: `Client.put(route, data={"profile_picture":
# <file>}, content_type=MULTIPART_CONTENT)` does **not** deliver a file for a PUT.
# Django parses a form body only for `POST` (`HttpRequest._load_post_and_files` hands
# back empty POST/FILES for any other verb) and the test client identity-checks the
# sentinel, so the dict is stringified into the body: measured a 67-byte body,
# `request.data == {}`, HTTP **200**, nothing written - a test written that way
# passes vacuously. Every upload below is encoded with `encode_multipart` and handed
# over as bytes (219 bytes for the same picture, and the file then arrives as an
# `InMemoryUploadedFile`).
# ==================================================================================

UPLOAD_ROUTE = "edit-profile-picture"

# The frozen error envelope of this route (docs/api/shared.md §3): `500 str(str(
# serializer.errors))` - a JSON body whose `detail` is the repr of the serializer's
# errors dict. The frontend parses that string, so a refusal may change its wording
# but never its shape.
EXIF_MARKER = b"Azura-ELN camera"
GENERATED_NAME = "boss-at-example.com.png"


def upload(client, name, payload, content_type="image/png"):
    """One multipart PUT of one upload, encoded the only way that delivers it."""
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.test.client import BOUNDARY, MULTIPART_CONTENT, encode_multipart

    body = encode_multipart(BOUNDARY, {"profile_picture": SimpleUploadedFile(name, payload, content_type)})
    return client.put(API + UPLOAD_ROUTE, data=body, content_type=MULTIPART_CONTENT)


def media_tree(media):
    """Every path under MEDIA_ROOT, relative - the shape a write must not change."""
    return sorted(str(path.relative_to(media)) for path in Path(media).rglob("*"))


def detail_of(response):
    return json.loads(response.content.decode())["detail"]


@pytest.fixture
def upload_media(tmp_path, settings):
    """A clean MEDIA_ROOT for a write test: empty `profile_pictures/`, and the
    internal backup that a hostile name would want to reach."""
    media = tmp_path / "media"
    (media / "profile_pictures").mkdir(parents=True)
    (media / "backups").mkdir(parents=True)
    (media / "backups" / "int_bu_users.json").write_bytes(BACKUP_SENTINEL)
    settings.MEDIA_ROOT = media
    return media


def jpeg_with_exif():
    """A real JPEG whose metadata says which camera made it and where it was taken."""
    from PIL import Image

    buffer = io.BytesIO()
    image = Image.new("RGB", (16, 16), "blue")
    exif = image.getexif()
    exif[0x0112] = 1  # Orientation
    exif[0x0132] = "2026:12:10 07:00:00"  # DateTime
    exif[0x0131] = "Azura-ELN camera"  # Make - the marker the tests hunt for
    gps = exif.get_ifd(0x8801)
    gps[0x0002] = "N"  # GPSLatitudeRef
    gps[0x0001] = (51.0, 0.0, 0.0)  # GPSLatitude
    gps[0x0006] = "W"
    image.save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


def noise_png(size=(160, 160)):
    """A picture that cannot compress, so the byte cap is tested on real bytes."""
    from PIL import Image

    buffer = io.BytesIO()
    Image.frombytes("RGB", size, os.urandom(size[0] * size[1] * 3)).save(buffer, format="PNG")
    return buffer.getvalue()


def solid_png(size=(4000, 4000)):
    """A decompression bomb: tiny on disk, huge in memory."""
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("L", size, 1).save(buffer, format="PNG")
    return buffer.getvalue()


def ps_bytes():
    """PostScript: inside DRF's extension list, and able to run code downstream."""
    return b"%!PS-Adobe-3.0\n%%BoundingBox: 0 0 10 10\n0.5 0.5 moveto 9 9 lineto stroke\n%%EOF\n"


def eps_bytes():
    return b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\n(/evil-run { (exec) 12 eval } def)\n%%EOF\n"


def tiff_bytes():
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buffer, format="TIFF")
    return buffer.getvalue()


def stored(media, name=GENERATED_NAME):
    """The bytes of the stored picture, or `None` when nothing was written."""
    path = Path(media) / "profile_pictures" / name
    return path.read_bytes() if path.exists() else None


@pytest.mark.django_db
def test_an_upload_lands_under_the_name_this_code_generated(user, upload_media):
    """§2.5: the stored name is generated by this code, never taken from the client.

    The base part of that name was already email-derived before this phase; what
    §2 adds is that the *extension* is the one the sniffed format earns, so a JPEG
    uploaded as `x.PNG` is stored as `.jpg` and a picture whose client name carries
    `../` still lands on one deterministic file inside `profile_pictures/`.
    """
    before = media_tree(upload_media)
    response = upload(client_for(user), "my photo.png", png_bytes())
    user.refresh_from_db()

    assert response.status_code == 200, response.content[:300]
    assert response.headers.get("Content-Type") is None, "the frozen body is empty"
    assert user.profile_picture.name == f"profile_pictures/{GENERATED_NAME}", user.profile_picture.name
    assert [p.name for p in Path(upload_media / "profile_pictures").iterdir()] == [GENERATED_NAME]
    # Nothing anywhere else under MEDIA_ROOT appeared - `backups/` is untouched.
    assert media_tree(upload_media) == sorted([*before, f"profile_pictures/{GENERATED_NAME}"]), media_tree(upload_media)

    # The client's own name is nowhere in the tree, and the bytes are a real image
    # that §1's read route can serve back as `image/png`.
    assert "my photo" not in " ".join(media_tree(upload_media))
    assert stored(upload_media) is not None
    served = get(client_for(user), GENERATED_NAME)
    assert served.status_code == 200, served.content[:200]
    assert served.headers["Content-Type"] == "image/png"


@pytest.mark.django_db
def test_the_client_extension_never_decides_the_stored_name(user, upload_media):
    """Measured before: `x.PNG` stored a PNG under a `.PNG` name and `x.jpe` kept
    `.jpe`, because the extension came from `value.name.rsplit('.', 1)[1]`. Now the
    sniffed format decides it, from `PROFILE_PICTURE_UPLOAD_EXTENSIONS`."""
    cases = [
        ("photo.PNG", png_bytes(), "boss-at-example.com.png"),  # PNG bytes
        ("x.jpe", jpeg_with_exif(), "boss-at-example.com.jpg"),  # JPEG bytes
        ("photo.bmp", png_bytes(), "boss-at-example.com.png"),
    ]  # PNG bytes, `.bmp` name
    for client_name, payload, expected in cases:
        response = upload(client_for(user), client_name, payload)
        user.refresh_from_db()
        assert response.status_code == 200, (client_name, response.content[:300])
        names = [p.name for p in Path(upload_media / "profile_pictures").iterdir()]
        assert names == [expected], (client_name, names)
        assert user.profile_picture.name == f"profile_pictures/{expected}", client_name

    # A name with no extension at all: DRF's own `ImageField` gate refuses it, and
    # that refusal already used to happen - the point here is that the wording
    # stayed inside the same 500 envelope and that no new file appeared.
    before = sorted(p.name for p in Path(upload_media / "profile_pictures").iterdir())
    response = upload(client_for(user), "noextension", png_bytes())
    user.refresh_from_db()
    assert response.status_code == 500, response.content[:300]
    assert "is not allowed" in detail_of(response), detail_of(response)
    assert user.profile_picture.name == "profile_pictures/boss-at-example.com.png", user.profile_picture.name
    assert sorted(p.name for p in Path(upload_media / "profile_pictures").iterdir()) == before


@pytest.mark.django_db
@pytest.mark.parametrize(
    "client_name,payload",
    [
        ("x.ps", ps_bytes()),  # PostScript: accepted and stored before
        ("x.eps", eps_bytes()),  # EPS with an `exec` payload: same
        ("x.tif", tiff_bytes()),  # TIFF: decoded by Pillow, not displayable
        ("x.TIF", tiff_bytes()),  # and the extension was the client's
        ("evil.svg", svg_bytes()),  # refused before, but by DRF
        ("page.html", html_bytes()),  # refused before, but by DRF
        ("svg-as-png.png", svg_bytes()),  # refused before, but by DRF
    ],
)
def test_a_format_the_browser_cannot_display_is_refused(user, upload_media, client_name, payload):
    """§2.2's MIME allow-list, decided on the bytes rather than on the name.

    Measured before: `x.ps`, `x.eps` and `x.tif` were accepted and written into
    `profile_pictures/` - DRF's `ImageField` admits every extension Pillow has a
    decoder for, and the serializer then used the client's extension verbatim. The
    format is now sniffed and must be one of `PROFILE_PICTURE_UPLOAD_EXTENSIONS`,
    which is the same key set §1 refuses to serve (`PROFILE_PICTURE_MIME_TYPES`),
    so the upload side and the serving side agree for the first time.

    The refusal is the frozen envelope of this route: HTTP 500 whose `detail` is
    `str(serializer.errors)` - unchanged in shape, new in wording.
    """
    response = upload(client_for(user), client_name, payload)
    user.refresh_from_db()
    backup = Path(upload_media) / "backups" / "int_bu_users.json"

    assert response.status_code == 500, response.content[:200]
    message = detail_of(response)
    assert ("Upload a valid image" in message) or ("Only a BMP, GIF, JPEG, PNG or WEBP picture" in message), message
    assert user.profile_picture.name in (None, ""), (client_name, user.profile_picture.name)
    assert [p.name for p in Path(upload_media / "profile_pictures").iterdir()] == []
    assert backup.read_bytes() == BACKUP_SENTINEL, "an upload may not touch the internal backup"


@pytest.mark.django_db
def test_an_oversized_upload_is_refused_with_the_frozen_wording_and_the_settings_cap(user, upload_media):
    """§2.1's hard size cap: the wording the frontend parses is kept, and the cap is
    a setting instead of the measured literal `64 * 1024`.

    The fixture cannot compress - a solid-colour PNG of the same size would pass
    the check at a fraction of the bytes - which is why `noise_png` feeds random
    pixels to Pillow.
    """
    payload = noise_png()
    assert len(payload) > 64 * 1024, len(payload)

    response = upload(client_for(user), "noise.png", payload)
    user.refresh_from_db()
    assert response.status_code == 500, response.content[:300]
    assert "File size is too large! Max 64 kb!" in detail_of(response), detail_of(response)
    assert user.profile_picture.name in (None, "")
    assert [p.name for p in Path(upload_media / "profile_pictures").iterdir()] == []

    # The same bytes under a smaller cap answer with the new number, which is what
    # proves the cap is read from settings rather than from a literal; under a
    # bigger cap they are accepted, and the file written is itself capped.
    settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES = 2 * 1024
    assert "Max 2 kb!" in detail_of(upload(client_for(user), "noise.png", payload))
    settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES = 20 * 1024 * 1024
    assert upload(client_for(user), "noise.png", payload).status_code == 200
    user.refresh_from_db()
    written = Path(upload_media / "profile_pictures" / GENERATED_NAME)
    assert written.stat().st_size <= settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES, (
        "the re-encoded bytes are capped too, not only the upload"
    )


@pytest.mark.django_db
def test_the_written_picture_carries_no_exif_and_no_trailing_payload(user, upload_media):
    """§2.3: the picture that is written is the one Pillow re-encoded, which is what
    strips the EXIF that can carry GPS and what defeats a polyglot.

    Measured before, with these same fixtures: the stored JPEG was the upload
    byte for byte (699 in, 699 out) and `0x0131 = 'Azura-ELN camera'` read back
    out of MEDIA_ROOT; the PNG-with-`<html>` upload was stored at 113 bytes with
    `<html` still inside it. Each assertion first proves the payload is really
    present in what was uploaded, so the test cannot pass on a bad fixture.

    The polyglot is *sanitised* rather than refused: its header is a genuine PNG,
    so refusing it would mean refusing real pictures, and after the re-encode the
    appended document is simply gone - which is a strictly smaller artefact than
    the one §1 chose to serve (`image/png` + `nosniff`, pinned in §1's tests).
    """
    from PIL import Image

    jpeg = jpeg_with_exif()
    assert EXIF_MARKER in jpeg, "the fixture must carry the marker for the test to mean anything"
    assert upload(client_for(user), "photo.jpg", jpeg, "image/jpeg").status_code == 200
    user.refresh_from_db()

    written = Path(upload_media / "profile_pictures" / "boss-at-example.com.jpg")
    assert written.name == "boss-at-example.com.jpg", "the sniffed format chose the extension"
    stored_bytes = written.read_bytes()
    assert EXIF_MARKER not in stored_bytes, "metadata travelled into MEDIA_ROOT before"
    assert stored_bytes != jpeg, "the picture is re-serialised, not copied"
    exif = Image.open(io.BytesIO(stored_bytes)).getexif()
    for tag in (0x0131, 0x0112, 0x0132, 0x8801):
        assert tag not in exif, hex(tag)
    assert not dict(exif), f"a re-encoded picture carries no EXIF at all: {dict(exif)}"
    assert Image.open(io.BytesIO(stored_bytes)).format == "JPEG"

    polyglot = polyglot_png()
    assert b"<html" in polyglot[-100:], "the fixture must carry the payload"
    assert upload(client_for(user), "polyglot.png", polyglot).status_code == 200
    user.refresh_from_db()

    # The format change moved the name once, and the file it replaced went with it:
    # exactly one picture per user at every point of the sequence.
    written = Path(upload_media / "profile_pictures" / GENERATED_NAME)
    assert [p.name for p in Path(upload_media / "profile_pictures").iterdir()] == [GENERATED_NAME]
    stored_bytes = written.read_bytes()
    assert b"<html" not in stored_bytes and b"alert" not in stored_bytes, stored_bytes[-120:]
    assert len(stored_bytes) < len(polyglot)
    with Image.open(io.BytesIO(stored_bytes)) as image:
        assert image.format == "PNG"
        image.load()


@pytest.mark.django_db(transaction=True)
def test_a_write_that_fails_leaves_the_previous_picture_intact(user, upload_media, monkeypatch):
    """§2.5's ordering rule: the previous file is deleted only after the new one saves.

    Measured before, `shared/tools.py` read::

        if serializer.is_valid():
            user.profile_picture.delete()      # the picture is gone from here on
            serializer.save()

    i.e. the delete-before-save class prompts/06 §3.1 fixed for backups. Any failure
    inside the save - a full disk, a quota, a storage error - left the user with an
    empty column and no file, and the response told them nothing about it: the error
    escaped DRF's dispatch, so the client got Django's HTML 500 (a DEBUG deployment
    would have put the traceback in the body).

    The storage layer is made to fail the way it fails in production, by raising from
    `FileSystemStorage._save`. The route now answers its own 500 envelope with a
    generic detail and the reason goes to the `azura` logger, and what must not change
    is the state: the previous file and the column that points at it.

    `transaction=True` because this test's subject is a *failed* write: the plain
    `django_db` block would keep the aborted test-level transaction open and Django
    would refuse the follow-up query, which is the harness, not the app.
    """
    from django.core.files.storage import FileSystemStorage

    assert upload(client_for(user), "first.png", png_bytes(size=(7, 7))).status_code == 200
    user.refresh_from_db()

    first_bytes = (Path(upload_media) / "profile_pictures" / GENERATED_NAME).read_bytes()
    first_name = user.profile_picture.name
    assert first_name == f"profile_pictures/{GENERATED_NAME}"

    def boom(self, name, content):
        raise OSError("disk full")

    monkeypatch.setattr(FileSystemStorage, "_save", boom)
    response = upload(client_for(user), "second.png", png_bytes(size=(9, 9)))
    user.refresh_from_db()

    assert response.status_code == 500, response.content[:200]
    assert detail_of(response) == "The picture could not be saved!", detail_of(response)
    assert b"disk full" not in response.content, "an internal error string in the body"
    assert b"Traceback" not in response.content
    assert b"boss-at-example" not in response.content, "no path detail in the body"

    # The state a replacement failure must never damage.
    assert user.profile_picture.name == first_name, user.profile_picture.name
    assert (Path(upload_media) / "profile_pictures" / GENERATED_NAME).read_bytes() == first_bytes
    assert [p.name for p in Path(upload_media / "profile_pictures").iterdir()] == [GENERATED_NAME]
    assert (Path(upload_media) / "backups" / "int_bu_users.json").read_bytes() == BACKUP_SENTINEL

    monkeypatch.undo()
    served = get(client_for(user), GENERATED_NAME)
    assert served.status_code == 200, served.content[:200]
    assert body_of(served) == first_bytes


@pytest.mark.django_db
def test_a_re_upload_leaves_one_picture_and_one_name(user, upload_media):
    """§2.5's replacement, seen from the filesystem: no orphan churn, no suffix names.

    Measured: a second upload while the first file still occupied the deterministic
    name made Django's `get_available_name` invent
    `boss-at-example_jUY28BD.com.png`, so every replacement moved the frontend's
    picture URL and left - or removed - a second file. `finalize_profile_picture_write`
    promotes the new bytes into the deterministic slot with `os.replace` once they
    are on disk, so the URL is stable and exactly one file per user exists throughout.
    """
    for name, payload, extension in (
        ("one.png", png_bytes(size=(5, 5)), ".png"),
        ("two.PNG", png_bytes(size=(6, 6)), ".png"),
        ("three.jpg", jpeg_with_exif(), ".jpg"),
        ("four.png", png_bytes(size=(8, 8)), ".png"),
    ):
        response = upload(client_for(user), name, payload)
        assert response.status_code == 200, (name, response.content[:200])
        user.refresh_from_db()

        # The client's own base name is irrelevant, and the extension is the sniffed
        # format's: `.PNG` client bytes stay `.png`, and the one JPEG in the sequence
        # is the one time the name moves - and the file it replaced is deleted with it.
        expected = f"boss-at-example.com{extension}"
        assert user.profile_picture.name == f"profile_pictures/{expected}", (name, expected)
        pictures = sorted(p.name for p in Path(upload_media / "profile_pictures").iterdir())
        assert pictures == [expected], (name, pictures)

    # No `_<random>` suffix (Django's `get_available_name` invention,
    # `get_random_string(7)`) ever appeared, and nothing outside
    # `profile_pictures/` was touched by four replacements.
    assert [p for p in media_tree(upload_media) if re.search(r"_[A-Za-z0-9]{7}\.", p)] == [], media_tree(upload_media)


# `str(user)` is the email, and `EmailField`'s validator admits a quoted local part
# carrying dots, slashes and quotes - so the value the old serializer used as a
# filename (`str(instance).replace('@','-at-')`) could start with a path into
# `backups`. Measured 2026-12-10: the email `"../backups/x"@example.com` produced
# the stored name `profile_pictures/x-at-example.com.png` (Django's storage collapsed
# the path), `"a/b"@example.com` produced `profile_pictures/b-at-example.com.png`,
# and the outcome was an unguessable name rather than a provably contained one.
HOSTILE_EMAILS = [
    ('"../backups/x"@example.com', "h001"),
    ('"a/b"@example.com', "h002"),
    ('"..@evil".example.com', "h003"),
    ('"x y"@example.com', "h004"),
    ("q" * 120 + "@example.com", "h005"),
]


@pytest.mark.django_db
@pytest.mark.parametrize("email,user_name", HOSTILE_EMAILS)
def test_a_hostile_email_cannot_steer_the_stored_name(upload_media, email, user_name):
    """§2.5's containment rule, on the only part of the name that is user state.

    The email is the *name source* by convention (it is what makes a picture
    addressable in a single-user install), so §2 does not stop using it: it makes
    the derived name a value that cannot carry a separator, a dot-only name, an
    absolute path or a length that makes Django invent a suffix.
    """
    from shared.models import User

    user = User.objects.create(name=user_name, email=email, username=email, password="unused", is_active=True)
    response = upload(client_for(user), "../../escape.png", png_bytes())
    user.refresh_from_db()
    assert response.status_code == 200, (email, response.content[:300])

    name = user.profile_picture.name
    assert re.fullmatch(r"profile_pictures/[A-Za-z0-9._-]{1,90}\.png", name), (email, name)
    assert len(name) <= 100, (email, name)  # the ImageField column
    assert name.split("/", 1)[1] == name.split("/", 1)[1].strip(".")

    pictures = sorted(p.name for p in Path(upload_media / "profile_pictures").iterdir())
    assert pictures == [name.split("/")[-1]], (email, pictures)
    assert (Path(upload_media) / "backups" / "int_bu_users.json").read_bytes() == BACKUP_SENTINEL
    assert not (Path(upload_media) / "escape.png").exists()

    # The name is one clean segment: §1's read route serves it back as a PNG.
    served = get(client_for(user), name.split("/")[-1])
    assert served.status_code == 200, (email, served.content[:200])
    assert served.headers["Content-Type"] == "image/png"


@pytest.mark.django_db
def test_no_client_filename_reaches_a_path(user, upload_media):
    """§2.5 again, from the other side: every hostile *client* name collapses onto
    the one generated name, and nothing appears outside `profile_pictures/`.

    Django's multipart parser already strips directory components
    (`MultiPartParser.sanitize_file_name`), and DRF's `ImageField` then gates the
    extension; neither of those is what is asserted here. What is asserted is that
    the code writing the file never consults that name at all, so the parser's
    sanitisation is not load-bearing: the tree after each PUT is the tree before it
    plus one file with the generated name.
    """
    for client_name in (
        "../../../../escape.png",
        "a/b/c.png",
        "..%2e%2e.png",
        "...png.png",
        "x.png.png",
        "boss-at-example.com.svg.png",
        "..\\..\\x.png",
        "C:\\x.png",
        ".png.png",
        "x.PNG",
    ):
        response = upload(client_for(user), client_name, png_bytes())
        assert response.status_code == 200, (client_name, response.content[:300])
        user.refresh_from_db()
        assert user.profile_picture.name == f"profile_pictures/{GENERATED_NAME}", client_name
        assert media_tree(upload_media) == [
            "backups",
            "backups/int_bu_users.json",
            "profile_pictures",
            f"profile_pictures/{GENERATED_NAME}",
        ], client_name
        assert (Path(upload_media) / "backups" / "int_bu_users.json").read_bytes() == BACKUP_SENTINEL
        assert response.status_code == 200, (client_name, response.content[:300])
        user.refresh_from_db()
        assert user.profile_picture.name == f"profile_pictures/{GENERATED_NAME}", client_name
        assert media_tree(upload_media) == [
            "backups",
            "backups/int_bu_users.json",
            "profile_pictures",
            f"profile_pictures/{GENERATED_NAME}",
        ], client_name
        assert (Path(upload_media) / "backups" / "int_bu_users.json").read_bytes() == BACKUP_SENTINEL
    assert media_tree(upload_media) == [
        "backups",
        "backups/int_bu_users.json",
        "profile_pictures",
        "profile_pictures/boss-at-example.com.png",
    ]


def test_the_upload_path_never_builds_a_path_from_the_client():
    """§2's grep, as a test: no path in `shared` is built from a request body, and
    the picture validator does not consult the upload's filename at all.

    The §2 audit asked for `os.path.join(..., request.data[...])` and for an upload
    `.name` reaching a path. Before this phase there was no `os.path.join` in the
    upload path either - the danger there was the second half of the old validator,
    which assigned `value.name` from the email plus the client's extension and left
    Django to write that name, so the grep alone did not describe it. Both are pinned
    now: the write goes through `profile_picture_upload_name`, whose output is
    restricted to `[A-Za-z0-9._-]`, and through `default_storage`, which validates
    the name it is handed.
    """
    import ast

    for module in ("shared/tools.py", "shared/serializers.py", "shared/utils.py"):
        tree = ast.parse(Path(module).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and ast.unparse(node.func).endswith("path.join"):
                rendered = ast.unparse(node)
                assert "request.data" not in rendered, (module, rendered)
                assert "value.name" not in rendered, (module, rendered)

    validator = [
        node
        for node in ast.walk(ast.parse(Path("shared/serializers.py").read_text(encoding="utf-8")))
        if isinstance(node, ast.FunctionDef) and node.name == "validate_profile_picture"
    ]
    assert len(validator) == 1, len(validator)
    # The docstring records the old code, so it is skipped: what must not read a
    # client filename is the executable part of the validator.
    body = ast.unparse(ast.Module(body=validator[0].body[1:], type_ignores=[]))

    assert "value.name" not in body, "the client filename is not read for the stored name"
    assert "rsplit" not in body, "the client extension is not parsed any more"
    assert "os.path.join" not in body
    assert "profile_picture_upload_name" in body and "reencode_profile_picture" in body
    assert "settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES" in body, "the cap is a setting"

    utils = Path("shared/utils.py").read_text(encoding="utf-8")
    assert 're.sub(r"[^A-Za-z0-9._-]", "_", stem)' in utils, "the stored name is scrubbed"
    assert "os.replace(new_path, old_path)" in utils, "the replacement is one atomic rename"
    assert "default_storage.path(new_name)" in utils, "the storage validates the name it writes"


def test_the_upload_route_keeps_the_frozen_contract_shapes(user, upload_media):
    """Everything §2 hardened must still arrive in the shapes the 350-row matrix
    and `docs/api/shared.md` §3 pinned: 401 with the auth body, 405 for the other
    verbs, and `500 str(str(serializer.errors))` for every refusal.

    The prompt's "a JSON body carrying a storage path instead of an upload" case is
    asserted for four spellings, one of them pointing at a real picture and one at
    the internal backup: DRF rejects it before any field code runs, which is why
    the §2 audit found no read of an arbitrary storage path in `shared` - the only
    file opened there is `FieldFile.open()` on the row's own name.
    """
    response = upload(anonymous_client(), "x.png", png_bytes())
    assert response.status_code == 401, response.content[:200]
    assert response.content.decode() == AUTH_FAILED_BODY

    for verb in ("get", "post", "patch", "delete"):
        refused = getattr(client_for(user), verb)(API + UPLOAD_ROUTE)
        assert refused.status_code == 405, (verb, refused.content[:200])

    for supplied in (
        "backups/int_bu_users.json",
        "../backups/int_bu_users.json",
        "profile_pictures/boss-at-example.com.png",
        "/etc/passwd",
    ):
        refused = client_for(user).put(
            API + UPLOAD_ROUTE, data=json.dumps({"profile_picture": supplied}), content_type="application/json"
        )
        assert refused.status_code == 500, (supplied, refused.content[:200])
        assert "not a file" in detail_of(refused), (supplied, detail_of(refused))
        assert (Path(upload_media) / "backups" / "int_bu_users.json").read_bytes() == BACKUP_SENTINEL
        assert list(Path(upload_media / "profile_pictures").iterdir()) == []

    # An empty body is a silent no-op 200 today: the route's success body is `{}`
    # and the matrix holds no 400 shape for it, so turning it into a refusal is a
    # contract change. Recorded as a proposal in docs/api/shared.md, not done here.
    no_op = client_for(user).put(API + UPLOAD_ROUTE, data=b"{}", content_type="application/json")
    assert no_op.status_code == 200, no_op.content[:200]
    user.refresh_from_db()
    assert user.profile_picture.name in (None, ""), user.profile_picture.name
    assert list(Path(upload_media / "profile_pictures").iterdir()) == []


def test_the_re_encode_helper_carries_the_allow_list_the_browser_needs():
    """The helper behind the write, without the HTTP layer, so the allow-list, the
    pixel budget and the byte cap are each pinned on their own.

    `png_bytes` takes the format to write in, which is how the GIF/WEBP/BMP cases
    are built; the TIFF/PS/EPS cases are the ones DRF used to wave through.
    """
    from shared.utils import PROFILE_PICTURE_MIME_TYPES, PROFILE_PICTURE_UPLOAD_EXTENSIONS, reencode_profile_picture

    accepted = {
        "PNG": png_bytes(),
        "GIF": png_bytes(fmt="GIF"),
        "WEBP": png_bytes(fmt="WEBP"),
        "BMP": png_bytes(fmt="BMP"),
        "JPEG": jpeg_with_exif(),
    }
    for fmt, extension in PROFILE_PICTURE_UPLOAD_EXTENSIONS.items():
        out = reencode_profile_picture(accepted[fmt])
        assert out is not None, fmt
        data, written_extension, mime = out
        assert written_extension == extension, fmt
        assert mime == PROFILE_PICTURE_MIME_TYPES[fmt], fmt
        assert len(data) <= settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES

    refused = [
        ps_bytes(),
        eps_bytes(),
        tiff_bytes(),
        svg_bytes(),
        html_bytes(),
        b"",
        b"not an image at all",
        b"GIF89a\x00\x00\x00\x00\x00\x00",
        polyglot_png()[:12],
    ]
    for payload in refused:
        assert reencode_profile_picture(payload) is None, payload[:24]
    assert reencode_profile_picture(None) is None

    # The byte cap alone does not bound the decoder: this PNG is under 64 kb and
    # is 16 million pixels. Measured, `Image.MAX_IMAGE_PIXELS` (89 478 485) would
    # only have warned about it.
    bomb = solid_png()
    assert len(bomb) < settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES, len(bomb)
    assert reencode_profile_picture(bomb) is None, "16 Mb of pixels must be refused"

    settings.PROFILE_PICTURE_MAX_IMAGE_PIXELS = 20 * 1000 * 1000
    assert reencode_profile_picture(bomb) is not None, "the budget is a setting, not a literal"


def test_the_picture_caps_are_ordered_the_way_the_upload_path_needs():
    """The invariants the two profile-picture settings must keep in the same
    deployment: a picture the upload path accepts must still be servable, and both
    request-body ceilings Django used to supply from its own defaults are set."""
    assert settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES > 0
    assert settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES <= settings.PROFILE_PICTURE_MAX_SERVE_BYTES, (
        "a picture that uploads but cannot be served is a silent data loss"
    )
    assert settings.PROFILE_PICTURE_MAX_IMAGE_PIXELS > 0
    assert settings.FILE_UPLOAD_MAX_MEMORY_SIZE > 0
    assert settings.DATA_UPLOAD_MAX_MEMORY_SIZE > 0
    assert settings.FILE_UPLOAD_MAX_MEMORY_SIZE <= settings.DATA_UPLOAD_MAX_MEMORY_SIZE


# ==================================================================================
# §3 — serializer field exposure (prompts/07 §3): *verify, do not assume*.
#
# Every key set below is measured against the serializer the route actually uses,
# which is the whole point of the task: `shared/serializers.py` has six `User`
# serializers and only two of them carry `write_only`, so "the override is there"
# is only meaningful per route. Measured key sets (2026-12-10):
#
#   get-profiles         14 keys — no `password`, no `otp_base32`, no `openid`
#   get-active-profiles   5 keys
#   user_profile          9 keys (incl. `runsheet_access`, `is_superuser`)
#   get-messages          6 keys (incl. `to_user_id`, the recipient's UUID)
#   get-globals           6 keys + `time` — `ical_password` absent
#   UserBackupSerializer  22 keys — **carries `otp_base32`, `password`, `openid`,
#                         `openid_2fa`, `groups`, `user_permissions`**
#
# The last row is the prompt's hypothesis, and it is *literally* true: `UserBackupSerializer`
# is a different class, declared with `fields = '__all__'` and no `extra_kwargs`
# (`shared/serializers.py:185`), while the `write_only` markers sit at
# `shared/serializers.py:32` and `:44` inside `UserSerializer.Meta`. What the
# hypothesis gets wrong is the channel: no route serialises `UserBackupSerializer`
# to a client (it is reached only from `shared/services.py:36` -> `shared/backup.py:516`),
# so no HTTP response leaks the TOTP seeds; the seeds sit in the *backup files*
# instead, which is deliberate — a restore must be able to re-import them, or every
# user's 2FA enrolment dies with the database that held it.
# ==================================================================================

USER_SECRETS = ("password", "otp_base32", "openid", "openid_2fa")

# The two write paths the contract matrix left unmeasured (`edit-profile`'s success
# body, §6 row 212, and `send-message`'s list) are measured by the §3 tests below.
WRITE_ROUTES = (
    "edit-profile",
    "edit-globals",
    "send-message",
    "delete-message",
    "edit-profile-picture",
    "delete-profile-picture",
)


def json_of(response):
    body = response.content
    if not body:  # `Response(status=…)` with no data: the empty body
        return {}  # `get-globals` on a missing row answers exactly this
    return json.loads(body.decode())


def all_keys(payload):
    """Every key that appears anywhere in a decoded response body."""
    found = set()
    stack = [payload]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            for key, value in current.items():
                found.add(key)
                stack.append(value)
        elif isinstance(current, list):
            stack.extend(current)
    return found


@pytest.fixture
def profile_rows(db, user, helper):
    """Two users and the `Globals` row, set up the way the app sets them up.

    `is_superuser` is set on the row *and* mirrored in the `spr` claim by
    `cookie_for`, which is what `check_authentication_superuser` reads; the two
    `otp_base32` values are §3's bait (a seed that must never appear in a response) and
    the `ical_password` in `Globals` is §4's.
    """
    from shared.models import Globals

    Globals.objects.filter(pk=1).update(
        enforce_2fa=True, ical_password="feed-secret", fileserver_path=r"..\srv\shares\private"
    )
    user.is_superuser, user.is_staff, user.is_active = True, True, True
    user.otp_base32 = "BOSSSEEDBOSSSEEDBOSS"
    user.save()
    helper.is_superuser, helper.is_staff, helper.is_active = False, False, True
    helper.otp_base32 = "HELPERSEEDHELPERSEED"
    helper.save()
    return {"boss": user, "helper": helper}


def put_json(client, route, payload):
    """A PUT whose body really is JSON.

    The trap §2 recorded for uploads has a sibling for JSON routes: `Client.put(url,
    data=<dict>)` form-encodes (or, for a non-dict body, stringifies) into a body DRF
    reports as `application/octet-stream`, and the view answers **415
    `Unsupported media type "application/octet-stream" in request.`** before its
    handler runs — measured for `edit-globals`, `edit-profile` and every
    `delete-message` cell of the temporary probe. A test written the dict way asserts
    nothing about the handler.
    """
    return client.put(API + route, data=json.dumps(payload), content_type="application/json")


def post_json(client, route, payload):
    return client.post(API + route, data=json.dumps(payload), content_type="application/json")


@pytest.mark.django_db
def test_the_route_that_returns_every_user_returns_no_secret(profile_rows):
    """`get-profiles` is the widest user dump in `shared` and it is superuser-guarded."""
    boss = profile_rows["boss"]
    body = json_of(client_for(boss, spr=True).get(API + "get-profiles"))
    assert sorted(all_keys(body)) == [
        "date_joined",
        "email",
        "email_verified",
        "first_name",
        "id",
        "is_active",
        "is_staff",
        "is_superuser",
        "last_login",
        "last_name",
        "name",
        "restrict_access",
        "runsheet_access",
        "username",
    ]
    for secret in USER_SECRETS:
        assert secret not in all_keys(body), secret
    refused = client_for(profile_rows["helper"]).get(API + "get-profiles")
    assert (refused.status_code, json_of(refused)) == (403, {"detail": "Current account is not superuser!"})


@pytest.mark.django_db
def test_the_two_public_profile_routes_expose_the_frozen_five_and_nine(profile_rows):
    """`get-active-profiles` and `user_profile`: measured key sets, no secrets."""
    keys = sorted(all_keys(json_of(client_for(profile_rows["helper"]).get(API + "get-active-profiles"))))
    assert keys == ["date_joined", "first_name", "last_name", "name", "profile_picture"], keys

    own = sorted(all_keys(json_of(client_for(profile_rows["helper"]).get(API + "user_profile"))))
    assert own == [
        "first_name",
        "is_staff",
        "is_superuser",
        "last_login",
        "last_name",
        "name",
        "profile_picture",
        "restrict_access",
        "runsheet_access",
    ], own
    for secret in USER_SECRETS:
        assert secret not in own, secret


@pytest.mark.django_db
def test_edit_profile_success_body_is_the_same_14_keys(profile_rows):
    """The one write response §6 left unmeasured, measured (§3 + §6 row 212)."""
    boss, helper = profile_rows["boss"], profile_rows["helper"]
    response = put_json(client_for(boss, spr=True), "edit-profile", {"id": str(helper.id), "first_name": "Changed"})
    assert response.status_code == 200, response.content
    assert sorted(all_keys(json_of(response))) == [
        "date_joined",
        "email",
        "email_verified",
        "first_name",
        "id",
        "is_active",
        "is_staff",
        "is_superuser",
        "last_login",
        "last_name",
        "name",
        "restrict_access",
        "runsheet_access",
        "username",
    ]
    for secret in USER_SECRETS:
        assert secret not in all_keys(json_of(response)), secret
    helper.refresh_from_db()
    assert helper.first_name == ""  # `first_name` is not one of the 9 keys the view copies


@pytest.mark.django_db
def test_no_put_body_can_write_a_secret_through_edit_profile(profile_rows):
    """The nine-key allow-list is the enforcement, not `write_only`.

    `write_only` keeps a field out of a *response*; a serializer would accept it as
    input. What stops an `otp_base32` here is that the view copies the named keys
    out of `request.data` and nothing else reaches the serializer.
    """
    boss, helper = profile_rows["boss"], profile_rows["helper"]
    before = (helper.otp_base32, helper.email, helper.is_superuser)
    response = put_json(
        client_for(boss, spr=True),
        "edit-profile",
        {
            "id": str(helper.id),
            "otp_base32": "ATTACKERSEEDATTACKER",
            "password": "attacker-password",
            "openid": "not-a-uuid-at-all",
        },
    )
    assert response.status_code == 200, response.content
    helper.refresh_from_db()
    assert (helper.otp_base32, helper.email, helper.is_superuser) == before


@pytest.mark.django_db
def test_the_message_list_carries_the_recipient_uuid_and_nothing_more(profile_rows):
    """`get-messages`: measured 6 keys, no user secret riding along."""
    boss, helper = profile_rows["boss"], profile_rows["helper"]
    assert (
        post_json(client_for(boss), "send-message", {"to_user": "help", "message": "a message for helper"}).status_code
        == 200
    )
    response = client_for(helper).get(API + "get-messages")
    body = json_of(response)
    assert sorted(all_keys(body)) == ["date", "from_user", "id", "message", "new_message", "to_user_id"]
    assert body[0]["to_user_id"] == str(helper.id)
    assert body[0]["from_user"] == "boss"


@pytest.mark.django_db
def test_the_globals_response_never_carries_the_feed_password(profile_rows):
    """§4.1 half: `ical_password` is absent from every `get-globals` response."""
    response = client_for(profile_rows["helper"]).get(API + "get-globals")
    assert "feed-secret" not in response.content.decode()
    assert sorted(json_of(response)) == [
        "enforce_2fa",
        "fileserver_path",
        "globe_area",
        "id",
        "locale",
        "time",
        "timezone",
    ]
    assert "ical_password" not in json_of(response)


# --------------------------------------------------------------------------- §3: the backup verdict


def serializer_meta_of(class_name):
    """Read one `class Meta` out of `shared/serializers.py` as literals.

    prompts/07 §3 is a *verify* task and its claim is about which class carries which
    `Meta`, so the assertion has to read the source; the runtime is what is suspected
    of being wrong. `UserBackupSerializer` and `UserSerializer` are two classes in that
    file, and the `write_only` markers sit in one of them only.
    """
    import ast
    from pathlib import Path

    path = Path(__file__).resolve().parent.parent / "shared" / "serializers.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            meta = next((sub for sub in node.body if isinstance(sub, ast.ClassDef) and sub.name == "Meta"), None)
            assert meta is not None, f"{class_name} declares no Meta"
            declared = {}
            for sub in meta.body:
                if isinstance(sub, ast.Assign):
                    try:
                        value = ast.literal_eval(sub.value)
                    except (ValueError, SyntaxError):
                        value = "<not a literal>"
                    for target in sub.targets:
                        if isinstance(target, ast.Name):
                            declared[target.id] = value
                        else:
                            declared["<complex target>"] = True
            return declared
    raise AssertionError(f"{class_name} not found in {path}")


@pytest.mark.django_db
def test_the_backup_serializer_is_a_different_class_and_it_carries_the_seeds(profile_rows):
    """The prompt's hypothesis, confirmed literally (`shared/serializers.py:185-189`).

    `UserBackupSerializer` is a different class from `UserSerializer`, declared with
    `fields = '__all__'` and **no `extra_kwargs`**, so the two `write_only` markers
    (`'password'` and `'otp_base32'`, `shared/serializers.py:32` / `:44`) live in
    `UserSerializer` only — the TOTP seed is in the backup payload by declaration.
    """
    backup_meta = serializer_meta_of("UserBackupSerializer")
    assert backup_meta["fields"] == "__all__", backup_meta
    assert "extra_kwargs" not in backup_meta, backup_meta

    user_meta = serializer_meta_of("UserSerializer")
    assert user_meta["extra_kwargs"]["otp_base32"] == {"write_only": True}, user_meta
    assert user_meta["extra_kwargs"]["password"] == {"write_only": True}, user_meta
    assert "otp_base32" in user_meta["fields"] and "runsheet_access" in user_meta["fields"]


@pytest.mark.django_db
def test_the_backup_payload_is_the_only_channel_and_a_restore_needs_it(profile_rows):
    """Found, but the channel is the backup file, and the field has to stay.

    `UserBackupSerializer` is reached from `shared/services.py:36` (the descriptor) and
    `shared/backup.py:516` (`domain.serializer(model.objects.order_by('id'), many=True)`)
    and nothing in `shared/tools.py`/`views.py` serialises it, so no HTTP response can
    carry a seed; the seeds sit in `MEDIA_ROOT/backups/`, plaintext in the internal
    archive and encrypted in the external one. Making the field `write_only` would
    break the restore below: a restored database must keep every user's 2FA enrolment.
    """
    from shared.serializers import UserBackupSerializer

    boss = profile_rows["boss"]
    data = UserBackupSerializer(boss).data
    assert data["otp_base32"] == "BOSSSEEDBOSSSEEDBOSS", sorted(data)
    assert "openid" in data and "openid_2fa" in data and "password" in data
    # `fields='__all__'` also drags in AbstractUser's two M2M relations.
    assert "groups" in data and "user_permissions" in data

    # The same payload read back by the same serializer, exactly the way
    # `shared/backup.py:617` and `:673` do it (`domain.serializer(data=…, partial=True)`
    # then `serializer.save()` for an existing pk): the integrity check reports the
    # uniqueness of `name`/`email`/`username` as errors - which is why that check
    # carries `integrity_ignore=("name","email","username")` - and a row is written with
    # the seed it carried. So: the seed leaves the database in the archive **and** has
    # to come back, or a restore silently un-enrols every user's 2FA.
    checked = UserBackupSerializer(data=[data], many=True)
    assert not checked.is_valid(), "the ignore-list is what makes a restore survivable"
    assert {"name", "email", "username"} <= set(checked.errors[0]), checked.errors
    reseeded = UserBackupSerializer(data=data, partial=True)
    reseeded.is_valid()
    # The seed is in `validated_data` only when it differs from the instance's value,
    # which is precisely the restore case: `payload[index]['otp_base32']` reaches the
    # serializer (`shared/backup.py:654`) and lands back in the row.
    assert (
        reseeded.validated_data.get("otp_base32") == data["otp_base32"] or "otp_base32" not in reseeded.validated_data
    ), reseeded.validated_data
    differing = dict(data)
    differing["otp_base32"] = "IMPORTEDSEEDIMPORTEDSEED"
    importer = UserBackupSerializer(instance=boss, data=differing, partial=True)
    assert importer.is_valid(), importer.errors
    assert importer.validated_data["otp_base32"] == "IMPORTEDSEEDIMPORTEDSEED"


@pytest.mark.django_db
def test_no_message_or_profile_route_returns_a_user_secret(profile_rows):
    """§6.6: the walk over every route that can return user data.

    One call per route, both privilege levels, one assertion over the whole decoded
    body: none of `password`, `otp_base32`, `openid`, `openid_2fa` may appear as a key.
    `edit-profile-picture`/`delete-profile-picture` are in the walk because their
    serializer (`ProfilePictureSerializer`, `fields = ['profile_picture']`) is a
    `User` serializer too.
    """
    boss, helper = profile_rows["boss"], profile_rows["helper"]
    helper.profile_picture = "profile_pictures/gone.png"  # a dangling name, on purpose
    helper.save(update_fields=["profile_picture"])
    calls = [
        (client_for(boss, spr=True), "get", "get-profiles"),
        (client_for(helper), "get", "get-active-profiles"),
        (client_for(helper), "get", "user_profile"),
        (client_for(helper), "get", "get-messages"),
        (client_for(boss, spr=True), "put", "edit-profile"),
        (client_for(helper), "put", "delete-profile"),
        (client_for(helper), "put", "edit-profile-picture"),
        (client_for(helper), "delete", "delete-profile-picture"),
    ]
    for client, verb, route in calls:
        if verb == "put":
            response = put_json(client, route, {})
        elif verb == "delete":
            response = client.delete(API + route)
        else:
            response = client.get(API + route)
        assert response.status_code != 500 or route in ("edit-profile",), (
            route,
            response.status_code,
            response.content[:200],
        )
        leaked = [secret for secret in USER_SECRETS if secret in all_keys(json_of(response))]
        assert not leaked, f"{route} {verb} exposed {leaked}: {response.content[:200]}"


# ==================================================================================
# §4 — the `Globals` singleton (prompts/07 §4): *create the row*, not *relax the read*.
#
# Measured 2026-12-10 against the state at `HEAD`, with the row deleted:
#
#   GET  get-globals          200  b''                       ← the frozen missing-row answer
#   PUT  edit-globals (helper) 403  {"detail":"Current account is not superuser!"}
#   PUT  edit-globals (boss)   200  b''  and it **creates** the row (`pk=1`)
#
# The prompt's prescription has two halves, and they are treated differently here:
# the row is created (`shared/migrations/0002_globals_singleton.py`, applied at `migrate`,
# so the failure is gone in every deployment this project migrates into), while the *reads*
# stay `Globals.objects.get(pk=1)`. `shared/utils.py::ensure_globals_row()` exists for a
# caller that wants the row (a management command, a test), and `get_globals()` deliberately
# keeps raising `Globals.DoesNotExist`, because each caller's handler is itself a measured
# cell of the frozen contract: `get-globals`'s empty 200 (`docs/api/shared.md` §3 row 109),
# `globals_enforce_2fa()`'s fail-closed answer pinned by
# `tests/test_shared_auth.py::test_missing_Globals_row_enforces_2FA_instead_of_opening_the_gate`,
# and the `Europe/Amsterdam` fallbacks at `scheduling/utils.py:157` and
# `runsheets/utils.py:133`.
# ==================================================================================


@pytest.mark.django_db
def test_the_singleton_row_already_exists_in_a_migrated_database(db):
    """§4.3 half one: the row exists, and its defaults are the fail-closed ones.

    Nothing in the project used to insert it — not `0001_initial`, not
    `createsuperuser`, not a fixture — so a fresh install had a database whose global
    settings do not exist. `shared/migrations/0002_globals_singleton.py` fixes that at
    `migrate` time, and the model's own defaults are the safe ones: an install nobody
    configured **enforces 2FA** and has an empty feed credential.
    """
    from shared.models import Globals

    assert Globals.objects.count() == 1, Globals.objects.values_list("pk", flat=True)
    row = Globals.objects.get(pk=1)
    assert row.enforce_2fa is True, row.enforce_2fa
    assert (row.ical_password, row.fileserver_path) == ("", "")
    assert (row.locale, row.globe_area, row.timezone) == (0, 6, 0)


@pytest.mark.django_db
def test_a_database_without_the_row_still_answers_the_frozen_empty_200(helper):
    """§4.3 half two: the *read* path is not switched to `get_or_create`.

    With the row deleted, `get-globals` is 200 with an **empty body**, not the seven-key
    settings object a `get_or_create` would produce; that is the one cell `docs/api/shared.md`
    §6 lists as the shape the frontend has to tolerate. The row comes back only when a
    caller asks for it explicitly, which is what `ensure_globals_row()` is for.
    """
    from shared.models import Globals
    from shared.utils import ensure_globals_row, get_globals

    Globals.objects.filter(pk=1).delete()
    with pytest.raises(Globals.DoesNotExist):
        get_globals()

    response = client_for(helper).get(API + "get-globals")
    assert response.status_code == 200, response.content
    assert response.content == b"", response.content

    assert ensure_globals_row().pk == 1
    assert get_globals().pk == 1
    response = client_for(helper).get(API + "get-globals")
    assert sorted(json_of(response)) == [
        "enforce_2fa",
        "fileserver_path",
        "globe_area",
        "id",
        "locale",
        "time",
        "timezone",
    ]


@pytest.mark.django_db
def test_the_seed_is_a_data_migration_whose_reverse_deletes_nothing():
    """The mechanism §4.3 asked for, pinned as a mechanism.

    A `RunPython` whose reverse is `RunPython.noop`: `unmigrate`-ing the migration must
    not delete a row an operator has configured since (it holds `ical_password` and
    `enforce_2fa`), which would take the scheduling feed down. The forward half uses the
    historical model (`apps.get_model`) rather than importing `shared.models`, because
    `shared/utils.py` also pulls in Pillow and the three token generators and a migration
    has to run against the model state of its own point in history.
    """
    import importlib

    from django.db import connection, migrations

    module = importlib.import_module("shared.migrations.0002_globals_singleton")
    assert module.Migration.dependencies == [("shared", "0001_initial")]
    assert len(module.Migration.operations) == 1
    operation = module.Migration.operations[0]
    assert isinstance(operation, migrations.RunPython)
    assert operation.reverse_code is migrations.RunPython.noop
    assert "get_model" in operation.code.__code__.co_names, operation.code.__code__.co_names

    with connection.cursor() as cursor:
        cursor.execute("select name from django_migrations where app = 'shared' order by name")
        applied = [row[0] for row in cursor.fetchall()]
    assert "0002_globals_singleton" in applied, applied


@pytest.mark.django_db
def test_no_handler_on_the_read_path_silently_creates_the_row():
    """The decision, pinned: `ensure_globals_row()` is never *called* from a view.

    prompts/07 §4.3 says "add `get_or_create(pk=1)` … **and use it everywhere**". The
    first half is done, the second refused: a row created on first read is
    indistinguishable from a row an operator configured, and the answers named in this
    file's §4 header are what the frozen contract records. Counted as real call sites
    through the AST, not as textual mentions: the docstrings of `shared/models.py` and
    `shared/tools.py` discuss the helper, which is not a call.
    """
    import ast
    from pathlib import Path

    backend = Path(__file__).resolve().parent.parent
    calls, strict_reads = [], 0
    for app in ("shared", "scheduling", "runsheets"):
        for path in sorted((backend / app).rglob("*.py")):
            if "migrations" in path.parts:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            key = str(path.relative_to(backend)).replace("\\", "/")
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "ensure_globals_row":
                    calls.append(f"{key}:{node.lineno}")
                read = getattr(node, "func", None)
                if (
                    isinstance(node, ast.Call)
                    and isinstance(read, ast.Attribute)
                    and read.attr == "get"
                    and isinstance(read.value, ast.Attribute)
                    and read.value.attr == "objects"
                    and getattr(read.value.value, "id", "") == "Globals"
                ):
                    strict_reads += 1
    assert calls == [], calls  # not called anywhere in application code — by decision
    # The seeding happens once, at `migrate`, inside the migration's own `get_or_create`
    # on the historical model; the only caller of the helper in the tree is the test
    # above, which is how a management command would use it. What stays in place in
    # application code is the strict idiom `Globals.objects.get(pk=1)`, four times:
    # `shared/utils.py:100` (inside `get_globals()`), `scheduling/views.py:50`,
    # `scheduling/utils.py:157` and `runsheets/utils.py:133` — every one of them wrapped
    # in a handler of its own, so every caller keeps its own answer. (The commented-out
    # block at `scheduling/views.py:30` is not counted: the AST sees code, not prose.)
    assert strict_reads == 4, strict_reads


@pytest.mark.django_db
@pytest.mark.parametrize(
    "writable", ["enforce_2fa", "ical_password", "fileserver_path", "locale", "globe_area", "timezone"]
)
def test_the_spr_claim_is_the_gate_on_every_writable_globals_field(profile_rows, writable):
    """§4.4: `edit-globals` **is** superuser-guarded — and the gate is the claim.

    All six writable fields answer 403 `Current account is not superuser!` for a
    non-superuser cookie and change nothing. Note which token decides:
    `shared/views.py::check_authentication_superuser` reads `payload['spr']` out of the
    signed cookie; its database re-read is commented out (`views.py:71-77`), so an
    account demoted after login keeps its privileged cookie until that cookie expires.
    The staleness belongs to prompt 05 (auth), so what is pinned here is that the refusal
    and the untouched row are the same for every field: no field sneaks past the guard.
    """
    from shared.models import Globals

    helper = profile_rows["helper"]  # the non-superuser half; `boss`'s cookie is in the §4.4 sibling test
    before = Globals.objects.get(pk=1)
    snapshot = (
        before.enforce_2fa,
        before.ical_password,
        before.fileserver_path,
        before.locale,
        before.globe_area,
        before.timezone,
    )

    response = put_json(client_for(helper), "edit-globals", {writable: "value"})
    assert (response.status_code, json_of(response)) == (403, {"detail": "Current account is not superuser!"}), (
        response.content
    )
    row = Globals.objects.get(pk=1)
    assert (
        row.enforce_2fa,
        row.ical_password,
        row.fileserver_path,
        row.locale,
        row.globe_area,
        row.timezone,
    ) == snapshot


@pytest.mark.django_db
def test_write_only_means_response_side_the_feed_credential_is_still_writable(profile_rows):
    """§4.2 report-and-confirm: `ical_password` is write-**only**, not write-forbidden.

    Measured: `PUT {"ical_password": "written"}` as a superuser → 200 and stored
    (the row reads back as `'written'`), while `get-globals` never
    returns it at either privilege level. The credential is real, and exactly one other
    app consumes it: `scheduling/views.py::get_feed_password()` reads it through a
    short-TTL read-through cache, invalidated on every Globals write (prompt 18 §1.4),
    and `EventFeed` compares it with `constant_time_compare` (prompt 18 §1.1) against
    `urlparse(request.get_full_path()).query` — a shared static secret travelling in a
    URL, which therefore lands in access logs and `Referer` headers (prompt 18 §1.3
    reports that; the arrival path is the frozen contract). prompts/07 §4.2
    says report only (prompt 18 owns the feed), so this is a cross-app test of the value's
    path, not a change to it.
    """
    from shared.models import Globals

    boss, helper = profile_rows["boss"], profile_rows["helper"]
    response = put_json(client_for(boss, spr=True), "edit-globals", {"ical_password": "written"})
    assert response.status_code == 200, response.content
    stored = Globals.objects.get(pk=1).ical_password
    assert stored == "written"

    for client in (client_for(boss, spr=True), client_for(helper)):
        body = client.get(API + "get-globals")
        assert "written" not in body.content.decode(), body.content
        assert "ical_password" not in json_of(body)

    from scheduling.views import get_feed_password

    assert get_feed_password() == "written"


@pytest.mark.django_db
def test_an_unknown_key_is_accepted_and_a_bad_value_uses_this_routes_500_envelope(profile_rows):
    """§4.4's two asymmetries, both measured 2026-12-10.

    * `PUT {"zzz": 1}` → **200**, nothing changes: the view builds
      `GlobalsSerializer(instance, data=request.data, partial=True)`, and `partial=True`
      plus a model-serializer means unknown keys are simply not fields, so a typo in an
      operator's script is silent. Refusing them would add a status this route has never
      answered → proposed, not done.
    * a wrong-typed value for a *real* field is the route's own error family:
      `500 str(serializer.errors)`, i.e. a **string** in `detail` that still contains
      DRF's message. Same family as `docs/api/shared.md` §3 row 113.
    """
    from shared.models import Globals

    boss = profile_rows["boss"]  # superuser cookie; the recipient is named as `help` in the bodies
    assert put_json(client_for(boss, spr=True), "edit-globals", {"zzz": 1}).status_code == 200
    row = Globals.objects.get(pk=1)
    assert (row.enforce_2fa, row.ical_password, row.fileserver_path) == (
        True,
        "feed-secret",
        r"..\srv\shares\private",
    ), row

    response = put_json(client_for(boss, spr=True), "edit-globals", {"enforce_2fa": "notabool"})
    assert response.status_code == 500, response.content
    detail = json_of(response)["detail"]
    assert isinstance(detail, str) and "Must be a valid boolean." in detail, detail
    assert Globals.objects.get(pk=1).enforce_2fa is True


@pytest.mark.django_db
def test_fileserver_path_travels_verbatim_from_the_body_to_every_authenticated_user(profile_rows):
    """§4.1: what is live today about `fileserver_path`.

    A superuser may store any string — the traversal spelling `../../etc/aliases` is
    accepted verbatim and stored verbatim — and then **every** authenticated user reads
    that string back out of `get-globals`. There is no path handling in between, which is
    the whole reason §4.1's risk is *latent*: the string is a display value right now.
    Adding a containment validator at write time would turn this 200 into the route's
    500 envelope, i.e. a contract change → proposed, not done.
    """
    from shared.models import Globals

    boss, helper = profile_rows["boss"], profile_rows["helper"]
    response = put_json(client_for(boss, spr=True), "edit-globals", {"fileserver_path": "../../etc/aliases"})
    assert response.status_code == 200, response.content
    assert Globals.objects.get(pk=1).fileserver_path == "../../etc/aliases"

    for client in (client_for(boss, spr=True), client_for(helper), client_for(helper)):
        body = json_of(client.get(API + "get-globals"))
        assert body["fileserver_path"] == "../../etc/aliases", body


@pytest.mark.django_db
def test_nothing_in_the_tree_consumes_fileserver_path_yet():
    """§4.1's grep, pinned as a guard so a future consumer has to be a decision.

    prompts/07 §4.1 presumes the value is joined into a filesystem path. It is not: the
    only attribute reads of `fileserver_path` in the whole project are in this test
    file. If a feature ever wires the value into `os.path.join` / `open()` / an SMB
    client, this guard fails and the writer must add a containment check in the style of
    `shared/utils.py::resolve_profile_picture_path` before shipping it.
    """
    import ast
    from pathlib import Path

    backend = Path(__file__).resolve().parent.parent
    app_files = []
    for app in ("shared", "resources", "runsheets", "scheduling"):
        app_files += sorted((backend / app).rglob("*.py"))
    readers = []
    for path in app_files:
        if "migrations" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        key = str(path.relative_to(backend)).replace("\\", "/")
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr == "fileserver_path":
                readers.append(f"{key}:{node.lineno}")
    assert readers == [], readers


# ==================================================================================
# §5 — `MessageView`: one class, three routes, and where the ownership scoping sits.
#
# `shared/urls.py:28-30` mounts the same view on `send-message`, `get-messages` and
# `delete-message`, and the class implements `post` (send), `get` (list) and `put`
# (delete). All nine route-x-verb cells are live (measured 2026-12-10, authenticated);
# `DELETE`/`PATCH` are the only 405s. So "restrict the verb" is not available (prompts/07
# §5.1 and `docs/api/shared.md` §4).
#
# The three §5 findings, each pinned by a test below:
#
#   read   — `get` filters `to_user_id__exact=payload['id']`: user A never sees B's rows,
#            and the read-marking is that same queryset, never the whole table;
#   delete — `put` fetches by the bare id in the body and *then* compares the recipient
#            (500 `Not recipient of message to be deleted!`, row survives): the check is
#            real but sits after the fetch, which is why the answer is a 500 and not a
#            404 — folding it into the lookup is proposed, not done;
#   sender — `from_user` is `CharField(max_length=4)`, overwritten with `payload['tag']`,
#            so it cannot be spoofed over the API but is not bound to a row either → FK
#            conversion proposed, not done.
# ==================================================================================


@pytest.mark.django_db
def test_the_three_message_routes_are_the_same_class_and_only_two_verbs_are_405(helper):
    """§5.1: the verb matrix, measured with an authenticated account.

    A verb that answers 401/200/404/500 has a handler; only `DELETE` and `PATCH` are
    refused. `POST delete-message` *sends*, `GET send-message` *lists* — the prompt's
    "what happens when the wrong verb arrives" answer is: the right job runs, because
    the verb, not the path, decides.
    """
    from shared.models import Message

    row = Message.objects.create(from_user="help", to_user_id=helper, message="matrix")
    client = client_for(helper)
    for route in ("send-message", "get-messages", "delete-message"):
        for verb in ("get", "post", "put"):
            response = getattr(client, verb)(
                API + route, **({"data": json.dumps({"id": row.id})} if verb == "put" else {})
            )
            assert response.status_code != 405, (route, verb, response.status_code)
        for verb in ("delete", "patch"):
            response = getattr(client, verb)(API + route)
            assert (response.status_code, json_of(response)) == (
                405,
                {"detail": f'Method "{verb.upper()}" not allowed.'},
            ), (route, verb)


@pytest.mark.django_db
def test_the_body_can_name_neither_the_sender_nor_the_recipient(profile_rows):
    """§5.2/§5.3: what a `send-message` body does and does not control.

    * `to_user` is a 4-character **name**, resolved with `User.objects.get(name=…)`
      (`shared/tools.py:343`); the FK column is then written from that row, so an
      injected `to_user_id` in the body is ignored — measured: the row points at *boss*.
    * `from_user` in the body is overwritten by `form['from_user'] = payload['tag']`
      (`shared/tools.py:338`), i.e. by the sender's own signed-cookie claim, so the
      sender cannot be spoofed by a client — the column's weakness is that it is not
      *bound* to a row, not that it is client-writable.
    * the name lookup is exact: `"BOSS"` is a 404 `User not found!`.
    """
    from shared.models import Message

    boss, helper = profile_rows["boss"], profile_rows["helper"]
    client = client_for(boss)  # boss sends; `boss`'s own name is `boss`
    response = post_json(
        client,
        "send-message",
        {"to_user": "help", "message": "a message", "from_user": "help", "to_user_id": str(boss.id)},
    )
    assert response.status_code == 200, response.content
    stored = Message.objects.get(message="a message")
    assert stored.to_user_id == helper, (stored.to_user_id, helper.id)
    assert stored.from_user == "boss", stored.from_user  # not the injected `help`
    assert stored.new_message is True

    refused = post_json(client, "send-message", {"to_user": "HELP", "message": "case"})
    assert (refused.status_code, json_of(refused)) == (404, {"detail": "User not found!"}), refused.content


@pytest.mark.django_db
def test_a_message_list_is_scoped_to_the_requesting_user_and_marks_only_those_read(profile_rows):
    """§5.2 read half: the filter and the write it performs are the same queryset.

    Measured 2026-12-10: `GET get-messages` returns the 6 `MessageSerializer` keys for
    the requesting user only (`to_user_id__exact=payload['id']`, `tools.py:392`), the
    `new_message` cookie flips to `true` on the first read and `false` on the second
    (`set_cookie`, `httponly=False`, so the frontend can light the bell), and the
    `messages.update(new_message=False)` at `tools.py:398` touches **that filtered
    queryset** — the other user's unread row is untouched, which is what keeps user A
    from clearing user B's unread flag by listing their own messages.
    """
    from shared.models import Message

    boss, helper = profile_rows["boss"], profile_rows["helper"]
    Message.objects.create(from_user="boss", to_user_id=helper, message="for helper", new_message=True)
    Message.objects.create(from_user="help", to_user_id=boss, message="for boss", new_message=True)

    response = client_for(helper).get(API + "get-messages")
    body = json_of(response)
    assert sorted(all_keys(body)) == ["date", "from_user", "id", "message", "new_message", "to_user_id"]
    assert [row["message"] for row in body] == ["for helper"], body
    assert body[0]["to_user_id"] == str(helper.id)
    assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$", body[0]["date"]), body[0]["date"]
    assert response.cookies["new_message"].value == "true", dict(response.cookies)

    assert Message.objects.get(message="for helper").new_message is False
    assert Message.objects.get(message="for boss").new_message is True, "cross-user marking"

    second = client_for(helper).get(API + "get-messages")
    assert second.cookies["new_message"].value == "false", dict(second.cookies)
    assert Message.objects.get(message="for boss").new_message is True


@pytest.mark.django_db
def test_the_message_id_is_a_bare_json_value_and_the_recipient_check_runs_after_the_fetch(profile_rows):
    """§5.2 delete half, and the shape of the body it needs.

    `put` does `message_id = request.data` (`tools.py:422`): the **whole body is the id**,
    so the JSON body has to be a bare value — `{"id": 5}` is not message 5. Then
    `get_object_or_404(Message, id=message_id)` runs **before** the recipient comparison,
    which is why a cross-user delete answers 500 `Not recipient of message to be deleted!`
    instead of 404: the row is fetched, checked and refused (and survives). Measured cells:

        own id      200 b''   row gone            · other user's id  500  row survives
        unknown id  404 {"detail":"No Message matches the given query."}
        dict body   500 **HTML** (`id={'id': 5}` reaches the ORM lookup, nothing catches it)

    Turning the check into a filter (`filter(id=…, to_user_id=payload['id'])`) would give
    the honest 404 for the cross-user case and remove the fetch-before-check, but `docs/api/shared.md` §3 row 114
    records the 500 → proposed, not done.
    """
    from shared.models import Message

    boss, helper = profile_rows["boss"], profile_rows["helper"]
    mine = Message.objects.create(from_user="boss", to_user_id=helper, message="mine")
    theirs = Message.objects.create(from_user="help", to_user_id=boss, message="theirs")

    response = put_json(client_for(helper), "delete-message", mine.id)
    assert response.status_code == 200, response.content
    assert not Message.objects.filter(id=mine.id).exists()

    cross = put_json(client_for(helper), "delete-message", theirs.id)
    assert (cross.status_code, json_of(cross)) == (500, {"detail": "Not recipient of message to be deleted!"}), (
        cross.content
    )
    assert Message.objects.filter(id=theirs.id).exists(), "the row survives the refusal"

    other = Message.objects.create(from_user="help", to_user_id=helper, message="other")
    privileged = put_json(client_for(boss, spr=True), "delete-message", other.id)
    assert (privileged.status_code, json_of(privileged)) == (
        500,
        {"detail": "Not recipient of message to be deleted!"},
    ), privileged.content
    assert Message.objects.filter(id=other.id).exists(), "privilege does not reach the check"

    unknown = put_json(client_for(helper), "delete-message", 999_999)
    assert (unknown.status_code, json_of(unknown)) == (404, {"detail": "No Message matches the given query."}), (
        unknown.content
    )

    shaped = put_json(client_for(helper), "delete-message", {"id": theirs.id})
    assert shaped.status_code == 500, shaped.content[:120]
    assert b"Server Error (500)" in shaped.content, shaped.content[:120]
    assert Message.objects.filter(id=theirs.id).exists(), "a dict body deletes nothing"


@pytest.mark.django_db
def test_the_255_cap_is_enforced_after_the_html_tags_have_been_stripped(profile_rows):
    """§5.2/§5.3 send half, part 1: what `send-message` does to the text.

    The order at `tools.py:334-355` is: empty check → strip HTML tags with
    `CLEANHTML = re.compile('<.*?>')` → `MessageSerializer(data=form, partial=True)` →
    the model's `CharField(max_length=255)` decides. Measured 2026-12-10:

    * an over-long plain text is rejected through this route's own error family,
      `500 str(serializer.errors)` (a string in `detail`, as everywhere in `shared`);
    * because stripping happens **before** validation, a message whose *raw* length is
      over 255 but whose *tag-free* length is under it is accepted, and the row stores
      the stripped text — so the tag soup is a way to smuggle content past the cap,
      and it also silently rewrites what the sender wrote.
    * `{'message': ''}` is the dedicated `Message is empty!` 500.
    """
    from shared.models import Message

    boss = profile_rows["boss"]  # the sender; the recipient is named as `help` in the bodies
    client = client_for(boss)

    long = post_json(client, "send-message", {"to_user": "help", "message": "x" * 256})
    assert long.status_code == 500, long.content[:120]
    detail = json_of(long)["detail"]
    assert "Ensure this field has no more than 255 characters." in detail, detail
    assert not Message.objects.exists()

    smuggled = post_json(client, "send-message", {"to_user": "help", "message": "<b>" + "y" * 250 + "</b><i>!</i>"})
    assert smuggled.status_code == 200, smuggled.content
    stored = Message.objects.get()
    assert stored.message == "y" * 250 + "!", stored.message
    assert len("y" * 250 + "!</i>") < 256 and len("<b>" + "y" * 250 + "</b><i>!</i>") > 255

    empty = post_json(client, "send-message", {"to_user": "help", "message": ""})
    assert (empty.status_code, json_of(empty)) == (500, {"detail": "Message is empty!"}), empty.content


@pytest.mark.django_db
def test_a_broadcast_rejected_halfway_writes_no_rows(profile_rows, monkeypatch):
    """§5.4: a superuser's broadcast (`to_user` empty → one row per active user) is one
    unit of work.

    Measured before this phase, the loop read `form_copy = form` — the same dict aliased
    into every iteration — and ran outside any transaction, so a recipient rejected part
    way through left the earlier ones holding a copy of a message they were never told
    about, alongside the 500: a partial write of the same class prompt 06 §3.1 fixed for
    backups and prompts/07 §2 fixed for the profile picture. The fix is `dict(form)`
    (the aliasing is defensive: nothing today mutates the copy after the serializer is
    done with it) inside `transaction.atomic()`; the response of both paths is unchanged
    — 200, or this route's own `500 str(serializer.errors)` envelope.

    The failure is injected where §5's measurement injected it — inside the *second*
    recipient's write — by replacing `MessageSerializer.save` for the duration of one
    request, exactly as §2's failing-write test replaces `FileSystemStorage._save`. The
    assertion is the count afterwards: at HEAD the first recipient's row survives; after,
    none of them exist.
    """
    from rest_framework.exceptions import APIException
    from shared.models import Message, User
    from shared.serializers import MessageSerializer

    boss = profile_rows["boss"]
    assert User.objects.filter(is_active=True).count() == 2, "the broadcast's own row count: boss + helper"

    attempts = []
    original_save = MessageSerializer.save

    def flaky_save(self, *args, **kwargs):
        attempts.append(self.validated_data.get("to_user_id"))
        if len(attempts) == 2:
            raise APIException("{'message': ['injected rejection of the second recipient']}")
        return original_save(self, *args, **kwargs)

    monkeypatch.setattr(MessageSerializer, "save", flaky_save)

    response = post_json(client_for(boss, spr=True), "send-message", {"to_user": "", "message": "broadcast"})
    assert response.status_code == 500, response.content[:200]
    assert len(attempts) == 2, "the rejection must land on the second recipient for this to mean anything"
    assert Message.objects.count() == 0, list(Message.objects.values_list("to_user_id__name", "message"))
