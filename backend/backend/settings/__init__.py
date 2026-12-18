"""
Settings entry point - the shim that replaces the old flat ``backend/settings.py``.

A package and a module are interchangeable to the import system as long as this
``__init__.py`` exports the settings, so ``DJANGO_SETTINGS_MODULE = 'backend.settings'``
keeps working everywhere it is already written:

    manage.py:9              os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
    backend/wsgi.py:14       same
    backend/asgi.py:14       same
    pyproject.toml:6         DJANGO_SETTINGS_MODULE = "backend.settings"   (pytest-django)
    uwsgi/uwsgi.ini          no DJANGO_SETTINGS_MODULE at all; it loads
                             wsgi-file = .../backend/wsgi.py, which sets it

Select a flavour with the AZURA_SETTINGS_FLAVOUR environment variable:

    dev    (default) backend/settings/dev.py
    prod             backend/settings/prod.py    - fails fast on missing env
    test             backend/settings/test.py

``FLAVOUR`` is exported so tests and diagnostics can assert which one was picked. It
reports the flavour that is **actually in effect**: an unrecognised value such as
``AZURA_SETTINGS_FLAVOUR=prodd`` silently gets the dev settings, and it would be worse
still for diagnostics to echo the typo back as if it had been honoured.
"""

import os
import sys

from django.core.exceptions import ImproperlyConfigured

# Prompt 24 (H4): the interpreter floor. The host runs 3.14.4; this is what the *code*
# requires, not what the host happens to be. The same floor is declared for the tooling
# in pyproject.toml ([tool.ruff] target-version = "py313") and for operators in
# docs/deployment.md §2 - the three must agree. Checked here because this is the earliest
# point every entry point passes through (manage.py / wsgi.py / asgi.py resolve this
# module, and pytest imports it as the parent package of backend.settings.test), so a
# too-old server fails with one readable message instead of a SyntaxError three frames
# deep in a dependency. See prompts/24-sub-quality-python-floor.md.
PYTHON_FLOOR = (3, 13)


def _ensure_python_floor(version_info=None):
    """Raise ImproperlyConfigured when this interpreter is below PYTHON_FLOOR.

    ``version_info`` is a parameter so tests can exercise the refusal without
    downgrading the host interpreter; the module-level call below passes nothing and
    reads the real ``sys.version_info``.
    """
    version = sys.version_info if version_info is None else version_info
    if tuple(version[:2]) < PYTHON_FLOOR:
        floor = ".".join(str(part) for part in PYTHON_FLOOR)
        running = ".".join(str(part) for part in version[:3])
        raise ImproperlyConfigured(
            f"Azura-ELN requires Python >= {floor}; this interpreter is {running}. "
            "See docs/deployment.md §2 (Requirements)."
        )


_ensure_python_floor()

_REQUESTED_FLAVOUR = os.environ.get("AZURA_SETTINGS_FLAVOUR", "dev")
# Unknown value -> dev. Deliberately not an error: the dev flavour is what every plain
# `manage.py` invocation gets with no environment set.
FLAVOUR = {"prod": "prod", "test": "test"}.get(_REQUESTED_FLAVOUR, "dev")

if FLAVOUR == "prod":
    from backend.settings.prod import *
elif FLAVOUR == "test":
    from backend.settings.test import *
else:
    from backend.settings.dev import *
