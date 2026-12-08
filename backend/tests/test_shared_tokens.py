"""Phase 3a §3.1-3.4: the `six` -> `str` swap and the Django 6.1 token API, pinned.

The values in ``GOLDEN_HASHES`` / ``GOLDEN_TOKENS`` were captured from
``shared/utils.py`` **while it still built the hash input with ``six.text_type``**
(the probe is gone; its dump is ``.tmp/token_golden.json``). ``shared/utils.py``
now calls plain ``str``. On Python 3 ``six.text_type is str``, so both spellings
hand ``salted_hmac`` the same ``str`` - and the asserts below are the proof: if the
swap had changed a single byte of the hash input, ``make_token()`` would return a
different string and this file would fail.

That matters more than a style fix would suggest: the hash input decides the token
inside activation, email-verification and password-reset **links that are already
sitting in users' inboxes**. A different hash value would invalidate them all.

Findings that prompt 04 asks to be *reported* (05 fixes them) are guarded here so
they cannot drift unnoticed:

* Django 6.1.4 keeps ``_make_hash_value(self, user, timestamp)`` and returns a
  ``str``, so the three overrides still match the installed API.
* ``make_token`` / ``check_token`` are instance methods of
  ``PasswordResetTokenGenerator``, which in 6.1 derives only from ``object``;
  ``_make_token_with_timestamp`` gained an explicit ``secret`` argument that the
  overrides never touch.
* ``check_token`` compares with ``constant_time_compare`` (and walks
  ``SECRET_KEY`` fallbacks); all three call sites in ``shared/views.py`` go through
  ``check_token``, never ``==``.
"""

import inspect
from pathlib import Path

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.test import override_settings
from django.utils.http import int_to_base36

from shared.utils import (email_token_generator, password_token_generator,
                          token_generator)

REPO = Path(__file__).resolve().parent.parent

FAKE_PK = "11111111-2222-3333-4444-555555555555"
FAKE_EMAIL = "someone@example.com"

# Seconds since 2001-01-01 at capture time; its base36 form is the `c0bq57` prefix
# of every golden token below.
TIMESTAMP = 726141211

GOLDEN_HASHES = {
    # TokenGenerator: str(is_active) + str(pk) + str(timestamp)
    "token": "False" + FAKE_PK + str(TIMESTAMP),
    # EmailTokenGenerator: str(email_verified) + str(pk) + str(timestamp)
    "email": "False" + FAKE_PK + str(TIMESTAMP),
    # PasswordTokenGenerator: str(email) + str(pk) + str(timestamp)
    "password": FAKE_EMAIL + FAKE_PK + str(TIMESTAMP),
}

GOLDEN_TOKENS = {
    # Provenance only: these three strings are what the probe observed at capture
    # time. `SECRET_KEY` is deployment-local - `env("AZURA_SECRET_KEY", "")`
    # (backend/settings/base.py:63) overridden by the gitignored
    # backend/settings_local.py - so the digests are machine-specific and are not
    # re-derivable on another checkout. They are kept here to pin the *shape* of a
    # token and the captured timestamp, never the digest.
    "token": "c0bq57-9451666599b92c56dbdc584a7981efff",
    "email": "c0bq57-9451666599b92c56dbdc584a7981efff",
    "password": "c0bq57-020d88e17b430c3c689c9fcc36f46e56",
}


class FakeUser:
    """The stand-in the capture used: enough attributes for the three hash inputs.

    Deliberately not a model instance - hashing must not need a database, and
    these generators only read the attributes named in their hash value.
    """

    def __init__(self, is_active=False, email_verified=False, email=FAKE_EMAIL):
        self.pk = FAKE_PK
        self.is_active = is_active
        self.email_verified = email_verified
        self.email = email
        self.password = "not-read-by-these-overrides"
        self.last_login = None


def test_hash_inputs_are_byte_identical_to_the_six_implementation():
    """Prompt 04 §3.1: prove the hash is unchanged, *then* `six` may be dropped."""
    user = FakeUser()

    assert token_generator._make_hash_value(user, TIMESTAMP) == GOLDEN_HASHES["token"]
    assert email_token_generator._make_hash_value(user, TIMESTAMP) == GOLDEN_HASHES["email"]
    assert password_token_generator._make_hash_value(user, TIMESTAMP) == GOLDEN_HASHES["password"]

    for generator in (token_generator, email_token_generator, password_token_generator):
        value = generator._make_hash_value(user, TIMESTAMP)
        # `salted_hmac` must still receive a str, and the concatenation order
        # (no separators) is part of the frozen value.
        assert isinstance(value, str)
        assert not any(char in value for char in (" ", "|", "\n"))


def test_token_digest_is_deterministic_for_a_given_secret():
    """Full pipeline for a *fixed* secret: hash input -> salted_hmac ->
    base36 timestamp + every other character of the hex digest.

    `SECRET_KEY` is deployment-local (`env("AZURA_SECRET_KEY", "")` in
    backend/settings/base.py:63, overridden by the gitignored
    backend/settings_local.py), so the digest the probe captured at
    capture time cannot be re-derived on another checkout; pinning it would
    be machine-dependent. What is reproducible - and what the ``six`` -> ``str``
    swap could possibly change - is the hash input (pinned in the test above)
    plus the deterministic mapping from hash input to digest, which is what
    this test checks with an explicitly supplied secret.
    """
    user = FakeUser()

    first = token_generator._make_token_with_timestamp(user, TIMESTAMP, "fixed-test-secret")
    second = token_generator._make_token_with_timestamp(user, TIMESTAMP, "fixed-test-secret")
    assert first == second, "same inputs must produce the same token"

    timestamp_part, digest = first.split("-")
    assert timestamp_part == int_to_base36(TIMESTAMP)
    assert len(digest) == 32, "`hexdigest()[::2]` halves the digest"

    # A different secret moves the digest, so the secret really is in the chain.
    other = token_generator._make_token_with_timestamp(user, TIMESTAMP, "another-secret")
    assert other != first
    assert other.split("-")[0] == timestamp_part

    # The same hash input feeds all three generators when their flags agree.
    assert (
        token_generator._make_token_with_timestamp(user, TIMESTAMP, "fixed-test-secret")
        == email_token_generator._make_token_with_timestamp(user, TIMESTAMP, "fixed-test-secret")
    )

    for captured in GOLDEN_TOKENS.values():
        captured_timestamp_part, captured_digest = captured.split("-")
        assert captured_timestamp_part == int_to_base36(TIMESTAMP)
        assert len(captured_digest) == 32

    # A live token round-trips through the same (process-local) secret.
    live = token_generator.make_token(user)
    assert token_generator.check_token(user, live) is True


def test_key_salt_and_algorithm_are_the_django_defaults():
    """`salted_hmac` salt and algorithm are part of the frozen token, so pin them.

    Django 6.x removed `settings.DEFAULT_HASHING_ALGORITHM` (it was always
    `sha256` for token generation), so the value is pinned literally here: if a
    Django upgrade changes the default, these tokens change with it and this test
    says so loudly.
    """
    assert token_generator.key_salt == (
        "django.contrib.auth.tokens.PasswordResetTokenGenerator"
    )
    assert token_generator.algorithm == "sha256"

    for other in (email_token_generator, password_token_generator):
        assert other.key_salt == token_generator.key_salt
        assert other.algorithm == token_generator.algorithm


def test_activation_and_verification_tokens_coincide_when_the_flags_coincide():
    """A finding, pinned: `TokenGenerator` hashes `is_active` and
    `EmailTokenGenerator` hashes `email_verified`. While both flags hold the same
    value the two generators produce byte-identical tokens, so an activation link
    and a verification link are interchangeable for that user state. Prompt 05 §auth
    decides what to do about it; this test only pins today's behaviour."""
    user = FakeUser()

    assert GOLDEN_HASHES["token"] == GOLDEN_HASHES["email"]
    assert token_generator.make_token(user) == email_token_generator.make_token(user)

    diverged = FakeUser(is_active=True, email_verified=False)
    assert token_generator.make_token(diverged) != email_token_generator.make_token(diverged)


def test_django_6_1_token_generator_api_still_matches_the_overrides():
    """Prompt 04 §3.2, measured against the installed Django 6.1.4."""
    assert str(inspect.signature(PasswordResetTokenGenerator._make_hash_value)) == (
        "(self, user, timestamp)"
    )
    assert str(inspect.signature(PasswordResetTokenGenerator.make_token)) == "(self, user)"
    assert str(inspect.signature(PasswordResetTokenGenerator.check_token)) == "(self, user, token)"
    # 6.x passes the secret into _make_token_with_timestamp explicitly; the
    # overrides do not touch that method, so they keep working.
    assert str(inspect.signature(PasswordResetTokenGenerator._make_token_with_timestamp)) == (
        "(self, user, timestamp, secret)"
    )
    # In 6.1 the class derives only from object (no BaseTokenGenerator), and
    # Django's own `_make_hash_value` still returns a str - returning a str from
    # these overrides is therefore still the right shape.
    assert PasswordResetTokenGenerator.__mro__ == (PasswordResetTokenGenerator, object)
    base_hash_source = inspect.getsource(PasswordResetTokenGenerator._make_hash_value)
    assert 'f"{user.pk}{user.password}{login_timestamp}{timestamp}{email}"' in base_hash_source


def test_tokens_are_compared_in_constant_time_at_every_call_site():
    """Prompt 04 §3.4: today every comparison goes through `check_token`."""
    assert "constant_time_compare" in inspect.getsource(PasswordResetTokenGenerator.check_token)

    views_source = (REPO / "shared" / "views.py").read_text(encoding="utf-8")
    assert views_source.count(".check_token(user, token)") == 3  # activate, verify, reset

    offenders = [
        line.strip()
        for line in views_source.splitlines()
        if "token" in line and "check_token" not in line and "token_generator" not in line
        and "==" in line
    ]
    assert not offenders, f"direct token comparison found: {offenders}"


def test_activating_a_user_invalidates_its_activation_token():
    """Prompt 04 §3.3: hashing `is_active` is what makes the token single-use."""
    inactive = FakeUser(is_active=False)
    token = token_generator.make_token(inactive)

    assert token_generator.check_token(inactive, token) is True
    assert token_generator.check_token(FakeUser(is_active=True), token) is False


def test_password_reset_token_follows_the_user_mutable_email_field():
    """Prompt 04 §3.3 finding: `email` can be edited, which rotates the token and
    breaks an in-flight reset link; changing it is prompt 05's decision."""
    user = FakeUser(email=FAKE_EMAIL)
    token = password_token_generator.make_token(user)

    assert password_token_generator.check_token(user, token) is True
    assert password_token_generator.check_token(FakeUser(email="renamed@example.com"), token) is False


def test_password_reset_timeout_setting_rejects_old_tokens():
    """`check_token` enforces `PASSWORD_RESET_TIMEOUT` itself, not the views."""
    user = FakeUser()
    token = token_generator.make_token(user)

    assert token_generator.check_token(user, token) is True
    with override_settings(PASSWORD_RESET_TIMEOUT=-1):
        assert token_generator.check_token(user, token) is False


