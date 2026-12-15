"""Not-yet-split views: `get-utilization-data` only.

Prompt 13 §6 moved the six step classes to `views/steps.py`, the two note views to
`views/notes.py` and `GetRunsheetData` to `views/data.py`, verbatim. What is left here
is `GetUtilizationData` plus its worker reference; prompt 14 takes both to
`views/utilization.py`, and this module must not exist after that (the plan in
`docs/runsheets-split-plan.md` §3).

The report's own defects are prompt 14's: the sample-amount column is always 0
(`steps['amount'].iat[index] = ...` writes into a copy, and the surrounding
`try/except: pass` swallows it - pinned by
`tests/test_runsheets_contract.py::test_get_utilization_data_sample_amount_is_always_zero`).
"""

from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from shared.views import authentication_failed, check_authentication, check_authentication_staff

from ..utils import UtilizationWorker

utilization_worker = UtilizationWorker()


class GetUtilizationData(APIView):

    def put(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        keys = ['month','year']

        for key in keys:
            if not key in request.data:
                raise NotFound('Insufficient input information!')

        result = utilization_worker.process_utilization_data(request.data)

        response = Response()
        response.status_code = 200
        response.data = result

        return response
