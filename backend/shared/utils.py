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
import logging
import re
import time

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core import signing
from django.core.cache import cache
from django.core.mail import EmailMessage
from rest_framework.exceptions import APIException

from .models import Globals

# The `azura` logger configured in backend/settings/base.py (Phase 1).
logger = logging.getLogger("azura")


class TokenGenerator(PasswordResetTokenGenerator):

    def _make_hash_value(self, user, timestamp):
        return (str(user.is_active)+str(user.pk)+str(timestamp))


class EmailTokenGenerator(PasswordResetTokenGenerator):

    def _make_hash_value(self, user, timestamp):
        return (str(user.email_verified)+str(user.pk)+str(timestamp))


class PasswordTokenGenerator(PasswordResetTokenGenerator):

    def _make_hash_value(self, user, timestamp):
        return (str(user.email)+str(user.pk)+str(timestamp))


token_generator = TokenGenerator()
email_token_generator = EmailTokenGenerator()
password_token_generator = PasswordTokenGenerator()


def get_globals():
    """The single `Globals` row (pk=1) — the idiom that was inlined six times.

    Raises `Globals.DoesNotExist` when the row is missing, exactly like the inline
    query it replaces, so every call site keeps its own handler and its own response.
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

    pattern = '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Z|a-z]{2,}$'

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
    with open(template_path, "rt") as template_file:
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
    except: # REFUSED narrowing - see docs/api/shared.md §8
        raise APIException('Email dispatch failed!')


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
    except Exception as error: # a database outage must not open the 2FA gate
        logger.info("auth event=globals_row_unreadable detail=%s decision=enforce_2fa",
                    type(error).__name__)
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
        payload = signing.loads(blob, salt=settings.AUTH_HANDOFF_SALT,
                                max_age=settings.AUTH_HANDOFF_MAX_AGE)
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

    `LocMemCache` is per-process (see `backend/settings/base.py` above the
    `CACHES` block), so on `uwsgi` with 4 workers this budget is per-worker. The
    counter is deliberately **logging-only** for `login` (§3.3: throttling needs a
    new dependency, which is the user's call) and enforced only for the OTP
    handoff (§3.0).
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
    logger.info("auth event=login_failure user=%s ip=%s reason=%s attempts=%s",
                code, request_ip(request), reason, attempts)
    if attempts == settings.AUTH_LOGIN_FAILURE_LIMIT:
        logger.info("auth event=login_failures_exceeded user=%s ip=%s limit=%s",
                    code, request_ip(request), settings.AUTH_LOGIN_FAILURE_LIMIT)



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

