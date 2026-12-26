"""
E2E flavour - throwaway-database runs for the frontend live suite (prompt 12 §A).

An additive sibling of test.py: it keeps everything the dev flavour gives a
browser (DEBUG, CORS for http://localhost:4200 with credentials, the
settings_local.py host/user/password and cookie literals) and replaces **only**
the database NAME, so `manage.py` can be pointed at a per-run
`azura_fe_e2e_*` database without touching the developer database.

Why this module exists: `settings_local.py` re-assigns DATABASES wholesale
(backend prompts/03 §8), so `AZURA_DB_NAME` alone cannot redirect the backend -
the env var is read in base.py but overwritten by settings_local afterwards.
This module is imported *after* dev.py (and therefore after settings_local),
so its spread-and-replace is the last word on the name and preserves every
other key (including a TEST entry, if one is ever set).

Run with:
    DJANGO_SETTINGS_MODULE=backend.settings.e2e \
    AZURA_E2E_DB_NAME=azura_fe_e2e_<run> \
        .venv/bin/python manage.py ...

The harness (frontend/e2e/stack.mjs) owns the lifecycle and guards the name:
it must match ^azura_fe_e2e_[a-z0-9_]+$ and never be one of the forbidden
real databases (localhostdb, azura_scratch, azura_prodcopy, ...).
"""

from backend.settings.dev import *

# Self-describing flavour label (same convention as test.py).
FLAVOUR = "e2e"

# Only the NAME changes: host/user/password (and any TEST entry) come from the
# dev flavour / settings_local chain untouched.
DATABASES = {
    **DATABASES,
    "default": {
        **DATABASES["default"],
        "NAME": env("AZURA_E2E_DB_NAME", "azura_fe_e2e_local"),
    },
}
