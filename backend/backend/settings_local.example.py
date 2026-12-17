"""
TEMPLATE - copy to ``backend/settings_local.py`` and fill in, never commit the copy.

    cp backend/settings_local.example.py backend/settings_local.py

``backend/settings_local.py`` is imported last by every settings module (base.py and each
flavour), so its values win over both the flavour defaults and the AZURA_* environment
variables. It is git-ignored by line 9 of the repository .gitignore
(``backend/backend/settings_local.py``, relative to the git root one level above this
workspace); confirm with::

    git check-ignore -v backend/settings_local.py

Every value below is a PLACEHOLDER, not a working value. The same keys can also be
supplied as environment variables (listed in each comment) - use whichever your
deployment tooling is better at.
"""

# S1 - generate with:
#   python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
# env: AZURA_SECRET_KEY
SECRET_KEY = "put-the-real-secret-key-here"

# Cookie values the auth views compare against (names stay in base.py - they are wire
# protocol the Angular client hard-codes). env: AZURA_COOKIE_VALUE / _STAFF / _ADMIN
COOKIE_VALUE = "put-the-real-cookie-value-here"
COOKIE_VALUE_STAFF = "put-the-real-staff-cookie-value-here"
COOKIE_VALUE_ADMIN = "put-the-real-admin-cookie-value-here"

# NEVER generate a fresh value for an existing deployment: every archive under
# backend/files/backups/ is Fernet-decrypted with a key derived from this integer
# (base64.urlsafe_b64encode(key.to_bytes(32, "big")), _fernet_key_bytes in shared/backup.py)
# and must stay an int. Rotating it makes all existing backups permanently unreadable
# unless the previous value is also listed in the version list below.
# See the operator note in prompts/02-phase-1-settings.md §8. env: AZURA_BACKUP_ENCRYPTION_KEY
BACKUP_ENCRYPTION_KEY = 0

# prompts/06 §1.3: older key integers to keep ACCEPTING when reading archives, so a
# rotation can be done without downtime (write with the new key, read with both, re-encrypt,
# then shrink the list). Comma-separated; documented in docs/backup-rotation.md.
# env: AZURA_BACKUP_ENCRYPTION_KEY_VERSIONS
# BACKUP_ENCRYPTION_KEY_VERSIONS = [0, 1]     # example only - use real key integers

# prompts/06 §1.2: archives are JSON now; true keeps the labelled legacy reader alive
# for archives written before the switch. env: AZURA_BACKUP_ALLOW_LEGACY_PICKLE
# BACKUP_ALLOW_LEGACY_PICKLE = True

# prompts/06 §1.1: how far an archive is allowed to expand when it is unpacked.
# env: AZURA_BACKUP_MAX_UNCOMPENDED_BYTES
# BACKUP_MAX_UNCOMPENDED_BYTES = 500 * 1024 * 1024

# prompts/06 §3.3: add the job state to the status endpoint's body. Off until you have
# checked that the frontend tolerates the extra key. env: AZURA_BACKUP_STATUS_INCLUDES_STATE
# BACKUP_STATUS_INCLUDES_STATE = False

# prompts/07 §1: what files/profile_pictures/<str:path> may serve. MAX_SERVE_BYTES is a
# hard byte cap on the served file (keep it above the 64 kb the upload serializer accepts
# or existing pictures stop displaying); CACHE_MAX_AGE is the `Cache-Control: private,
# max-age=…` lifetime. env: AZURA_PROFILE_PICTURE_MAX_SERVE_BYTES /
# AZURA_PROFILE_PICTURE_CACHE_MAX_AGE
# PROFILE_PICTURE_MAX_SERVE_BYTES = 1024 * 1024
# PROFILE_PICTURE_CACHE_MAX_AGE = 3600

# prompts/07 §2: the upload side of the same file. MAX_UPLOAD_BYTES is what
# `PUT edit-profile-picture` accepts (64 kb is the value the serializer has always
# enforced; the picture is re-encoded with Pillow before it is written, so what lands
# in MEDIA_ROOT is never bigger than this either). MAX_IMAGE_PIXELS is the decode budget
# of that re-encode: a small file can expand into a huge bitmap. The two request-body
# ceilings below were never set in this project (Django's 2 621 440 default governed),
# which is why they are named here. env: AZURA_FILE_UPLOAD_MAX_MEMORY_SIZE /
# AZURA_DATA_UPLOAD_MAX_MEMORY_SIZE / AZURA_PROFILE_PICTURE_MAX_UPLOAD_BYTES /
# AZURA_PROFILE_PICTURE_MAX_IMAGE_PIXELS
# FILE_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024
# DATA_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
# PROFILE_PICTURE_MAX_UPLOAD_BYTES = 64 * 1024
# PROFILE_PICTURE_MAX_IMAGE_PIXELS = 4 * 1000 * 1000


# Development database. The dev server for this project is 192.168.2.25:5432
# (PostgreSQL 18.6) - see prompts/00-CONTEXT.md §2/§9; `localhostdb` exists there with
# no migrations applied. env: AZURA_DB_NAME / _USER / _PASSWORD / _HOST / _PORT / _ENGINE
#
# NOTE (prompts/03 §8): assigning DATABASES here replaces the dict wholesale, so it also
# drops the "TEST" entry that backend/settings/test.py derives from AZURA_TEST_DB_NAME.
# Merging instead is not possible from this file: it is imported last, into its own
# namespace, and importing base to recover the dict would be a circular import (base.py
# imports this file). tests/conftest.py re-applies the TEST name on every pytest run,
# which is what keeps a test session off the database named below.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "localhostdb",
        "USER": "postgres",
        "PASSWORD": "put-the-real-database-password-here",
        "HOST": "192.168.2.25",
        "PORT": "",
    }
}

# Optional overrides - uncomment what you need.
#
# ALLOWED_HOSTS = ["azura.example.com"]              # prod.py refuses to start without it
# CORS_ALLOWED_ORIGINS = ["https://azura.example.com"]
# EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
# EMAIL_HOST = "smtp.example.com"
# EMAIL_PORT = 587
# EMAIL_HOST_USER = "azura@example.com"
# EMAIL_HOST_PASSWORD = "put-the-real-smtp-password-here"
# EMAIL_USE_TLS = True
# ADMIN_EMAIL = "azura@example.com"                  # DEFAULT_FROM_EMAIL derives from this
# DOMAIN = "azura.example.com"
# AZURA_SECURE_PROXY_SSL_HEADER is env-only: "X-Forwarded-Proto,https"
# AZURA_SECURE_PROXY_SSL_HEADER is env-only: "X-Forwarded-Proto,https"

# Auth hardening (Phase 3b). These are env-only, like AZURA_SECURE_PROXY_SSL_HEADER:
# backend/settings/base.py reads them through env(), so set them in the environment
# rather than uncommenting here. The defaults are the values the code was measured with.
#
#   AZURA_AUTH_HANDOFF_SALT              salt of the 2FA handoff token (default "azura.2fa-handoff")
#   AZURA_AUTH_HANDOFF_MAX_AGE           seconds a handoff token stays valid (default 300)
#   AZURA_AUTH_OTP_MAX_ATTEMPTS          OTP attempts per user per window (default 10)
#   AZURA_AUTH_LOGIN_FAILURE_LIMIT       failed logins per user per window before the log event
#   AZURA_AUTH_ATTEMPT_WINDOW            window of both counters, seconds (default 3600)
#   AZURA_AUTH_LOGIN_COOKIE_MAX_AGE      access-token lifetime (default 28800)
#   AZURA_AUTH_AUTO_LOGIN_COOKIE_MAX_AGE auto-login cookie lifetime (default 2419200)
#   AZURA_AUTH_COOKIE_SECURE             "false" turns the Secure flag off (dev only)
#   AZURA_AUTH_SINGLE_USE_RESET_TOKEN    "true" burns a reset link after one use (default false)


# Report timezone (Phase 5, prompts/14 §3.3). Env-only, like the knobs above:
# backend/settings/base.py reads it through env(). This is the zone the
# `get-utilization-data` report computes its month window in when `Globals`
# cannot resolve one - a missing row, an out-of-range table index, or a
# resolved name that is not a zone on this host. Every fallback is logged.
#
#   AZURA_DEFAULT_TIMEZONE              fallback IANA zone (default "Europe/Amsterdam")

# Scheduler resource selection (Phase 6b, prompts/16 §5, defect C23). Env-only.
# Which qualified resource the scheduler assigns when several are available for
# the same step. "uuid_sorted" (the default) keeps today's behaviour: the
# np.intersect1d choice is the lexicographically smallest UUID, which is
# arbitrary for UUID4 keys. "previous_id" orders the qualified list by
# Tool.previous_id (then name) and picks the first available resource in that
# order - stable and explainable, but it WILL change production schedules, so
# it is opt-in until the switch is approved.
#
#   AZURA_SCHEDULER_RESOURCE_ORDER      "uuid_sorted" (default) or "previous_id"


# Health probe statement cap (Phase 7, prompts/19 §4; prompts/19 review follow-up).
# Env-only. `GET /healthz` caps how long its `SELECT 1` may run, so a database that is
# wedged rather than down is reported unhealthy instead of leaving the probe hanging
# until uwsgi's `harakiri = 1800` kills the worker ninety seconds later. The cap is put
# back after the probe (`SET statement_timeout = DEFAULT`), so a pooled connection is
# never left narrowed. Set it from your watchdog's own probe timeout minus a margin.
#
#   AZURA_HEALTH_CHECK_STATEMENT_TIMEOUT_MS   milliseconds, 0 disables the bound (default 100)
