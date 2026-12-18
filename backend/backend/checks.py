"""Project-level Django system checks.

Wired from ``SharedConfig.ready()`` (shared/apps.py) - the documented wiring point is
"import the module that calls ``@register`` from an ``AppConfig.ready()``". ``shared``
is the app that owns the cache consumers (``shared/utils.py``: ``consume_handoff``,
``count_auth_attempt``, ``token_is_spent``), which is what this check protects.

Why this check exists (prompts/22, finding H1)
-----------------------------------------------
Since prompts/22 the ``prod`` flavour resolves ``CACHES`` to Django's ``DatabaseCache``
(uwsgi/uwsgi.ini:12 runs four workers and the cache carries cross-process auth state -
the 2FA handoff marker, the OTP attempt cap, the single-use reset marker).
``DatabaseCache`` stores entries in a database table that ``migrate`` NEVER creates: it
is created by ``manage.py createcachetable``. Without that table every cache operation
raises, which on the auth path means a 500 on ``login-otp`` - a *new* failure mode the
shared-cache change introduces, so it must fail loudly at ``manage.py check`` time
instead of at login time.

Style note prompts/22 §3 asks for
---------------------------------
Inspecting ``connection.introspection`` at check time is ONE extra catalogue query
against the default database, and only when a ``DatabaseCache`` backend is actually
configured - the ``LocMemCache`` path (dev/test) returns before a connection is opened,
so ``manage.py check`` stays DB-cheap there, as prompt 02 §6.2 established. ``manage.py
check`` already touches the database (``django.core.checks.database`` runs DB checks),
so this adds no new kind of work. The alternative the prompt offers - a
``check --deploy``-only addition - would leave a bare ``manage.py check`` green while
login 500s; degrading cache operations to *allow* with a log line is a security
decision (it turns a 500 into a silent auth bypass) and is not taken here.

Check level: ``Error`` (django.core.checks.ERROR, 40) - the level that already fails
``manage.py check`` and ``check --deploy``. The prompt's "critical Error" is read as a
hard, critical-importance Error with a remediation hint; Django's separate ``Critical``
class (level 50) exists but ``Error`` is the framework's standard "this is broken"
severity and satisfies the DoD (the command exits non-zero).
"""

from django.core.checks import Error, register

# Project-scoped id. Django's own cache checks live in the `caches.*` namespace
# (caches.E001/W002/W003, django/core/checks/caches.py); this one is deliberately
# NOT in that namespace so the two can never collide or be confused.
CHECK_ID = "azura.E001"


@register
def check_cache_table_exists(app_configs=None, **kwargs):
    """A ``DatabaseCache`` without its table is a 500 waiting for a login.

    Complain only when the configured backend is ``DatabaseCache`` **and** the table
    is absent (prompts/22 §3). ``LocMemCache`` and friends return before any
    connection is opened, so the check stays DB-cheap where no table is needed.
    """
    from django.conf import settings
    from django.core.cache.backends.db import BaseDatabaseCache
    from django.db import DatabaseError, connections
    from django.utils.module_loading import import_string

    problems = []
    # One catalogue query for the whole check, shared by every alias, and only
    # when at least one alias actually needs a table.
    table_names = None
    for alias, params in settings.CACHES.items():
        try:
            backend_cls = import_string(params.get("BACKEND", ""))
        except ImportError:
            # A bogus BACKEND string raises InvalidCacheBackendError on first use -
            # the cache layer reports that, this check does not second-guess it.
            continue
        if not issubclass(backend_cls, BaseDatabaseCache):
            continue  # LocMemCache and friends: no table, nothing to check.
        table = params.get("LOCATION", "")
        if table_names is None:
            try:
                table_names = connections["default"].introspection.table_names()
            except DatabaseError:
                # The database is unreachable: `check` must not crash on it, and
                # connectivity is reported by /healthz and by the command that
                # fails next. Claiming the table is missing would mislabel it.
                return problems
        if table not in table_names:
            problems.append(
                Error(
                    f"The '{alias}' cache uses {params['BACKEND']}, but its table "
                    f"{table!r} does not exist in the default database.",
                    hint=(
                        "Run 'python manage.py createcachetable' against the deployment "
                        "database. This is NOT a migration - 'migrate' will never create "
                        "the table (docs/deployment.md §11). Until it exists, every cache "
                        "operation raises, so login-otp answers 500."
                    ),
                    id=CHECK_ID,
                )
            )
    return problems
