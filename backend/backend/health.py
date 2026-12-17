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
"""

import logging

from django.db import connection
from django.db.utils import Error as DatabaseError
from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_GET

logger = logging.getLogger("azura.health")


@require_GET
def healthz(request: HttpRequest) -> JsonResponse:
    """Report whether this instance can reach its database. 200 or 503, nothing else.

    `require_GET` answers every other verb with 405 before this runs, so the endpoint
    cannot be used to put load on the database by accident.
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        # Logged at ERROR with the traceback for the operator; the caller gets a fixed
        # body. `exc_info=True` keeps the driver's own message in the log, which is where
        # it belongs - not in an unauthenticated response.
        logger.exception("health event=database_unreachable")
        return JsonResponse({"status": "unavailable"}, status=503, headers={"Cache-Control": "no-store"})

    return JsonResponse({"status": "ok"}, headers={"Cache-Control": "no-store"})
