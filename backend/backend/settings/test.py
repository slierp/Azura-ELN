"""
Test flavour - ``AZURA_SETTINGS_FLAVOUR=test``.

Cheap and sealed off from the outside world: MD5 password hashing (PBKDF2 at 870k
iterations makes any auth test CPU-bound), locmem email so nothing can reach the
network, and console-only logging so a test run does not leave log files behind.

No fail-fast guards here, unlike prod.py: a test run must not depend on the deployment
environment. ``pyproject.toml`` deliberately still pins
``DJANGO_SETTINGS_MODULE = "backend.settings"`` (prompts/02 §4.3 requires that value to
keep working), so the dev flavour is what pytest gets by default; opt into this one with
``AZURA_SETTINGS_FLAVOUR=test``.

Phase 2 (prompt 03) is where the scratch database gets wired in: set
``AZURA_TEST_DB_NAME`` and never let a test run point at ``localhostdb``.
"""

from backend.settings.base import *

# Self-describing flavour label. pyproject.toml names this module directly for pytest,
# which bypasses the shim in backend/settings/__init__.py that sets FLAVOUR for every
# other entry point, so a test run can still report which flavour it used.
FLAVOUR = "test"

DEBUG = False

# Tests hit the test client by name/localhost only; no wildcard needed.
ALLOWED_HOSTS = ["*"]

CORS_ALLOWED_ORIGINS = env_list("AZURA_CORS_ALLOWED_ORIGINS", [])

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

# Nothing may leave the process during a test run.
EMAIL_BACKEND = env("AZURA_EMAIL_BACKEND", "django.core.mail.backends.locmem.EmailBackend")

# Keep the settings object's DB config intact but give the scratch database an explicit
# name when the operator asks for one (None -> Django's own "test_<NAME>" convention).
DATABASES["default"]["TEST"] = {"NAME": env("AZURA_TEST_DB_NAME", None)}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "azura-test",
        "KEY_PREFIX": "azura-test",
    }
}

# Console only, and quieter: the request/error noise is asserted in the test itself.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"azura": {"format": "%(levelname)s %(name)s %(message)s"}},
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "azura",
            "level": env("AZURA_LOG_LEVEL", "WARNING"),
        },
    },
    "root": {"handlers": ["console"], "level": env("AZURA_LOG_LEVEL", "WARNING")},
    "loggers": {
        "azura": {"handlers": ["console"], "level": env("AZURA_LOG_LEVEL_APP", "INFO"), "propagate": False},
    },
}

# Last word to the local overrides, as in every other flavour.
try:  # noqa: SIM105 - pinned as ast.Try by tests/test_settings.py (prompts/02 4.2)
    from backend.settings_local import *
except ImportError:
    pass
