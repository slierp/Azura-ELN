"""Token generators (prompt 04 §3) plus the helpers that were being copy-pasted
between ``views.py``, ``tools.py`` and ``serializers.py`` (prompt 04 §5.3).

The three generators hash **byte-for-byte** what they hashed while ``text_type`` came
from ``six``: on Python 3 ``six.text_type is str``, and the golden hash inputs, digests
and tokens pinned in ``tests/test_shared_tokens.py`` were captured *before* the swap
(``docs/api/shared.md`` §7 keeps the evidence). Changing any of these hash values
would invalidate every activation, email-verification and password-reset link that
is sitting in a user's inbox, so they are frozen by tests, not by comment.
"""

import logging
import re

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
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
