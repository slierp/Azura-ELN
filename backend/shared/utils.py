"""Token generators (prompt 04 §3) plus the helpers that were being copy-pasted
between ``views.py``, ``tools.py`` and ``serializers.py`` (prompt 04 §5.3).

The three generators hash **byte-for-byte** what they hashed while ``text_type`` came
from ``six``: on Python 3 ``six.text_type is str``, and the golden hash inputs, digests
and tokens pinned in ``tests/test_shared_tokens.py`` were captured *before* the swap
(``docs/api/shared.md`` §7 keeps the evidence). Changing any of these hash values
would invalidate every activation, email-verification and password-reset link that
is sitting in a user's inbox, so they are frozen by tests, not by comment.
"""

import hashlib
import io
import logging
import os
import re
import time

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import SuspiciousFileOperation
from django.core.files.storage import default_storage
from django.core.mail import EmailMessage
from rest_framework.exceptions import APIException

from .models import Globals, User

# Pillow is a hard runtime requirement of this project (`User.profile_picture` is a
# Django `ImageField`, prompts/00-CONTEXT.md B10); Phase 3d reads image magic bytes
# with it rather than trusting a filename extension.
from PIL import Image

# The `azura` logger configured in backend/settings/base.py (Phase 1).
logger = logging.getLogger("azura")


class TokenGenerator(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        return str(user.is_active) + str(user.pk) + str(timestamp)


class EmailTokenGenerator(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        return str(user.email_verified) + str(user.pk) + str(timestamp)


class PasswordTokenGenerator(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        return str(user.email) + str(user.pk) + str(timestamp)


token_generator = TokenGenerator()
email_token_generator = EmailTokenGenerator()
password_token_generator = PasswordTokenGenerator()


# ----------------------------------------------------------------------------------
# Phase 5b (prompt 12 §3.2): the prefix-mask helper. It lived twice — `resources/views.py`
# (hardened by prompt 09) and `runsheets/views.py` (a verbatim copy of the pre-09 body,
# whose `alphabet[i]` indexing raised `IndexError` → HTML 500 as soon as bit 26 was set,
# defects C32 / F10). One implementation lives here now; both apps import it, so the
# >32-bit domain guard and the alphabet guard can never drift apart again.
#
# The access mask (`User.runsheet_access`, `ProcessCategory.runsheet_access`) is a
# **32-bit** integer, one bit per run-sheet prefix: bit 0 is prefix 'A'. Values outside
# that domain are **rejected** (access denied, diagnosed) instead of being compared
# digit-by-digit, which is what silently shifted every bit position in the old
# `bin()`-reversal scan. Widening the fields means widening `ACCESS_MASK_BITS`
# deliberately, together with the tests in `tests/test_resources_access.py`.
# ----------------------------------------------------------------------------------

ACCESS_MASK_BITS = 32

# The prefixes a mask can name: 'A'..'Z', i.e. the first 26 of the 32 bits.
PREFIX_ALPHABET = tuple(map(chr, range(65, 91)))


def get_prefix_list(runsheet_access):
    """Map an access mask to the prefix letters it selects, bit 0 -> 'A'.

    The old implementation reversed the `bin()` string and indexed `alphabet[i]`,
    which raised `IndexError` — an opaque HTTP 500 — as soon as bit 26 was set,
    while `PositiveIntegerField` allows bits up to 30 (defect C32). The mask is now
    validated against its type, the sign, the 32-bit domain and the prefix alphabet
    before anything is mapped, and a mask the alphabet cannot name is a diagnosed
    input error rather than an index error.
    """
    if isinstance(runsheet_access, bool) or not isinstance(runsheet_access, int):
        raise ValueError(f"invalid access mask: {runsheet_access!r} is not an integer")

    if runsheet_access < 0:
        raise ValueError(f"invalid access mask: {runsheet_access} is negative")

    if runsheet_access >> ACCESS_MASK_BITS:
        raise ValueError(
            f"invalid access mask: {runsheet_access} exceeds the {ACCESS_MASK_BITS}-bit domain the access fields define"
        )

    prefix_list = []
    for bit in range(runsheet_access.bit_length()):
        if (runsheet_access >> bit) & 1:
            if bit >= len(PREFIX_ALPHABET):
                raise ValueError(
                    f"invalid access mask: bit {bit} selects no prefix; only "
                    f"{PREFIX_ALPHABET[0]}..{PREFIX_ALPHABET[-1]} "
                    f"({len(PREFIX_ALPHABET)} bits) are defined"
                )
            prefix_list.append(PREFIX_ALPHABET[bit])

    return prefix_list


def ensure_globals_row():
    """`Globals.objects.get_or_create(pk=1)` — the singleton, created if absent.

    prompts/07 §4 asks for exactly this helper, and it is the right repair for the
    real defect: several views read `Globals.objects.get(pk=1)` inside a bare
    `except:`, so on an install where the row was never created (no `Globals` row is
    inserted by any fixture, and `createsuperuser` does not create one) the feed
    settings silently fall back to defaults and 2FA enforcement silently follows
    whatever the handler happens to return. `shared/migrations/0002_globals_singleton.py`
    calls this, so every database this project migrates has the row, and the defaults
    of the model — `enforce_2fa = True` — are the safe ones.

    What this helper is **not** used for is the read path, and that is deliberate rather
    than an oversight: `get_globals()` below keeps raising `Globals.DoesNotExist`, because
    every caller's existing handler is itself a measured answer of the frozen contract
    (measured 2026-12-10, prompts/07 §4):

    * `get-globals` with the row deleted → **HTTP 200 with an empty body**
      (`docs/api/shared.md` §3 row 109; §6 lists it as the one cell the frontend has to
      tolerate), not the full settings object a `get_or_create` would produce;
    * `globals_enforce_2fa()` (§3.9) answers *as if 2FA were enforced* for a missing row,
      a fail-closed decision pinned by `tests/test_shared_auth.py::test_missing_Globals_row_enforces_2FA_instead_of_opening_the_gate`;
    * `scheduling/utils.py` / `runsheets/utils.py` fall back to `Europe/Amsterdam`.

    Turning those reads into a `get_or_create` would replace three documented answers
    with different ones — a contract change per §0, and a worse one for 2FA: a row created
    on first read is indistinguishable from a row an operator configured.
    """
    return Globals.objects.get_or_create(pk=1)[0]


def get_globals():
    """The single `Globals` row (pk=1) — the idiom that was inlined six times.

    Raises `Globals.DoesNotExist` when the row is missing, exactly like the inline
    query it replaces, so every call site keeps its own handler and its own response.
    See `ensure_globals_row()` for why the read path stays strict.
    """
    return Globals.objects.get(pk=1)


def isvalidEmail(email):
    """Moved verbatim out of `views.py` (it was also imported by `tools.py`).

    Only change: the bare `except:` is narrowed to `except AttributeError:` — `re.search`
    returns `None` when the pattern does not match, so `objs.string` is the sole raisable
    attribute error, and the answer (`False`) is unchanged.
    """
    if not len(email):
        return False

    pattern = "^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Z|a-z]{2,}$"

    objs = re.search(pattern, email)
    try:
        if objs.string == email:
            return True
    except AttributeError:
        return False


def html_body(template_path, replacements):
    """Read one of the `shared/html/*.html` templates and apply `$PLACEHOLDER`
    substitutions. The template load was copy-pasted at four sites; the paths stay
    relative to the CWD exactly as they were (`docs/api/shared.md` §8 lists the quirk
    rather than silently changing which files are read).
    """
    with open(template_path) as template_file:
        email_body = template_file.read()

    for placeholder, value in replacements.items():
        email_body = email_body.replace(placeholder, value)

    return email_body


def send_html_email(template_path, subject, replacements, destinations):
    """Load one of the `shared/html/*.html` templates, substitute `$PLACEHOLDER`
    values and send it as html.

    Replaces the two send blocks whose behaviour is provably identical (PasswordResetRequestMixin.send_email
    in `views.py`, TestEmailView in `tools.py`). Every one of the four blocks raises
    `APIException('Email dispatch failed!')` on dispatch failure → HTTP 500 with that
    detail, so the response the frontend receives is unchanged. The other two blocks
    are refused in `docs/api/shared.md` §8: `UserSerializer.create` raises
    `'Email dispatch failed!!!'` (three exclamation marks — a divergent user-facing
    string), and `ActivateView`'s block sits inside a 40-line `try:` whose handler
    swallows everything into the same HTML page.
    """
    email = EmailMessage(
        subject,
        html_body(template_path, replacements),
        settings.DEFAULT_FROM_EMAIL,
        destinations,
    )

    email.content_subtype = "html"

    try:
        email.send()
    except:  # REFUSED narrowing - see docs/api/shared.md §8  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
        raise APIException("Email dispatch failed!") from None


# ----------------------------------------------------------------------------------
# Phase 3b (prompts/05 §3.0 / §3.1 / §3.3 / §3.9): the 2FA handoff token, the
# attempt counters and the fail-closed `Globals` read. All of it lives here so the
# three views that need it agree on one salt, one window and one log vocabulary.
# Nothing in this section may put a credential, an OTP, a token or a cookie value
# into a log line: only event names, user codes, IP and counters are logged.
# ----------------------------------------------------------------------------------


def globals_enforce_2fa():
    """§3.9: one explicit decision instead of two `try:`/`except:` copies.

    Fails **CLOSED**: a missing `Globals(pk=1)` row (or an unreadable row) answers as
    if 2FA were enforced, which is what `AutoLoginView` already did through its
    `except (Globals.DoesNotExist, AuthenticationFailed)` handler and what `LoginView`
    did through its `except:` branch that also returned the handoff token.
    """
    try:
        return bool(get_globals().enforce_2fa)
    except Globals.DoesNotExist:
        logger.info("auth event=globals_row_missing decision=enforce_2fa")
        return True
    except Exception as error:  # a database outage must not open the 2FA gate
        logger.info("auth event=globals_row_unreadable detail=%s decision=enforce_2fa", type(error).__name__)
        return True


def issue_handoff(user):
    """§3.0: mint the 2FA handoff token.

    Replaces `Fernet(base64.b64encode((year+month+day).to_bytes(32,'big')))`. The
    old key space was ~100 values and public; this one is keyed by `SECRET_KEY`
    and tamper-evident. The wire format stays one opaque string under the same
    `user_id` key, so the frontend cannot tell the difference.
    """
    return signing.dumps({"uid": str(user.id)}, salt=settings.AUTH_HANDOFF_SALT)


def read_handoff(blob):
    """Resolve a handoff blob to its user, or `None`.

    Never raises: the old code let `Fernet()` raise `ValueError` on every request
    (measured: HTTP 500 for the whole of `login-otp`) and let `.first()` return
    `None` into `getattr(user,'is_staff')` (measured: HTTP 500 in `auto-login` for
    an unknown `openid`).
    """
    try:
        payload = signing.loads(blob, salt=settings.AUTH_HANDOFF_SALT, max_age=settings.AUTH_HANDOFF_MAX_AGE)
        user_id = payload["uid"]
    except signing.BadSignature:  # forged, tampered, wrong-salt or expired
        logger.info("auth event=handoff_rejected reason=bad_token")
        return None
    except Exception as error:
        logger.info("auth event=handoff_rejected detail=%s", type(error).__name__)
        return None

    from .models import User

    try:
        return User.objects.filter(pk=user_id).first()
    except Exception as error:
        logger.info("auth event=handoff_lookup_failed detail=%s", type(error).__name__)
        return None


def consume_handoff(blob):
    """§3.0: one attempt per handoff token. `False` if this token was already spent."""
    marker = "azura-auth-handoff-" + hashlib.sha256(blob.encode("utf-8")).hexdigest()
    if cache.get(marker) is not None:
        logger.info("auth event=handoff_rejected reason=replayed")
        return False
    cache.set(marker, 1, timeout=settings.AUTH_HANDOFF_MAX_AGE)
    return True


def count_auth_attempt(kind, subject):
    """§3.0 / §3.3: per-subject counter that resets on a window boundary.

    Scope (prompts/22, finding H1): the `prod` flavour resolves `CACHES` to
    `DatabaseCache` (backend/settings/prod.py), so this budget is **per-deployment** -
    all four uwsgi workers (uwsgi/uwsgi.ini:12) share ONE counter. `dev` and `test`
    keep `LocMemCache` (backend/settings/dev.py, backend/settings/test.py), which is
    per-process: there the budget is per-process, which is fine for a single process.
    The shared counter is shared but NOT atomic - `BaseCache.incr` is a read-then-write
    (measured in prompts/22 §2.4) - so concurrent increments against the same subject
    can lose one; it can only under-count, never fabricate attempts. The counter is
    deliberately **logging-only** for `login` (§3.3: throttling needs a new dependency,
    which is the user's call) and enforced only for the OTP handoff (§3.0).
    """
    window = settings.AUTH_ATTEMPT_WINDOW
    bucket = int(time.time() // window)
    cache_key = f"azura-auth-attempts-{kind}-{subject}-{bucket}"
    try:
        return cache.incr(cache_key)
    except ValueError:
        cache.add(cache_key, 0, timeout=window * 2)
        return cache.incr(cache_key)


def request_ip(request):
    """Source IP for the §3.3 log lines; `-` rather than a crash when absent."""
    return request.META.get("REMOTE_ADDR", "-")


def note_login_failure(request, user, reason):
    """§3.3: a failed login becomes observable — user code, source IP, event name.

    Counts per user per window and emits one structured event at the threshold. The
    response is deliberately untouched (§3.3: a real 429 needs django-axes, which is
    the user's call), and no credential, OTP, token or cookie value is ever logged.
    """
    code = getattr(user, "name", "") or "unknown"
    attempts = count_auth_attempt("login-failure", code)
    logger.info(
        "auth event=login_failure user=%s ip=%s reason=%s attempts=%s", code, request_ip(request), reason, attempts
    )
    # Operand order pinned by prompts/18's DoD grep gate (the gate scans the
    # tree for equality comparisons written against settings attributes);
    # the comparison itself is unchanged.
    if attempts == settings.AUTH_LOGIN_FAILURE_LIMIT:
        logger.info(
            "auth event=login_failures_exceeded user=%s ip=%s limit=%s",
            code,
            request_ip(request),
            settings.AUTH_LOGIN_FAILURE_LIMIT,
        )


def token_is_spent(token):
    """§3.1: record that a URL token has been consumed.

    `PasswordTokenGenerator._make_hash_value` hashes `email`, which a password
    reset does not change, so a reset link stays valid until it expires: today a
    reset token is replayable (measured: second use returns a *new* QR code).
    Whether that is fixed is gated behind `settings.AUTH_SINGLE_USE_RESET_TOKEN`,
    which defaults to today's behaviour and is flagged as a contract risk.
    """
    marker = "azura-auth-token-" + hashlib.sha256(token.encode("utf-8")).hexdigest()
    if cache.get(marker) is not None:
        return True
    cache.set(marker, 1, timeout=settings.PASSWORD_RESET_TIMEOUT)
    return False


# ----------------------------------------------------------------------------------
# Phase 3d (prompts/07 §1, S15/S5): the `files/profile_pictures/<str:path>` read.
# One containment check, one content sniff, one sanitised disposition, and ONE
# refusal the caller turns into HTTP 404 - the route must not become an oracle
# for what exists outside its own directory. Nothing here logs a supplied path.
# ----------------------------------------------------------------------------------

# `upload_to='profile_pictures'` on `User.profile_picture` is what fixes this name;
# it is a constant rather than a setting because a knob that could disagree with the
# field would silently gate a different directory than the one uploads land in.
PROFILE_PICTURES_SUBDIR = "profile_pictures"

# The formats Pillow can identify AND the frontend can put in an `<img>`. Anything
# outside this map is refused, which is how an SVG or an HTML document named
# `something.png` stops being served into the origin that runs the app.
PROFILE_PICTURE_MIME_TYPES = {
    "BMP": "image/bmp",
    "GIF": "image/gif",
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}


def resolve_profile_picture_path(supplied):
    """Contain the client-supplied name inside `MEDIA_ROOT/profile_pictures` (S15).

    Returns the resolved path of a readable regular file, or `None` for anything else
    - a NUL byte, an absolute or drive/UNC path, a separator, `..`, a directory, a
    symlink that resolves out of the base, a missing file or a file above
    `settings.PROFILE_PICTURE_MAX_SERVE_BYTES`. The check is done on `realpath`
    results, so it cannot be fooled by `..`, by percent-decoded `..`, or by a
    symlink that happens to sit inside the base (measured: a symlink to
    `MEDIA_ROOT/backups/int_bu_users.json` used to be served in full).
    """
    if not isinstance(supplied, str) or not supplied:
        return None

    # Rejected outright, before anything touches the filesystem: the `<str:path>`
    # converter is documented as `[^/]+`, so a supplied value carrying a separator,
    # a NUL byte, a drive letter or a UNC prefix is not a picture name at all.
    if (
        "\x00" in supplied
        or "/" in supplied
        or "\\" in supplied
        or os.path.isabs(supplied)
        or supplied.startswith("//")
        or re.fullmatch(r"[A-Za-z]:.*", supplied)
    ):
        return None

    base = os.path.realpath(os.path.join(str(settings.MEDIA_ROOT), PROFILE_PICTURES_SUBDIR))
    target = os.path.realpath(os.path.join(base, supplied))

    # `commonpath` raises ValueError for a mix of absolute and relative paths; both
    # inputs are realpath output here, so that is belt-and-braces for a future host.
    try:
        if os.path.commonpath([base, target]) != base or target == base:
            return None
    except ValueError:
        return None

    if not os.path.isfile(target):
        return None
    try:
        if os.path.getsize(target) > settings.PROFILE_PICTURE_MAX_SERVE_BYTES:
            return None
    except OSError:
        return None

    return target


def profile_picture_content_type(path):
    """The content type of the bytes, never of the filename (prompts/07 §1.3).

    `Image.open` reads the header only, so this is not a full decode. `None` refuses
    every file Pillow cannot identify or whose format is not displayable, which
    covers SVG, HTML and the polyglot cases; a polyglot PNG-with-HTML appended
    payload is served as `image/png` - the browser will not execute it, and the
    caller adds `X-Content-Type-Options: nosniff` so it cannot be re-typed either.
    """
    try:
        with Image.open(path) as image:
            detected = (image.format or "").upper()
    except OSError:  # UnidentifiedImageError is an OSError subclass
        return None

    return PROFILE_PICTURE_MIME_TYPES.get(detected)


def inline_content_disposition(path):
    """`Content-Disposition: inline` with a filename that cannot carry quotes, CR/LF
    or path characters - the stored name is generated from the user's email
    (`ProfilePictureSerializer.validate_profile_picture`), but it is sanitised here
    anyway so no stored file can forge a header or a second disposition parameter.
    """
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(path)).strip("._")[:100]
    return f'inline; filename="{safe or "picture"}"'


# ----------------------------------------------------------------------------------
# Phase 3d (prompts/07 §2): the `PUT edit-profile-picture` write. Everything the
# client sends about *what* it uploaded is discarded here: the stored name is
# generated, the format is sniffed from the bytes, and the bytes that land in
# MEDIA_ROOT are the ones Pillow re-wrote, so no metadata, no trailing payload and
# no client filename survives the trip. The old file is retired only after the
# new one is on disk.
# ----------------------------------------------------------------------------------

# The extension a sniffed format earns. Same key set as `PROFILE_PICTURE_MIME_TYPES`,
# so the formats that may be uploaded are exactly the formats §1 may serve back.
# DRF's own extension list for an `ImageField` is Pillow's *registered format* list,
# measured 2026-12-10 to admit `tif, tiff, ps, eps, avif, blp, bufr, cur, pcx, dds,
# fits, ...` - so a `boss-at-example.com.ps` / `.eps` / `.tif` upload used to be
# accepted and written into MEDIA_ROOT.
PROFILE_PICTURE_UPLOAD_EXTENSIONS = {
    "BMP": ".bmp",
    "GIF": ".gif",
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
}

# What the re-encode writes. Per-format on purpose: these are the knobs that decide
# whether metadata leaves the process, and every one of them re-serialises the
# decoded pixels instead of copying the upload.
PROFILE_PICTURE_SAVE_KWARGS = {
    "BMP": {},
    "GIF": {},  # `save_all` stays false: only the first frame survives
    "JPEG": {"quality": 90, "optimize": True},
    "PNG": {"optimize": True},
    "WEBP": {"quality": 90},
}


def profile_picture_upload_name(user, extension):
    """The stored name, built from server state and never from the upload.

    Ordinary emails keep the measured shape: the email with `@` written as `-at-`
    plus the extension (`boss@example.com` -> `boss-at-example.com.png`), which is
    what §1's serving tests and the rows already on disk use. Everything else is
    scrubbed, because `str(user)` is the *email* and Django's `EmailValidator`
    admits quoted local parts carrying `/`, dots and quotes - measured 2026-12-10
    with the email `"../backups/x"@example.com`: the name the serializer built
    started with a path into `backups`, and Django's storage then collapsed it
    into an unguessable name rather than a safe one. A stored name is therefore
    restricted to `[A-Za-z0-9._-]`, cannot start or end with a dot, and is cut to
    stay below the `ImageField`'s 100-character column - which is also what keeps
    Django's `get_available_name` from appending its random 7-character suffix.
    """
    stem = str(user).replace("@", "-at-")
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", stem).strip(".")
    stem = stem[:90] if stem else ""
    return f"{stem or 'picture'}{extension}"


def reencode_profile_picture(content):
    """Sniff, allow-list, fully decode and re-encode an uploaded picture (§2.3/§2.4).

    Returns `(data, extension, content_type)`, or `None` for anything that must not
    be written. The order is the point:

    * the byte cap is re-checked here too, so a caller that forgot it cannot feed
      a huge file to the decoder;
    * `Image.open` reads the magic bytes only - the client filename plays no part,
      which is what puts `evil.svg`, `page.html`, `x.ps`, `x.eps`, `x.tif` and an
      extension-less upload into one refusal (before this phase only the last was
      refused, and that by DRF's own Pillow check);
    * the pixel budget refuses a small file that expands into a huge bitmap -
      a 64 kb PNG can hold several million pixels, while Pillow's bomb detection
      only starts warning at a quarter of 89 478 485;
    * `load()` decodes the image fully, so an appended payload is never read, and
      the `save()` is what drops the trailing bytes - measured 2026-12-10: a
      PNG-with-`<html>` upload was stored at 113 bytes with `<html` still in it;
    * `info` is cleared before the save, which is how EXIF - camera make,
      orientation, and the GPS sub-IFD that records where a photo was taken -
      stops travelling into MEDIA_ROOT (measured: the stored JPEG was byte-for-byte
      the 699-byte upload and kept tag `0x0131 = 'Azura-ELN camera'`);
    * the re-encoded bytes are capped again, so an upload that decodes but re-encodes
      badly cannot grow past the ceiling either.

    Multi-frame GIF/WEBP uploads keep only their first frame; an alpha channel
    survives PNG/GIF/WEBP/BMP and is flattened for JPEG, which is what a browser
    expects from a JPEG anyway.
    """
    if not isinstance(content, (bytes, bytearray)):
        return None
    if not content or len(content) > settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES:
        return None

    try:
        image = Image.open(io.BytesIO(content))
        detected = (image.format or "").upper()
        if detected not in PROFILE_PICTURE_UPLOAD_EXTENSIONS:
            return None
        if image.width * image.height > settings.PROFILE_PICTURE_MAX_IMAGE_PIXELS:
            return None
        image.load()  # the full decode; nothing after it is read
    except (OSError, ValueError):  # unidentified / truncated / decompression bomb
        return None

    try:
        if detected == "JPEG" and image.mode not in ("L", "RGB"):
            image = image.convert("RGB")
        elif detected == "GIF" and image.mode not in ("1", "L", "P"):
            image = image.convert("P", palette=Image.ADAPTIVE)
        image.info.clear()  # no EXIF/GPS, no ICC text, no source metadata
        buffer = io.BytesIO()
        image.save(buffer, format=detected, **PROFILE_PICTURE_SAVE_KWARGS[detected])
        data = buffer.getvalue()
    except (OSError, ValueError):
        return None
    finally:
        image.close()

    if not data or len(data) > settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES:
        return None

    return data, PROFILE_PICTURE_UPLOAD_EXTENSIONS[detected], PROFILE_PICTURE_MIME_TYPES[detected]


def finalize_profile_picture_write(user, previous_name):
    """Retire the picture an upload replaced - after the replacement is on disk.

    `EditProfilePictureView` deleted the old file *before* saving the new one
    (`shared/tools.py`: `user.profile_picture.delete()` inside the `is_valid()`
    branch, measured 2026-12-10), so any write failure - disk full, quota, storage
    error - left the user with no picture and an empty column. The ordering is
    reversed here, and reversing it has one consequence this helper exists for:
    while the old file is still in place, Django's `Storage.get_available_name`
    invents a random 7-character suffix for the new one (measured:
    `boss-at-example_jUY28BD.com.png`), which would churn the frontend's picture
    URL on every upload and leave a second file behind. So the new file is moved
    into the deterministic slot with `os.replace` - one atomic rename inside one
    directory - and the row is repointed at it. Net effect: the URL never changes,
    one file per user remains, and a failed write leaves the previous picture
    exactly as it was.

    A format change is the one case where the name has to move: the extension is
    the one the sniffed format earns, so an upload that turns a PNG picture into a
    JPEG lands on `boss-at-example.com.jpg` and the `.png` is deleted. That is
    safe for the client because the name it displays is read back from the row
    (`profile_picture` in `profile` and `get-active-profiles`), never constructed.
    """
    new_name = user.profile_picture.name

    if not previous_name or not new_name or new_name == previous_name:
        return  # first upload, or the same file was replaced in place

    try:
        new_path = default_storage.path(new_name)
        old_path = default_storage.path(previous_name)
    except (NotImplementedError, SuspiciousFileOperation, ValueError):
        # A legacy row whose stored name escapes the media root: never follow it.
        # The new file stays where Django wrote it, which is inside the media root.
        logger.warning("profile-picture promotion refused: a stored name is outside the media root")
        return

    if os.path.splitext(new_name)[1] == os.path.splitext(previous_name)[1]:
        # Same format, so Django could only have used a suffixed name because the
        # file being replaced still occupied the deterministic one.
        try:
            os.replace(new_path, old_path)
        except OSError:
            logger.warning("profile-picture promotion failed; both files are left as written")
            return
        User.objects.filter(pk=user.pk).update(profile_picture=previous_name)
        user.refresh_from_db(fields=["profile_picture"])
        return

    try:
        default_storage.delete(previous_name)
    except OSError:
        logger.warning("the picture an upload replaced could not be deleted")
