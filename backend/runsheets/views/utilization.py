"""`get-utilization-data`: the monthly utilisation CSV (prompt 14 §6).

Moved verbatim out of `views/_legacy.py` - the last class that module held, and the
reason that module existed. Two changes, both of them repairs the prompt asks for:

* the bare `except:` around `check_authentication` is `AUTH_ERRORS`, the same tuple the
  rest of the package uses (`_base.py`): a session with no cookie is a `RuntimeError` and
  an expired or undecodable token a `jwt.PyJWTError`, so the hand-built 401 of
  `authentication_failed()` is still the answer for every one of them, and a database
  outage is now a 500 instead of a misleading "log in again";
* the twelve body keys are validated by `UtilizationRequestSerializer` before the worker
  reads them. `month`/`year` keep their pinned **404** `Insufficient input information!`
  when absent; everything else - a missing flag, `month=13`, a non-integer year - used to
  be an uncaught `KeyError`/`ValueError` **outside** the view's try block, i.e. Django's
  HTML 500, and is now a **400** carrying the app's `{"detail": ...}` envelope. Those
  inputs had no working behaviour to preserve, so nothing a client could rely on moves.

The response itself is untouched: `Response.data` is the CSV string (so the JSON renderer
wraps it in quotes and the client `json.loads`es before parsing), and an empty month is
still a 200 with an empty body and **no** `Content-Type`.
"""

import logging

from rest_framework.exceptions import NotFound, ParseError
from rest_framework.response import Response
from rest_framework.views import APIView

from shared.views import authentication_failed, check_authentication, check_authentication_staff

from ..serializers import UtilizationRequestSerializer
from ..utilization import UtilizationWorker
from ._base import AUTH_ERRORS

logger = logging.getLogger("azura.runsheets")

#: The one refusal the serializer can produce. The app's envelope is `{"detail": ...}`
#: and prompt 13 set the precedent for a validation refusal on this app: **400** with a
#: sentence, not a field-keyed DRF error document (`docs/api/runsheets.md` §14.2).
#:
#: `ParseError`, not `ValidationError`: DRF's `ValidationError.__init__` wraps a bare
#: string in a list, which would render `["Invalid report input!"]` and break the
#: envelope. `ParseError` keeps it a string, so the body is `{"detail": "..."}` like the
#: other 400s of this app (`_base.py::require_draft`).
INVALID_REPORT_BODY = "Invalid report input!"

utilization_worker = UtilizationWorker()


class GetUtilizationData(APIView):

    def put(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        check_authentication_staff(payload)

        # Pinned first: an absent `month`/`year` is the route's 404, not the serializer's
        # 400 (`tests/test_runsheets_contract.py::MISSING_KEY_TABLE`).
        keys = ['month', 'year']

        for key in keys:
            if key not in request.data:
                raise NotFound('Insufficient input information!')

        serializer = UtilizationRequestSerializer(data=request.data)

        if not serializer.is_valid():
            logger.info("utilisation event=request_rejected fields=%s",
                        ",".join(sorted(serializer.errors)))
            raise ParseError(INVALID_REPORT_BODY)

        result = utilization_worker.process_utilization_data(serializer.validated_data)

        response = Response()
        response.status_code = 200
        response.data = result

        return response
