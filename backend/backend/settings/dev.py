"""
Development flavour - the default when AZURA_SETTINGS_FLAVOUR is unset.

DEBUG on, every host accepted, CORS limited to the local Angular dev server, and mail
printed to the console instead of sent (there is no SMTP server on a workstation, and
the old flat settings had no email configuration at all - see base.py).

`manage.py check --deploy` is EXPECTED to warn in this flavour (no HSTS, no SSL
redirect, insecure SECRET_KEY, DEBUG True). Those warnings are what prod.py fixes.
"""

from backend.settings.base import *

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = True

# Dev only: accept any Host header so the API is reachable from another machine on the
# LAN without editing settings. prod.py refuses to start without an explicit list.
ALLOWED_HOSTS = ["*"]

# B6: the modern name for the old `CORS_ORIGIN_WHITELIST` (see base.py for the
# measurement of what django-cors-headers 4.9.0 actually did with the old name).
CORS_ALLOWED_ORIGINS = env_list(
    "AZURA_CORS_ALLOWED_ORIGINS",
    [
        "http://localhost:4200",
        "http://127.0.0.1:4200",
    ],
)

# Nothing leaves the machine in dev; set AZURA_EMAIL_BACKEND to point at a real relay.
EMAIL_BACKEND = env("AZURA_EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")

# Cache: dev keeps base.py's LocMemCache on purpose (prompts/22 §2.2). The shared
# DatabaseCache is a prod-flavour concern - the auth budgets it carries only need to be
# one-per-deployment where several workers run - and requiring a cache table for
# `runserver` would be a downgrade with no security upside.

INTERNAL_IPS = ["127.0.0.1"]

# Last word again: a settings_local.py DEBUG / ALLOWED_HOSTS / CORS choice must survive
# this module's `from .base import *`.
try:  # noqa: SIM105 - pinned as ast.Try by tests/test_settings.py (prompts/02 4.2)
    from backend.settings_local import *
except ImportError:
    pass
