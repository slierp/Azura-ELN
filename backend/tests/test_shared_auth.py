"""Phase 3b auth suite (prompts/05-sub-shared-auth.md §4).

Two halves, deliberately:

* **Frozen behaviour** — every status code and body the auth views already answer stays
  exactly as measured on this checkout (values were captured with a throwaway probe,
  `tests/test_zz_measure.py`, now deleted; the numbers below are what it printed).
  `tests/test_shared_contract.py` covers the 353 anonymous cells; this file covers the
  half that needs a user row, a `Globals(pk=1)` row and real tokens.
* **What prompt 05 closes** — §3.0 the forgeable 2FA handoff token, §3.7 the
  `None`-user 500s and `verify_exp`, §3.0/§3.3 the attempt counters, §3.1 token expiry
  and replay, §3.4 cookie attributes, §3.8 no credentials in logs.

The §3.0 evidence is `test_S9_forged_handoff_is_not_authentication`: against the
pre-Phase-3b code every `login-otp` request answered **HTTP 500** (`Fernet(...)` raised
`ValueError: Fernet key must be 32 url-safe base64-encoded bytes` at `views.py:430`,
because `base64.b64encode((year+month+day).to_bytes(32,'big'))` is 44 characters), so
the branch was unreachable *while* being forgeable by anyone who can read the source.
After the fix the same request answers 403 `{"detail": "User not found!"}` with no cookie.

Nothing here asserts that a secret appears in a log line; the rule asserted is the
opposite. `azura` has `propagate: False` in `backend/settings/test.py`, so `caplog`
cannot see it — the `auth_events` fixture below attaches a handler directly.
"""

import base64
import json
import logging
import os
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, UTC

import pytest
import pyotp
from django.conf import settings
from django.core import signing
from django.test import Client
from django.test.utils import override_settings

API = "/api/"
PASSWORD = "StrongPass123!"

USER_SPECS = {
    # name, email, attribute overrides applied after the serializer saves the row
    "plain": ("aaaa", "plain@example.com", {}),
    "other": ("bbbb", "other@example.com", {}),
    "inactive": ("cccc", "inactive@example.com", {}),
    "unverified": ("dddd", "unverified@example.com", {}),
    # otp_base32 stays None so LoginView's `not superuser or otp is not None` skips 2FA
    "boss": ("eeee", "boss@example.com", {"is_superuser": True, "is_staff": True, "otp_base32": None}),
    "controller": ("ffff", "controller@example.com", {"is_staff": True}),
}


@pytest.fixture
def users():
    """Six users plus the single `Globals(pk=1)` row (§3.9: fixtures must create it)."""
    from shared.models import Globals, User
    from shared.serializers import UserSerializer

    Globals.objects.all().delete()
    Globals.objects.create(pk=1, enforce_2fa=True)

    made = {}
    for key, (name, email, overrides) in USER_SPECS.items():
        form = {"name": name, "email": email, "username": email, "password": PASSWORD}
        serializer = UserSerializer(data=form)
        assert serializer.is_valid(), serializer.errors
        user = serializer.save()  # create() forces is_active=False and hashes the password
        for attribute, value in overrides.items():
            setattr(user, attribute, value)
        user.is_active = "inactive" not in key
        user.email_verified = "unverified" not in key
        if "otp_base32" not in overrides and user.otp_base32 is None:
            user.otp_base32 = pyotp.random_base32()
        user.openid = uuid.uuid4()
        user.save()
        made[key] = user

    User.objects.filter(name="controller").update(is_staff=True)
    return made


@pytest.fixture(autouse=True)
def isolated_cache_and_log():
    """`LocMemCache` carries the attempt counters and handoff markers across tests, and
    the `azura` logger does not propagate (backend/settings/test.py), so `caplog` cannot
    see it: both are wired per test here."""
    import logging

    from django.core.cache import cache as cache_backend

    from shared.utils import logger

    cache_backend.clear()
    collected = []

    class Collector(logging.Handler):
        def emit(self, record):
            collected.append(record.getMessage())

    handler = Collector(level=logging.INFO)
    logger.addHandler(handler)
    previous_level = logger.level
    previous_propagation = logger.propagate
    logger.setLevel(logging.INFO)
    # `azura` has propagate: False in backend/settings/test.py, which is why caplog
    # alone cannot see it either; propagation is switched on for the duration of a
    # test so the capture survives a `override_settings(LOGGING=...)` reconfiguration.
    logger.propagate = True
    try:
        yield collected
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)
        logger.propagate = previous_propagation
        cache_backend.clear()


def make_user_row(name, email, **overrides):
    """Only used by tests that need a row outside the `users` fixture."""
    from shared.serializers import UserSerializer

    form = {"name": name, "email": email, "username": email, "password": PASSWORD}
    serializer = UserSerializer(data=form)
    assert serializer.is_valid(), serializer.errors
    user = serializer.save()
    for attribute, value in overrides.items():
        setattr(user, attribute, value)
    user.is_active = overrides.get("is_active", True)
    user.email_verified = overrides.get("email_verified", True)
    user.openid = uuid.uuid4()
    user.save()
    return user


def token_for(user, kind):
    """The URL-embedded token of `kind`, exactly as the email link carries it."""
    from shared.utils import email_token_generator, password_token_generator
    from shared.utils import token_generator

    generator = {"activate": token_generator, "verify": email_token_generator, "reset": password_token_generator}[kind]
    return generator.make_token(user)


def uid_of(user):
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode

    return urlsafe_base64_encode(force_bytes(user.pk))


def put(client, path, body):
    """PUT a JSON body the way the Angular client does."""
    return client.put(API + path, data=json.dumps(body), content_type="application/json")


def get(client, path):
    return client.get(API + path)


def auth_cookie(user, **claim_overrides):
    """Mint the access cookie the way `LoginMixin.make_jwt` does."""
    import jwt

    payload = {
        "id": str(user.id),
        "tag": user.name,
        "exp": (datetime.now(UTC) + timedelta(hours=8)).timestamp(),
        "stf": user.is_staff,
        "spr": user.is_superuser,
        "res": user.restrict_access,
        "acc": user.runsheet_access,
    }
    payload.update(claim_overrides)
    return {settings.HTTP_ONLY_COOKIE: jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")}


def auto_cookie(user, seconds=4 * 7 * 24 * 3600, oid=None):
    """Mint the auto-login cookie the way `make_jwt(auto_login=True)` does."""
    import jwt

    payload = {
        "oid": str(oid) if oid is not None else str(user.openid),
        "exp": (datetime.now(UTC) + timedelta(seconds=seconds)).timestamp(),
    }
    return {settings.AUTO_LOGIN_COOKIE: jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")}


def cookie_header(pairs):
    """Cookies for the test client, as a header.

    `Client.cookies[name] = value` looks obvious and is not: in this Django 6.1 /
    Python 3.14 pair the jar stores a plain `str` and `_base_environ` then raises
    `AttributeError: 'str' object has no attribute 'key'`. `Client(headers=...)`
    (Django 5.0+) is the supported spelling, so one client per cookie state.
    """
    return {"Cookie": "; ".join(f"{key}={value}" for key, value in pairs.items())}


def date_scheme_blob(user_id, day_offset=0):
    """Forge the 2FA handoff blob the way `LoginView` used to mint it (§3.0).

    Verbatim scheme: `date_int = year + month + day`, key
    `base64.b64encode(date_int.to_bytes(32, 'big'))`, `Fernet(key).encrypt(str(user.id))`.
    Measured on this host the key is 44 characters, so `Fernet` refuses it outright —
    the three candidates below are the code as written, then the two spellings an
    attacker would try after making the key legal, i.e. exactly what "anyone who can
    read the source" would send.
    """
    from cryptography.fernet import Fernet

    current = datetime.now(UTC) + timedelta(days=day_offset)
    date_int = current.year + current.month + current.day
    raw = date_int.to_bytes(32, "big")
    for key in (base64.b64encode(raw), base64.urlsafe_b64encode(raw), base64.b64encode(raw)[:32]):
        try:
            return Fernet(key).encrypt(str(user_id).encode()).decode()
        except (ValueError, TypeError):
            continue
    raise AssertionError("no Fernet-legal key is derivable from the date scheme")


# ----------------------------------------------------------------------------------
# §3.5 / §3.2 — registration, its validators, and the enumeration oracle
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_register_valid_new_user_returns_the_otp_link(users):
    client = Client(raise_request_exception=False)
    response = put(
        client,
        "register",
        {"name": "gggg", "email": "new@example.com", "username": "new@example.com", "password": PASSWORD},
    )
    assert response.status_code == 200, response.content
    body = json.loads(response.content)
    assert set(body) == {"otp_auth_url"}
    assert body["otp_auth_url"].startswith("otpauth://totp/")
    assert not response.cookies  # registration must not hand out a session


@pytest.mark.django_db
def test_register_duplicate_exact_email_or_name_answers_with_the_serializer_text(users):
    """Pinned, not fixed: §3.2's enumeration oracle + the serializer's 500 shape."""
    client = Client(raise_request_exception=False)

    response = put(
        client, "register", {"name": "zzzz", "email": "plain@example.com", "username": "zzzz", "password": PASSWORD}
    )
    assert response.status_code == 500, response.content
    assert "already exists" in response.content.decode(), response.content

    response = put(
        client, "register", {"name": "aaaa", "email": "zzzz@example.com", "username": "zzzz", "password": PASSWORD}
    )
    assert response.status_code == 500, response.content
    assert "already exists" in response.content.decode(), response.content


@pytest.mark.django_db
def test_register_case_variant_duplicate_is_a_crash_not_an_error_message(users):
    """§3.2 + the `validate_email`/`validate_name` `KeyError` trap.

    `UniqueConstraint(Lower('name'), Lower('email'))` catches `PlAin@Example.com`, the
    serializer's own handler then reaches for `initial_data['id']`, which the register
    form never sends, and the whole request turns into an HTML 500.
    """
    client = Client(raise_request_exception=False)
    response = put(
        client, "register", {"name": "PlAin", "email": "PlAin@Example.com", "username": "zzzz", "password": PASSWORD}
    )
    assert response.status_code == 500, response.content
    assert response.headers["Content-Type"].startswith("text/html"), response.content
    assert b"Server Error (500)" in response.content


@pytest.mark.django_db
def test_register_validators_are_enforced(users):
    client = Client(raise_request_exception=False)

    response = put(
        client, "register", {"name": "hhhh", "email": "weak@example.com", "username": "hhhh", "password": "weak"}
    )
    assert response.status_code == 500
    assert json.loads(response.content)["detail"] == "Password does not meet the requirements!"

    response = put(
        client, "register", {"name": "hhhh", "email": "not an email", "username": "hhhh", "password": PASSWORD}
    )
    assert response.status_code == 500
    assert json.loads(response.content)["detail"] == "Not a valid email address!"

    response = put(client, "register", {"email": "hhhh@example.com"})
    assert response.status_code == 500
    assert json.loads(response.content)["detail"] == "Invalid input!"


@pytest.mark.django_db
def test_passwords_never_leave_the_database_in_plaintext(users):
    """§3.5: every write path goes through `set_password`."""
    from django.contrib.auth.hashers import check_password as hasher_check

    from shared.serializers import UserSerializer

    for key, _spec in USER_SPECS.items():
        user = users[key]
        assert user.password != PASSWORD, key
        assert hasher_check(PASSWORD, user.password), key

    form = {"name": "iiii", "email": "written@example.com", "username": "iiii", "password": PASSWORD}
    serializer = UserSerializer(data=form)
    assert serializer.is_valid(), serializer.errors
    saved = serializer.save()
    assert saved.password != PASSWORD


@pytest.mark.django_db
def test_no_raw_password_or_token_comparison_in_the_app():
    """The §5 grep (`token\\s*==|password\\s*==`) must keep returning nothing."""
    import pathlib
    import re

    root = pathlib.Path("shared")
    pattern = re.compile(r"(password|token)\s*==")
    offenders = []
    for path in sorted(root.glob("*.py")):
        for number, line in enumerate(path.read_text().splitlines(), start=1):
            if pattern.search(line):
                offenders.append(f"{path}:{number}: {line.strip()[:80]}")
    assert not offenders, "\n".join(offenders)


@pytest.mark.django_db
def test_reset_request_answers_differently_for_existing_missing_superuser_and_controller(users):
    """§3.2 REFUSED fix — pinned here so the difference is a decision, not an accident.

    `reset-request` is an enumeration oracle for a system whose usernames are 4-character
    codes: 200 / 404 / 403-by-role. Reported and proposed in the report; the frontend may
    branch on the difference, so it stays frozen until the user says otherwise.
    """
    from django.core import mail

    client = Client(raise_request_exception=False)
    mail.outbox = []

    existing = put(client, "reset-request", {"email": "other@example.com"})
    missing = put(client, "reset-request", {"email": "nobody@example.com"})
    superuser = put(client, "reset-request", {"email": "boss@example.com"})
    controller = put(client, "reset-request", {"email": "controller@example.com"})

    assert existing.status_code == 200, existing.content
    assert missing.status_code == 404
    assert json.loads(missing.content)["detail"] == "User not found!"
    assert superuser.status_code == 403
    assert "superuser" in json.loads(superuser.content)["detail"]
    assert controller.status_code == 403
    assert "controller" in json.loads(controller.content)["detail"]
    assert len(mail.outbox) == 1


# ----------------------------------------------------------------------------------
# §3.3 / §3.4 / §3.9 — login: the four rejections, the session, the logs, the gate
# ----------------------------------------------------------------------------------

LOGIN_REJECTIONS = [
    ({"email": "nobody@example.com", "password": PASSWORD, "auto_login": False}, 403, "User account not found!"),
    ({"email": "plain@example.com", "password": "WrongPass99!", "auto_login": False}, 403, "Incorrect password!"),
    ({"email": "inactive@example.com", "password": PASSWORD, "auto_login": False}, 403, "Account not activated!"),
    (
        {"email": "unverified@example.com", "password": PASSWORD, "auto_login": False},
        403,
        "Email address not verified!",
    ),
    ({"email": None, "password": PASSWORD, "auto_login": False}, 403, "Invalid input!"),
]


@pytest.mark.django_db
def test_login_rejections_keep_their_exact_status_and_detail(users):
    """§4: "each must return exactly today's status and body keys"."""
    client = Client(raise_request_exception=False)
    for body, code, detail in LOGIN_REJECTIONS:
        response = put(client, "login", body)
        assert response.status_code == code, (body, response.content)
        assert json.loads(response.content) == {"detail": detail}, (body, response.content)
        assert not response.cookies, body


@pytest.mark.django_db
def test_login_without_a_body_is_the_same_500_as_it_was(users):
    client = Client(raise_request_exception=False)
    response = client.put(API + "login", data=b"", content_type="application/json")
    assert response.status_code == 500, response.content
    assert json.loads(response.content) == {"detail": "Invalid input!"}


@pytest.mark.django_db
def test_superuser_login_still_returns_the_session_and_its_cookies(users):
    """A superuser with no `otp_base32` skips the 2FA leg — measured 200 before and after."""
    client = Client(raise_request_exception=False)
    response = put(client, "login", {"email": "boss@example.com", "password": PASSWORD, "auto_login": False})
    assert response.status_code == 200, response.content
    assert response.content == b""
    for name in (settings.HTTP_ONLY_COOKIE, settings.COOKIE, "new_message", "expiration"):
        assert name in response.cookies, name


@pytest.mark.django_db
def test_cookie_attributes_are_deliberate_not_inherited(users):
    """§3.4: names untouched, attributes explicit."""
    client = Client(raise_request_exception=False)
    response = put(client, "login", {"email": "boss@example.com", "password": PASSWORD, "auto_login": True})
    session = response.cookies[settings.HTTP_ONLY_COOKIE]
    assert session["httponly"] is True
    assert session["samesite"] == "Strict"
    assert session["secure"] is True
    assert int(session["max-age"]) == settings.AUTH_LOGIN_COOKIE_MAX_AGE

    signal = response.cookies[settings.COOKIE]
    assert signal["httponly"] == "", "the frontend has to read the signal cookie"
    assert signal["samesite"] == "Strict"
    assert int(signal["max-age"]) == settings.AUTH_LOGIN_COOKIE_MAX_AGE

    auto = response.cookies[settings.AUTO_LOGIN_COOKIE]
    assert auto["httponly"] is True
    assert int(auto["max-age"]) == settings.AUTH_AUTO_LOGIN_COOKIE_MAX_AGE


@pytest.mark.django_db
def test_login_failures_are_logged_with_code_and_ip_but_never_a_secret(users, isolated_cache_and_log):
    """§3.3 + §3.8: log-only guard; the threshold event fires once per window."""
    client = Client(raise_request_exception=False)
    for _ in range(settings.AUTH_LOGIN_FAILURE_LIMIT):
        put(client, "login", {"email": "plain@example.com", "password": "WrongPass99!", "auto_login": False})

    events = isolated_cache_and_log
    failures = [line for line in events if "event=login_failure " in line]
    assert len(failures) == settings.AUTH_LOGIN_FAILURE_LIMIT, failures
    assert any("event=login_failures_exceeded" in line for line in events), events
    assert all("aaaa" in line for line in failures), failures  # the user code, not the email
    for line in events:
        assert PASSWORD not in line
        assert "StrongPass" not in line
        assert "otpauth://" not in line


def handoff_of(response):
    """The 2FA handoff arrives as a JSON-encoded string, quotes and all.

    `Response(handoff, status=200)` where `handoff` is a `str` renders as `"...."`:
    the frontend has always received `JSON.parse(body)` of an opaque string, so the
    wire shape survives the switch from Fernet to `django.core.signing` (§3.0).
    """
    assert response.status_code == 200, response.content
    value = json.loads(response.content)
    assert isinstance(value, str), response.content
    return value


# ----------------------------------------------------------------------------------
# §3.0 — the 2FA handoff token: forgeable, uncounted, unparseable. Every test here
# answered HTTP 500 for *every* login-otp request before the fix, because
# `Fernet(login_id_encryption_key)` raised ValueError on the date-derived key.
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_S9_forged_handoff_is_not_authentication(users, isolated_cache_and_log, caplog):
    """The §5 proof-of-concept.

    Pre-fix: this reaches the TOTP check (the password check is bypassed) and, on this
    checkout, dies inside `Fernet(...)` → HTTP 500. Post-fix: the signature is checked
    against SECRET_KEY, so a blob minted from the published date scheme is rejected before
    any user is touched and no cookie is set.
    """
    user = users["other"]
    client = Client(raise_request_exception=False)
    caplog.set_level(logging.INFO, logger="azura")

    forged = date_scheme_blob(user.id)
    live_otp = pyotp.TOTP(user.otp_base32).now()
    response = put(client, "login-otp", {"user_id": forged, "otp": live_otp, "auto_login": False})

    assert response.status_code == 403, response.content
    assert json.loads(response.content) == {"detail": "User not found!"}
    assert not response.cookies, response.content
    # Rejection is observable without leaking the token: one line per layer, no value.
    assert "event=handoff_rejected reason=bad_token" in caplog.text
    assert "event=otp_handoff_rejected" in caplog.text
    assert forged not in caplog.text


@pytest.mark.django_db
def test_S9_handoff_token_is_signed_by_the_project_key(users):
    """A handoff is a `django.core.signing` token: parseable, salted, tamper-evident."""
    user = users["other"]
    client = Client(raise_request_exception=False)
    response = put(client, "login", {"email": "other@example.com", "password": PASSWORD, "auto_login": False})
    assert response.status_code == 200, response.content
    blob = handoff_of(response)
    assert " " not in blob  # one opaque string under the `user_id` key

    payload = signing.loads(blob, salt=settings.AUTH_HANDOFF_SALT, max_age=settings.AUTH_HANDOFF_MAX_AGE)
    assert payload == {"uid": str(user.id)}

    tampered = blob[:-2] + ("ab" if not blob.endswith("ab") else "cd")
    answer = put(
        client, "login-otp", {"user_id": tampered, "otp": pyotp.TOTP(user.otp_base32).now(), "auto_login": False}
    )
    assert answer.status_code == 403
    assert json.loads(answer.content) == {"detail": "User not found!"}


@pytest.mark.django_db
def test_S9_handoff_token_expires(users):
    """The blob is only good for `AUTH_HANDOFF_MAX_AGE`; the old one was bound to one UTC
    day, so a flow started at 23:59 failed after midnight."""
    user = users["other"]
    client = Client(raise_request_exception=False)
    blob = handoff_of(put(client, "login", {"email": "other@example.com", "password": PASSWORD, "auto_login": False}))

    with override_settings(AUTH_HANDOFF_MAX_AGE=-1):
        response = put(
            client, "login-otp", {"user_id": blob, "otp": pyotp.TOTP(user.otp_base32).now(), "auto_login": False}
        )
    assert response.status_code == 403
    assert json.loads(response.content) == {"detail": "User not found!"}


@pytest.mark.django_db
def test_missing_Globals_row_enforces_2FA_instead_of_opening_the_gate(users):
    """§3.9: `LoginView` used to reach the same branch through a bare `except:`."""
    from shared.models import Globals
    from shared.utils import globals_enforce_2fa

    Globals.objects.filter(pk=1).delete()
    assert globals_enforce_2fa() is True

    client = Client(raise_request_exception=False)
    response = put(client, "login", {"email": "plain@example.com", "password": PASSWORD, "auto_login": False})
    assert response.status_code == 200, response.content
    assert not response.cookies, response.content
    payload = signing.loads(handoff_of(response), salt=settings.AUTH_HANDOFF_SALT)
    assert payload["uid"] == str(users["plain"].id)


@pytest.mark.django_db
def test_S9_handoff_token_buys_exactly_one_otp_attempt(users):
    """One handoff per password check: brute-forcing the 6-digit code needs a fresh login
    each time, which puts the password check back into the loop."""
    user = users["other"]
    client = Client(raise_request_exception=False)
    blob = handoff_of(put(client, "login", {"email": "other@example.com", "password": PASSWORD, "auto_login": False}))

    first = put(client, "login-otp", {"user_id": blob, "otp": "000000", "auto_login": False})
    assert first.status_code == 403
    assert json.loads(first.content) == {"detail": "Two-factor authentication not verified!"}

    replay = put(client, "login-otp", {"user_id": blob, "otp": pyotp.TOTP(user.otp_base32).now(), "auto_login": False})
    assert replay.status_code == 403
    assert json.loads(replay.content) == {"detail": "User not found!"}
    assert not replay.cookies


@pytest.mark.django_db
def test_S9_otp_attempts_are_capped_per_user_per_hour(users, isolated_cache_and_log):
    """§3.0: the counter is per user, per `AUTH_ATTEMPT_WINDOW`, held in the cache.

    `signing.dumps` signs value+timestamp, so two `login` calls inside the same second
    mint byte-identical handoffs; the sleep keeps the handoffs distinct so the *cap*,
    not the single-use marker, is what each iteration trips on.
    """
    from time import sleep

    client = Client(raise_request_exception=False)

    with override_settings(AUTH_OTP_MAX_ATTEMPTS=2):
        for attempt in range(3):
            blob = handoff_of(
                put(client, "login", {"email": "other@example.com", "password": PASSWORD, "auto_login": False})
            )
            response = put(client, "login-otp", {"user_id": blob, "otp": "000000", "auto_login": False})
            assert response.status_code == 403
            assert json.loads(response.content) == {"detail": "Two-factor authentication not verified!"}, (
                attempt,
                response.content,
            )
            if attempt < 2:
                sleep(1.1)

    assert any("event=otp_attempts_exceeded" in line for line in isolated_cache_and_log), isolated_cache_and_log


@pytest.mark.django_db
def test_S9_handoff_and_current_otp_complete_the_login(users):
    """The 2FA leg still works end to end, which it did not before the fix."""
    user = users["other"]
    client = Client(raise_request_exception=False)
    blob = handoff_of(put(client, "login", {"email": "other@example.com", "password": PASSWORD, "auto_login": True}))

    response = put(client, "login-otp", {"user_id": blob, "otp": pyotp.TOTP(user.otp_base32).now(), "auto_login": True})
    assert response.status_code == 200, response.content
    assert settings.HTTP_ONLY_COOKIE in response.cookies
    assert settings.AUTO_LOGIN_COOKIE in response.cookies


# ----------------------------------------------------------------------------------
# §3.7 / §3.9 — auto-login: cookie states, the unknown-openid 500, the 2FA gate
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_auto_login_cookie_states_are_frozen(users):
    """Measured pre and post: no cookie, undecodable cookie, expired cookie."""
    plain_client = Client(raise_request_exception=False)
    response = plain_client.put(API + "auto-login", data=json.dumps({}), content_type="application/json")
    assert response.status_code == 500, response.content
    assert json.loads(response.content) == {"detail": "No token present!"}

    junk_client = Client(
        raise_request_exception=False, headers=cookie_header({settings.AUTO_LOGIN_COOKIE: "not-a-jwt"})
    )
    response = junk_client.put(API + "auto-login", data=json.dumps({}), content_type="application/json")
    assert response.status_code == 403, response.content
    assert json.loads(response.content) == {"detail": "Token not valid!"}

    expired_client = Client(
        raise_request_exception=False, headers=cookie_header(auto_cookie(users["plain"], seconds=-60))
    )
    response = expired_client.put(API + "auto-login", data=json.dumps({}), content_type="application/json")
    assert response.status_code == 403, response.content
    assert json.loads(response.content) == {"detail": "Token is expired!"}


@pytest.mark.django_db
def test_auto_login_unknown_openid_no_longer_raises_attribute_error(users):
    """§3.7: the decode's `except:` did not cover the `user.is_active` check below it.

    Measured before the fix: HTTP 500 HTML. Now the response this endpoint already
    uses for "that token does not belong to a user we can log in".
    """
    client = Client(raise_request_exception=False, headers=cookie_header(auto_cookie(users["plain"], oid=uuid.uuid4())))
    response = client.put(API + "auto-login", data=json.dumps({}), content_type="application/json")
    assert response.status_code == 403, response.content
    assert json.loads(response.content) == {"detail": "User not found!"}
    assert not response.cookies


@pytest.mark.django_db
def test_auto_login_openid_2fa_against_enforce_2fa(users):
    """§4 + §3.9: the combinations of `openid_2fa` and `Globals.enforce_2fa`.

    One client per cookie state, because `Client(headers=...)` is the spelling that
    survives this Django/Python pair (see `cookie_header`).
    """
    from shared.models import Globals

    header = cookie_header(auto_cookie(users["plain"]))

    Globals.objects.filter(pk=1).update(enforce_2fa=True)
    users["plain"].openid_2fa = False
    users["plain"].save()
    denied = Client(raise_request_exception=False, headers=header)
    response = denied.put(API + "auto-login", data=json.dumps({}), content_type="application/json")
    assert response.status_code == 403, response.content
    assert json.loads(response.content) == {"detail": "Two-factor authentication not verified for automatic login!"}
    assert not response.cookies

    users["plain"].openid_2fa = True
    users["plain"].save()
    allowed = Client(raise_request_exception=False, headers=header)
    response = allowed.put(API + "auto-login", data=json.dumps({}), content_type="application/json")
    assert response.status_code == 200, response.content
    assert settings.HTTP_ONLY_COOKIE in response.cookies

    Globals.objects.filter(pk=1).update(enforce_2fa=False)
    users["plain"].openid_2fa = False
    users["plain"].save()
    off = Client(raise_request_exception=False, headers=header)
    response = off.put(API + "auto-login", data=json.dumps({}), content_type="application/json")
    assert response.status_code == 200, response.content

    # and a missing Globals row fails closed, as it already did through the `except:`
    Globals.objects.filter(pk=1).delete()
    missing = Client(raise_request_exception=False, headers=header)
    response = missing.put(API + "auto-login", data=json.dumps({}), content_type="application/json")
    assert response.status_code == 403
    assert json.loads(response.content) == {"detail": "Two-factor authentication not verified for automatic login!"}


@pytest.mark.django_db
def test_activate_valid_then_replayed_then_foreign_then_expired(users):
    """§4: four cases on dormant rows.

    The borrowed and expired halves need a user who is *still* dormant, because
    `ActivateView` answers "Account is already active." as soon as the row is active,
    before it ever looks at the token.
    """
    dormant = users["inactive"]
    other_dormant = make_user_row("jjjj", "dormant2@example.com", is_active=False)
    client = Client(raise_request_exception=False)
    token = token_for(dormant, "activate")

    borrowed = get(client, f"activate/{uid_of(other_dormant)}/{token}")
    assert borrowed.status_code == 200, borrowed.content
    assert b"already been used or is invalid" in borrowed.content.lower(), borrowed.content

    with override_settings(PASSWORD_RESET_TIMEOUT=-1):
        stale = token_for(dormant, "activate")
        response = get(client, f"activate/{uid_of(dormant)}/{stale}")
    assert response.status_code == 200, response.content
    assert b"already been used or is invalid" in response.content.lower(), response.content

    response = get(client, f"activate/{uid_of(dormant)}/{token}")
    assert response.status_code == 200, response.content
    dormant.refresh_from_db()
    assert dormant.is_active, "the valid token has to activate the row"

    replay = get(client, f"activate/{uid_of(dormant)}/{token}")
    assert replay.status_code == 200, replay.content
    assert b"already active" in replay.content.lower(), replay.content

    garbage = get(client, "activate/nonsense/not-a-token")
    assert garbage.status_code == 200, garbage.content
    assert b"activation failed" in garbage.content.lower(), garbage.content


@pytest.mark.django_db
def test_verify_valid_then_replayed_then_foreign_then_expired(users):
    """`verify` marks `email_verified`; it does not activate the account."""
    pending = users["unverified"]
    client = Client(raise_request_exception=False)
    token = token_for(pending, "verify")

    response = get(client, f"verify/{uid_of(pending)}/{token}")
    assert response.status_code == 302, response.content
    assert response.headers["Location"].endswith(settings.DOMAIN), response.headers["Location"]
    pending.refresh_from_db()
    assert pending.email_verified
    assert pending.is_active, "verification never activates: the row was already active"

    replay = get(client, f"verify/{uid_of(pending)}/{token}")
    assert replay.status_code == 200
    assert b"already been used or is invalid" in replay.content.lower(), replay.content

    borrowed = get(client, f"verify/{uid_of(users['plain'])}/{token}")
    assert borrowed.status_code == 200
    assert b"already been used or is invalid" in borrowed.content.lower()

    with override_settings(PASSWORD_RESET_TIMEOUT=-1):
        stale = token_for(pending, "verify")
        response = get(client, f"verify/{uid_of(pending)}/{stale}")
    assert response.status_code == 200
    assert b"already been used or is invalid" in response.content.lower()

    garbage = get(client, "verify/nonsense/not-a-token")
    assert garbage.status_code == 200
    assert b"confirmation failed" in garbage.content.lower(), garbage.content


@pytest.mark.django_db
def test_reset_password_valid_token_sets_the_new_password(users):
    """`shared/utils.py` hashes `email` into the reset token — see the §3.1 note."""
    from shared.models import Globals

    Globals.objects.filter(pk=1).update(enforce_2fa=True)
    target = users["plain"]
    client = Client(raise_request_exception=False)
    token = token_for(target, "reset")

    response = put(
        client,
        f"reset-password/{uid_of(target)}/{token}",
        {"password1": "Rotated1Strong!", "password2": "Rotated1Strong!"},
    )
    assert response.status_code == 200, response.content
    assert set(json.loads(response.content)) == {"otp_auth_url"}

    target.refresh_from_db()
    assert target.password != PASSWORD
    assert hasher_matches(target.password, "Rotated1Strong!")
    assert not hasher_matches(target.password, PASSWORD)


def hasher_matches(stored, raw):
    from django.contrib.auth.hashers import check_password

    return check_password(raw, stored)


@pytest.mark.django_db
def test_reset_password_refuses_foreign_mismatched_and_missing_fields(users):
    client = Client(raise_request_exception=False)
    target = users["plain"]
    token = token_for(target, "reset")

    mismatch = put(
        client, f"reset-password/{uid_of(target)}/{token}", {"password1": PASSWORD, "password2": "SomethingElse1!"}
    )
    assert mismatch.status_code == 500
    assert json.loads(mismatch.content) == {"detail": "Passwords are not identical!"}

    borrowed = put(
        client, f"reset-password/{uid_of(users['other'])}/{token}", {"password1": PASSWORD, "password2": PASSWORD}
    )
    assert borrowed.status_code == 500
    assert json.loads(borrowed.content) == {"detail": "Invalid password reset credentials!"}

    unknown = put(client, f"reset-password/nonsense/{token}", {"password1": PASSWORD, "password2": PASSWORD})
    assert unknown.status_code == 500
    assert json.loads(unknown.content) == {"detail": "Could not read user information!"}

    with override_settings(PASSWORD_RESET_TIMEOUT=-1):
        stale = token_for(target, "reset")
        response = put(
            client, f"reset-password/{uid_of(target)}/{stale}", {"password1": PASSWORD, "password2": PASSWORD}
        )
    assert response.status_code == 500
    assert json.loads(response.content) == {"detail": "Invalid password reset credentials!"}

    crash = put(client, f"reset-password/{uid_of(target)}/{token}", {})
    assert crash.status_code == 500
    assert crash.headers["Content-Type"].startswith("text/html"), crash.content


@pytest.mark.django_db
def test_reset_password_token_is_replayable_today_and_can_be_made_single_use(users):
    """§3.1 as pinned: the link keeps working until `PASSWORD_RESET_TIMEOUT` expires it.

    `PasswordTokenGenerator._make_hash_value` in `shared/utils.py` hashes `email`, which a
    reset does not change, so nothing consumes the token. Making it single-use is behind
    `AUTH_SINGLE_USE_RESET_TOKEN`, which defaults to today's behaviour; the strict half of
    this test is the contract risk §6 asks for.
    """
    client = Client(raise_request_exception=False)
    target = users["plain"]
    token = token_for(target, "reset")
    body = {"password1": "Rotated2Strong!", "password2": "Rotated2Strong!"}

    assert put(client, f"reset-password/{uid_of(target)}/{token}", body).status_code == 200
    replay = put(client, f"reset-password/{uid_of(target)}/{token}", body)
    assert replay.status_code == 200, replay.content

    with override_settings(AUTH_SINGLE_USE_RESET_TOKEN=True):
        fresh = token_for(target, "reset")
        assert put(client, f"reset-password/{uid_of(target)}/{fresh}", body).status_code == 200
        spent = put(client, f"reset-password/{uid_of(target)}/{fresh}", body)
        assert spent.status_code == 500
        assert json.loads(spent.content) == {"detail": "Invalid password reset credentials!"}


@pytest.mark.django_db
def test_logout_clears_the_session_cookies_and_needs_no_credentials(users):
    """§4 flow 7: session and both signal cookies; the auto-login credential is revoked.

    Pinned too that the endpoint answers 200 to an anonymous caller: a third party can
    already wipe another user's cookies. Reported, not changed — a 401 would be a
    contract change the frontend would have to absorb.

    prompts/23 §4.1 rewrote the last paragraph of this docstring. It used to say the
    `openid` itself is *kept*, and the test pinned that weakness with
    `assert users["boss"].openid is not None, "logout does not revoke the openid"`.
    H2 is fixed: logout rotates `openid` (and resets `openid_2fa`), so every
    outstanding auto-login cookie for the calling user is dead the moment they log
    out. The new assertions below are stronger — they pin the revocation, where the
    old one pinned its absence.
    """
    client = Client(raise_request_exception=False)
    login = put(client, "login", {"email": "boss@example.com", "password": PASSWORD, "auto_login": True})
    assert login.status_code == 200, login.content

    # prompts/23 §4.1: capture the credential the cookie carries, and set the 2FA
    # flag first so its reset by the rotation is observable, not vacuous.
    old_openid = users["boss"].openid
    users["boss"].openid_2fa = True
    users["boss"].save()

    sent = cookie_header({name: morsel.value for name, morsel in login.cookies.items()})
    holder = Client(raise_request_exception=False, headers=sent)
    response = holder.post(API + "logout", data=json.dumps({}), content_type="application/json")
    assert response.status_code == 200, response.content
    assert json.loads(response.content) == {"message": "success"}
    for name in (settings.HTTP_ONLY_COOKIE, settings.COOKIE):
        assert name in response.cookies, name
        assert response.cookies[name]["expires"].startswith("Thu, 01 Jan 1970")

    anonymous = Client(raise_request_exception=False)
    response = anonymous.post(API + "logout", data=json.dumps({}), content_type="application/json")
    assert response.status_code == 200
    assert json.loads(response.content) == {"message": "success"}

    # prompts/23 §4.1 — the replacement assertion (the old one, quoted above, pinned
    # that logout does NOT revoke the openid; H2 inverts it).
    users["boss"].refresh_from_db()
    assert users["boss"].openid != old_openid, "logout must revoke the auto-login credential"
    assert users["boss"].openid_2fa is False, "the rotation must not keep a 2FA factor it just destroyed"


# ----------------------------------------------------------------------------------
# H2 (prompts/23) — the auto-login credential is revoked.
#
# The four-week `AUTO_LOGIN_COOKIE` carries `User.openid` and nothing else: no
# session, no server-side record, nothing to compare against. Before this section
# existed, `openid` was never rotated, so a copied cookie survived logout AND
# password reset for its full expiry — and `openid` had no unique constraint, so
# `AutoLoginView`'s `.first()` picked arbitrarily among duplicates. Every test
# here pins one of those three facts being gone.
# ----------------------------------------------------------------------------------


@pytest.mark.django_db
def test_H2_logout_revokes_the_auto_login_cookie_end_to_end(users, isolated_cache_and_log):
    """prompts/23 §4.2: the cookie a thief copied at login is dead after the logout.

    End to end, as §4.2 requires: login(auto_login=True) -> capture the cookie ->
    prove it works -> logout with the full cookie set -> the SAME cookie is refused
    afterwards. The refusal is `AutoLoginView`'s ordinary "User not found!" (403):
    the lookup `User.objects.filter(openid=...).first()` no longer matches, so the
    cookie resolves to no one. Nothing 500s, and the auto-login cookie itself is
    never deleted by the endpoint — revocation is the rotation, not the deletion.
    """
    client = Client(raise_request_exception=False)
    login = put(client, "login", {"email": "boss@example.com", "password": PASSWORD, "auto_login": True})
    assert login.status_code == 200, login.content
    auto_value = login.cookies[settings.AUTO_LOGIN_COOKIE].value

    # The cookie works before the logout (boss skips the 2FA leg entirely).
    thief = Client(raise_request_exception=False, headers=cookie_header({settings.AUTO_LOGIN_COOKIE: auto_value}))
    before = thief.put(API + "auto-login", data=json.dumps({}), content_type="application/json")
    assert before.status_code == 200, before.content

    # The same cookie set the legitimate browser carries: session + auto-login.
    holder = Client(
        raise_request_exception=False,
        headers=cookie_header({name: morsel.value for name, morsel in login.cookies.items()}),
    )
    logout = holder.post(API + "logout", data=json.dumps({}), content_type="application/json")
    assert logout.status_code == 200, logout.content
    assert json.loads(logout.content) == {"message": "success"}
    # The endpoint still deletes the session cookies and leaves the auto-login one
    # alone; its revocation is the rotation below, not a Set-Cookie on this response.
    for name in (settings.HTTP_ONLY_COOKIE, settings.COOKIE):
        assert name in logout.cookies, name

    after = thief.put(API + "auto-login", data=json.dumps({}), content_type="application/json")
    assert after.status_code == 403, after.content
    assert json.loads(after.content) == {"detail": "User not found!"}
    assert not after.cookies
    assert any("event=auto_login_unknown_openid" in line for line in isolated_cache_and_log), isolated_cache_and_log
    assert any("event=openid_rotated reason=logout" in line for line in isolated_cache_and_log), isolated_cache_and_log


@pytest.mark.django_db
def test_H2_password_reset_revokes_the_auto_login_cookie(users, isolated_cache_and_log):
    """prompts/23 §4.3: completing a reset ends the outstanding auto-login sessions.

    `reset-password` is where "lost my account" lands, and the standard expectation
    is that the change ends existing sessions. Before H2 it ended none of the
    auto-login kind: the password changed, the four-week cookie kept working.

    (`users` already fixes `Globals(pk=1, enforce_2fa=True)`, so the reset takes
    the main path: fresh otp QR back, 200.)
    """
    target = users["plain"]
    old_openid = target.openid
    target.openid_2fa = True  # so the flag reset is observable, not vacuous
    target.save()
    stolen = auto_cookie(target)  # the cookie copied at the original auto-login

    client = Client(raise_request_exception=False)
    token = token_for(target, "reset")
    response = put(
        client,
        f"reset-password/{uid_of(target)}/{token}",
        {"password1": "Rotated3Strong!", "password2": "Rotated3Strong!"},
    )
    # enforce_2fa=True takes the main path: 200 with the fresh otp QR.
    assert response.status_code == 200, response.content

    target.refresh_from_db()
    assert target.openid != old_openid, "reset-password must rotate the openid"
    assert target.openid_2fa is False, "the rotation must not keep a 2FA factor it just destroyed"

    thief = Client(raise_request_exception=False, headers=cookie_header(stolen))
    after = thief.put(API + "auto-login", data=json.dumps({}), content_type="application/json")
    assert after.status_code == 403, after.content
    assert json.loads(after.content) == {"detail": "User not found!"}
    assert any("event=openid_rotated reason=password_reset" in line for line in isolated_cache_and_log), (
        isolated_cache_and_log
    )


@pytest.mark.django_db
def test_H2_anonymous_logout_rotates_nothing(users):
    """prompts/23 §4.4: the anonymous caller still gets 200 — and nobody is revoked.

    The endpoint has no auth guard and answers 200 to anyone (pinned above, and a
    contract change the frontend would have to absorb). With H2 the view rotates
    whoever the presented credential belongs to; with no credential there is
    nobody, so the rotation is a no-op and the response is unchanged. No user row
    moves.
    """
    from shared.models import User

    before = {key: (user.openid, user.openid_2fa) for key, user in users.items()}

    anonymous = Client(raise_request_exception=False)
    response = anonymous.post(API + "logout", data=json.dumps({}), content_type="application/json")
    assert response.status_code == 200
    assert json.loads(response.content) == {"message": "success"}

    for key, user in users.items():
        row = User.objects.get(pk=user.pk)
        assert (row.openid, row.openid_2fa) == before[key], key


@pytest.mark.django_db
def test_H2_two_users_cannot_hold_the_same_openid(users):
    """prompts/23 §4.5: the database — not `.first()` picking arbitrarily — decides.

    Before `shared/migrations/0003` the column was unindexed and non-unique, so two
    rows could carry one openid and `AutoLoginView`'s `User.objects.filter(openid=
    ...).first()` would silently pick one. The unique constraint makes the second
    insert fail at the database, which is the only layer that can hold the line
    across four uwsgi workers.
    """
    from django.db import IntegrityError, transaction

    from shared.models import User

    shared_openid = uuid.uuid4()
    User.objects.create(
        name="u1x", email="u1x@example.com", username="u1x@example.com", password="unused", openid=shared_openid
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(
            name="u2x",
            email="u2x@example.com",
            username="u2x@example.com",
            password="unused",
            openid=shared_openid,
        )


@pytest.mark.django_db
def test_H2_openid_column_carries_a_unique_index():
    """prompts/23 §4.6: the sequential scan is gone — proven by introspection, not EXPLAIN.

    Introspection was chosen over an `EXPLAIN` probe deliberately, as §4.6 asks: at
    fixture scale the planner may prefer a sequential scan on a handful-row table,
    so an EXPLAIN assertion can pass by accident (planner mood) or fail for reasons
    that have nothing to do with the index. The fact being pinned is "the column
    carries a unique index", and PostgreSQL's own catalog answers that exactly.
    (`connection.introspection.get_indexes` — the spelling the prompt suggests — no
    longer exists in Django 6.1; `get_constraints` is its replacement and reports
    the same facts.)
    """
    from django.db import connection

    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, "shared_user")

    unique_on_openid = [name for name, info in constraints.items() if info["columns"] == ["openid"] and info["unique"]]
    assert unique_on_openid, f"no unique index on shared_user.openid; constraints: {constraints}"


# ----------------------------------------------------------------------------------
# H1 (prompts/22 §4.3) - the auth budgets are ONE budget per DEPLOYMENT, not per worker
#
# uwsgi/uwsgi.ini:12 runs four workers. Before prompts/22 the cache was LocMemCache
# (per-process) in every flavour, so the 2FA handoff marker, the OTP attempt cap and
# the single-use reset marker were each effectively multiplied by the worker count.
# The `prod` flavour now resolves to DatabaseCache (backend/settings/prod.py); these
# tests prove the sharing, and prove - honestly - that the same shape FAILS against
# LocMemCache across a real process boundary.
# ----------------------------------------------------------------------------------

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The "worker B" half of the cross-process proof: a FRESH Python process that runs
# `consume_handoff(blob)` and prints its verdict. True  = it ACCEPTED the blob, i.e.
# the marker the parent spent did NOT cross the process boundary (the defect, on
# LocMemCache); False = it REFUSED it, i.e. the marker crossed (what DatabaseCache
# buys). The DatabaseCache variant rebuilds the connection from the same params the
# parent used, pointed at the pytest test database (the child inherits
# settings_local's SOURCE database, so NAME is repointed at TEST["NAME"] - which
# tests/conftest.py pins from AZURA_TEST_DB_NAME before any of this runs).
_H1_FRESH_WORKER_CODE = """
import os
import sys

sys.path.insert(0, os.environ["AZURA_REPO_ROOT"])
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings.test")
import django

django.setup()

import shared.utils

if os.environ.get("AZURA_H1_DB_CACHE"):
    import json

    from django.conf import settings
    from django.core.cache.backends.db import DatabaseCache

    database = settings.DATABASES["default"]
    database["NAME"] = database["TEST"]["NAME"]
    shared.utils.cache = DatabaseCache(
        os.environ["AZURA_H1_TABLE"], json.loads(os.environ["AZURA_H1_PARAMS"])
    )

print("@@SPENT@@", shared.utils.consume_handoff(os.environ["AZURA_H1_BLOB"]))
"""


def _h1_run_fresh_worker(blob, db_cache=None):
    """Run `consume_handoff(blob)` in a fresh process; return its verdict (True = accepted).

    `db_cache=None` -> the child uses the default LocMemCache (the dev/test flavour);
    a `(table, params)` tuple -> the child rebuilds a DatabaseCache connection from
    the same params, pointed at the pytest test database.
    """
    env = dict(os.environ)
    env["AZURA_REPO_ROOT"] = REPO
    env["AZURA_H1_BLOB"] = blob
    if db_cache is not None:
        table, params = db_cache
        env["AZURA_H1_DB_CACHE"] = "1"
        env["AZURA_H1_TABLE"] = table
        env["AZURA_H1_PARAMS"] = json.dumps(params)
    result = subprocess.run(
        [sys.executable, "-c", _H1_FRESH_WORKER_CODE],
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, f"the fresh worker failed:\n{result.stderr}"
    verdicts = [line for line in result.stdout.splitlines() if line.startswith("@@SPENT@@")]
    assert verdicts, f"the fresh worker printed no verdict:\n{result.stdout}\n{result.stderr}"
    return verdicts[-1].split()[-1] == "True"


@pytest.mark.django_db
def test_H1_databasecache_shares_the_auth_budget_across_connections(monkeypatch):
    """§4.3: write the handoff marker through one database-backed connection, refuse through the other.

    The two connections are built the way `caches.create_connection` builds them -
    `backend_cls(location, params)` - constructed twice, which IS two independent
    connections from the same database-backed params. (This Django's
    `CacheHandler.create_connection` takes only the alias and reads CACHES from
    settings, so the three-arg form prompts/22 §4.3 sketches does not exist here;
    constructing `DatabaseCache(table, params)` is the equivalent, measured against
    django/core/cache/__init__.py:43-53.) All three cache consumers are covered:
    the handoff marker, the OTP attempt counter and the reset-token marker.
    """
    from django.core.cache.backends.db import DatabaseCache
    from django.core.management import call_command

    import shared.utils

    table = "azura_cache_h1_test"
    call_command("createcachetable", table)  # DDL inside the test transaction; rolled back after
    params = {"TIMEOUT": 300, "KEY_PREFIX": "azura-h1-test"}
    worker_a = DatabaseCache(table, params)
    worker_b = DatabaseCache(table, params)

    blob = "h1-blob-" + uuid.uuid4().hex

    # consume_handoff: the one-attempt marker for the 2FA handoff (shared/utils.py).
    monkeypatch.setattr(shared.utils, "cache", worker_a)
    assert shared.utils.consume_handoff(blob) is True
    monkeypatch.setattr(shared.utils, "cache", worker_b)
    assert shared.utils.consume_handoff(blob) is False, (
        "worker B must see the marker worker A spent - that is what DatabaseCache buys"
    )

    # count_auth_attempt: the counter behind AUTH_OTP_MAX_ATTEMPTS.
    monkeypatch.setattr(shared.utils, "cache", worker_a)
    assert shared.utils.count_auth_attempt("otp", "h1-user") == 1
    monkeypatch.setattr(shared.utils, "cache", worker_b)
    assert shared.utils.count_auth_attempt("otp", "h1-user") == 2

    # token_is_spent: the single-use password-reset marker.
    monkeypatch.setattr(shared.utils, "cache", worker_a)
    assert shared.utils.token_is_spent("h1-reset-token") is False
    monkeypatch.setattr(shared.utils, "cache", worker_b)
    assert shared.utils.token_is_spent("h1-reset-token") is True


def test_H1_locmemcache_lets_a_second_process_replay_a_spent_handoff():
    """The other half of §4.3, done honestly: the same shape FAILS against LocMemCache.

    Two LocMemCache connections inside ONE process DO share - LocMemCache keeps its
    entries in a process-global dict - so an in-process "second worker" cannot
    demonstrate the defect; the honest probe is a real second process (which is also
    why the DatabaseCache proof below runs a real second process). No database is
    involved: LocMemCache never touches one. This test would fail if LocMemCache ever
    gained cross-process sharing - it pins the defect that prompts/22 fixes.
    """
    import shared.utils

    blob = "h1-locmem-" + uuid.uuid4().hex
    # This process is "worker A": it spends the one-attempt marker through the
    # default LocMemCache - the backend dev and test run on.
    assert shared.utils.consume_handoff(blob) is True

    # "Worker B" is a fresh process: it must NOT see the marker, i.e. it accepts the
    # replay. That is the defect prompts/22 closes for prod.
    assert _h1_run_fresh_worker(blob) is True, (
        "a fresh process must not see the parent's LocMemCache marker - if this ever "
        "changes, the H1 story in docs/ledger.md §8 needs rewriting"
    )


@pytest.mark.django_db(transaction=True)
def test_H1_databasecache_marker_crosses_a_real_second_process(monkeypatch):
    """§4.3's point, observed: two PROCESSES see one budget on DatabaseCache.

    `transaction=True` so the marker the parent writes is COMMITTED (no atomic
    wrapper) and therefore visible to the child process - the point of the change is
    that four uwsgi workers share one state, and no single-process cache test can
    show that. The cache table is not a model table, so pytest-django's post-test
    flush does not touch it; the scratch rows are cleaned up inside the test.
    """
    from django.core.cache.backends.db import DatabaseCache
    from django.core.management import call_command

    import shared.utils

    table = "azura_cache_h1_test"
    params = {"TIMEOUT": 300, "KEY_PREFIX": "azura-h1-test"}
    call_command("createcachetable", table)  # committed DDL (transaction=True: no atomic wrapper)
    cache_conn = DatabaseCache(table, params)
    monkeypatch.setattr(shared.utils, "cache", cache_conn)
    blob = "h1-cross-process-" + uuid.uuid4().hex
    assert shared.utils.consume_handoff(blob) is True  # "worker A" spends it; COMMITTED

    # "Worker B": a real second process, same table, same params. It must REFUSE.
    assert _h1_run_fresh_worker(blob, db_cache=(table, params)) is False, (
        "the second process must see the marker worker A spent - that is what "
        "DatabaseCache buys across the four uwsgi workers (uwsgi/uwsgi.ini:12)"
    )
    cache_conn.clear()  # keep the scratch table tidy (it outlives this test)
