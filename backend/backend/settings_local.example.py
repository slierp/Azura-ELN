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
# (base64.b64encode(key.to_bytes(32, "big")), shared/assistant.py:24) and must stay an
# int. Rotating it makes all existing backups permanently unreadable.
# See the operator note in prompts/02-phase-1-settings.md §8. env: AZURA_BACKUP_ENCRYPTION_KEY
BACKUP_ENCRYPTION_KEY = 0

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
