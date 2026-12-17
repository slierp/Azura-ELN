"""Read-only health probe for the deployment (Phase 7, prompts/19 §4).

**THIS IS AN ADDITIVE ENDPOINT.** `GET /healthz` did not exist before Phase 7 and is
deliberately mounted at the ROOT of the URLconf, not under `api/`. The `/api/` prefix is
the frozen contract (docs/api/*.md, and the contract tests in tests/test_*_contract.py);
adding a path there would mean editing that contract. `/healthz` sits beside it, so the
contract is untouched and nothing an existing client sees changes.

It exists so a load balancer or systemd watchdog can ask "is this instance able to serve
traffic?" without authenticating and without exercising business logic.

Design notes:

* READ-ONLY. The only statement issued is `SELECT 1`. No writes, no `INSERT`, no
  `savepoint`, no model queries - a probe that mutates would corrupt the very thing it
  is meant to measure, and a retry storm against a write path is its own outage.
* DOES NOT LEAK. A database failure returns a fixed body and a 503. The exception text,
  the host, the port and the driver error all stay in the server log; putting them in the
  response would hand an unauthenticated caller a map of the backend.
* DOES NOT CACHE. `Cache-Control: no-store`, because a proxy that cached a healthy reply
  would keep reporting healthy while the database was down, which is the exact failure the
  probe exists to surface.
* FAST. `SELECT 1` on an already-open connection. It does NOT run `migrate --check`, does
  not open a second connection, and does not touch the filesystem or the scheduler.
* BOUNDED. The statement is capped by `HEALTH_CHECK_STATEMENT_TIMEOUT_MS` and the cap is
  restored afterwards, so a wedged database is reported **unhealthy** rather than hanging,
  and a pooled connection is never left narrowed for whoever borrows it next. See
  `bounded_statement_timeout` below for why it is written the way it is.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from django.conf import settings
from django.db import connection
from django.db.utils import Error as DatabaseError
from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_GET

logger = logging.getLogger("azura.health")


@contextmanager
def bounded_statement_timeout(timeout_ms: int) -> Iterator[None]:
    """Cap the duration of whatever statement runs inside this block, then put it back.

    Four things about this are load-bearing and easy to get wrong:

    * **The old value is read, not assumed.** The restore puts back exactly what this
      session had, because `RESET` / `SET ... = DEFAULT` would put back the *server's*
      default instead: a database whose operator configured `statement_timeout` globally
      (`postgresql.conf`, `ALTER ROLE`, `ALTER DATABASE`), or a caller that had narrowed
      the session itself, would be silently un-configured by a probe that "restored" it to
      zero. Reading costs one extra statement on a probe that costs three; a health check
      that misrepresents the connection it borrows is worse than a slow one.
    * **Nothing is interpolated.** `current_setting()` / `set_config()` are ordinary
      function calls, so both the cap and the restored value travel as bind parameters.
      The alternative - PostgreSQL's own `SET` - does not accept a placeholder
      (`SET statement_timeout = $1` is a syntax error, and psycopg3 binds server-side),
      which would leave string-formatted SQL as the only option.
    * **The restore is in a `finally`.** The interesting failure mode is a database that is
      wedged rather than down: the probe's `SELECT 1` neither succeeds nor errors, it just
      does not come back. Here it comes back inside the cap as a cancelled statement -
      psycopg3's `QueryCanceled`, surfaced by Django as `django.db.utils.OperationalError`,
      i.e. a `DatabaseError`, which is what the view catches - and the session is put back
      before that propagates. That is the whole point: the probe is a health signal, not
      another victim of the outage. `tests/test_healthz.py` pins that class, because a
      cancellation of any other class would surface as a 500 instead of the 503 a watchdog
      acts on.
    * **The unit is milliseconds.** An unqualified number for `statement_timeout` is ms,
      which is why the setting carries `MS` in its name.

    A restore that itself fails means the connection is unusable, not that the database is
    healthy; it is logged and swallowed, because the caller is already returning 503 for a
    reason more worth reporting. Django discards such a connection on its next use.

    No-ops on a non-PostgreSQL backend and when `timeout_ms <= 0`, which is the documented
    way to turn the bound off.
    """
    if timeout_ms <= 0 or connection.vendor != "postgresql":
        yield
        return

    # Clamped so a mis-set env var cannot produce a cap so large it is indistinguishable
    # from no cap at all, or a negative one that the server would reject.
    cap_ms = max(1, min(int(timeout_ms), 300_000))

    # A cursor of its own, alongside the probe's: `statement_timeout` is session state, so
    # it applies to whichever cursor runs the statement.
    with connection.cursor() as gate:
        gate.execute("SELECT current_setting('statement_timeout')")
        previous = gate.fetchone()[0]
        gate.execute("SELECT set_config('statement_timeout', %s, false)", [str(cap_ms)])
        try:
            yield
        finally:
            try:
                gate.execute("SELECT set_config('statement_timeout', %s, false)", [previous])
            except DatabaseError:  # pragma: no cover - only reached when the connection is dead
                logger.exception("health event=statement_timeout_restore_failed")


@require_GET
def healthz(request: HttpRequest) -> JsonResponse:
    """Report whether this instance can reach its database. 200 or 503, nothing else.

    `require_GET` answers every other verb with 405 before this runs, so the endpoint
    cannot be used to put load on the database by accident.

    The probe statement is bounded by `settings.HEALTH_CHECK_STATEMENT_TIMEOUT_MS`. That
    bounds the statement only: connecting to an unreachable host is bounded by PostgreSQL's
    `connect_timeout`, which is a `DATABASES` option and is not set here, because changing
    how the production database is dialed is a deployment decision, not a probe one.
    """
    try:
        with bounded_statement_timeout(settings.HEALTH_CHECK_STATEMENT_TIMEOUT_MS), connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        # Logged at ERROR with the traceback for the operator; the caller gets a fixed
        # body. `exc_info=True` keeps the driver's own message in the log, which is where
        # it belongs - not in an unauthenticated response.
        logger.exception("health event=database_unreachable")
        return JsonResponse({"status": "unavailable"}, status=503, headers={"Cache-Control": "no-store"})

    return JsonResponse({"status": "ok"}, headers={"Cache-Control": "no-store"})
