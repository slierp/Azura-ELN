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

_REQUESTED_FLAVOUR = os.environ.get("AZURA_SETTINGS_FLAVOUR", "dev")
# Unknown value -> dev. Deliberately not an error: the dev flavour is what every plain
# `manage.py` invocation gets with no environment set.
FLAVOUR = {"prod": "prod", "test": "test"}.get(_REQUESTED_FLAVOUR, "dev")

if FLAVOUR == "prod":
    from backend.settings.prod import *  # noqa: F401,F403
elif FLAVOUR == "test":
    from backend.settings.test import *  # noqa: F401,F403
else:
    from backend.settings.dev import *  # noqa: F401,F403
