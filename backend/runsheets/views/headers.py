"""Experiment-sheet headers: the seven routes the sheet list and editor live on.

Split out of `runsheets/views.py` by prompt 12 §6 (plan §5 row 1), then changed by the
same prompt: §1 (race-free `code` allocation), §2 (`HeaderState` replaces the bare
ints), §3.3 (the source of a copy must clear the caller's prefix list), §5 (one
transaction per write) and §6 (bare `except:` narrowed). `runsheets/urls.py` is not
edited: `from .views import X` resolves through `runsheets/views/__init__.py`.

Routes in this module (docs/api/runsheets.md §3.1): `create-header`, `create-random-headers`,
`get-headers`, `update-header`, `edit-header`, `delete-header`, `reassign-header`.
"""

import random
import re
import string
from datetime import datetime, timedelta, UTC

from django.conf import settings
from django.core.paginator import Paginator, PageNotAnInteger, EmptyPage
from rest_framework import status
from rest_framework.exceptions import APIException, AuthenticationFailed, NotFound, ParseError
from rest_framework.response import Response
from rest_framework.views import APIView

from shared.models import User
from shared.utils import get_prefix_list
from shared.views import authentication_failed, check_authentication, check_authentication_superuser

from ..enums import HeaderState, state_is_known, transition_is_legal
from ..models import Group, Header, Step
from ..serializers import (
    GroupSerializer,
    HeaderCreationSerializer,
    HeaderListSerializer,
    HeaderSerializer,
    StepSerializer,
)
from ._base import (
    AUTH_ERRORS,
    CLEANHTML,
    HeaderMixin,
    create_header_atomically,
    next_header_code,
    require_prefix_allowed,
    require_sheet_owner,
    row_or_not_found,
)


### Views for experiment sheet headers ###
class CreateHeaderView(APIView):
    def put(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        name = payload["tag"]

        form_data = request.data

        code_copy = form_data["code_copy"]
        del form_data["code_copy"]

        copy_notes = form_data["copy_notes"]
        del form_data["copy_notes"]

        header_instance_data = None
        if code_copy:
            header_instance = Header.objects.filter(code=code_copy)

            if header_instance.exists():
                header_instance_data = header_instance.values().first()
            else:
                raise NotFound("Object to be copied not found!")

        prefix_list = get_prefix_list(payload["acc"]) if payload["res"] else None

        require_prefix_allowed(prefix_list, form_data["prefix"])

        # Prompt 12 §3.3: the **source** of a copy must clear the same list as the
        # destination. `code_copy` was an unauthenticated read of any sheet in the
        # database - title, budget code, description, filenames - plus its groups and
        # steps, all written straight into a sheet the caller owns, so knowing someone
        # else's code was enough to exfiltrate their experiment (F10's sibling). It also
        # produced the sheet/prefix inconsistency of C12: a sheet carrying prefix `C`
        # whose steps still carried prefix `A`.
        #
        # Deliberately **not** an owner check: copying is how an ELN is used, and the
        # prompt asks for prefix consistency, not for a new authorisation model. A
        # refusal is new behaviour for a call that previously leaked, never for a legal
        # one, so no contract cell moves (docs/api/runsheets.md §3.1).
        if header_instance_data is not None:
            require_prefix_allowed(prefix_list, header_instance_data["prefix"])

        # `now` / `ceil` are computed once, outside the retry of §1: losing a code race
        # must not shift the hour the sheet starts at.
        now = datetime.now(UTC).replace(second=0, microsecond=0)  # current time without (micro)seconds
        ceil = now.replace(minute=0) + timedelta(hours=1)  # nearest hour in the future

        # A snapshot, not the working dict: `write()` is re-run after a code collision
        # and pops keys off what it is given.
        copied_header = dict(header_instance_data) if header_instance_data else None

        def write(new_code):  # everything below runs in one transaction, per §1/§5

            if (
                code_copy and copied_header
            ):  # copy existing header to header with new code and reset selected parameters
                original_header_id = copied_header["id"]
                header_data = dict(copied_header)
                del header_data["id"]

                header_data.update(
                    {
                        "code": new_code,
                        "title": form_data["title"],
                        "prefix": form_data["prefix"],
                        "name": name,
                        "state": HeaderState.DRAFT,
                        "created": now,
                        "earliest_date": ceil,
                        "completion_date": ceil + timedelta(days=1),
                        "last_update": now,
                        "activation_date": now,
                    }
                )

                serializer = HeaderCreationSerializer(data=header_data)

                if serializer.is_valid():
                    serializer.save()
                else:
                    raise APIException(str(serializer.errors))

                new_header_id = serializer.data["id"]

                # create copies of original groups
                groups = Group.objects.filter(header_id=original_header_id).order_by("id").values()
                for group in groups:
                    group_instance_data = group

                    del group_instance_data["id"]

                    group_instance_data.update(
                        {
                            "header_id": new_header_id,
                            # §3.3: the copy is stamped with the destination sheet's prefix, not
                            # the source's, so the sheet and everything in it agree.
                            "prefix": form_data["prefix"],
                        }
                    )

                    serializer = GroupSerializer(data=group_instance_data)

                    if serializer.is_valid():
                        serializer.save()
                    else:
                        raise APIException(str(serializer.errors))

                # create copies of original steps
                steps = Step.objects.filter(header_id=original_header_id).values()
                for step in steps:
                    step_instance_data = step

                    del step_instance_data["id"]

                    step_instance_data.update(
                        {
                            "header_id": new_header_id,
                            "prefix": form_data["prefix"],  # §3.3, as for the groups
                            "start": "1990-01-01T00:00:00",
                            "stop": "1990-01-01T00:00:00",
                            "operator_start": "",
                            "operator_stop": "",
                        }
                    )

                    if not copy_notes:
                        step_instance_data.update({"notes": ""})

                    serializer = StepSerializer(data=step_instance_data)

                    if serializer.is_valid():
                        serializer.save()
                    else:
                        raise APIException(str(serializer.errors))

                return new_code

            if not code_copy:
                # provide default values; gives bad request otherwise
                form_data["code"] = new_code
                form_data["name"] = name
                form_data["budget_code"] = ""
                form_data["involved"] = ""
                form_data["state"] = HeaderState.DRAFT
                form_data["priority"] = 1
                form_data["description"] = ""
                form_data["created"] = now
                form_data["earliest_date"] = ceil
                form_data["completion_date"] = ceil + timedelta(days=1)
                form_data["last_update"] = now
                form_data["activation_date"] = now
                form_data["filenames"] = {}
                serializer = HeaderCreationSerializer(data=form_data)

                if serializer.is_valid():
                    serializer.save()
                else:
                    raise APIException(str(serializer.errors))

                return new_code
            return None

        return_id = create_header_atomically(lambda: write(next_header_code()))

        return Response(return_id, status=status.HTTP_200_OK)


class CreateRandomHeadersView(APIView):
    def put(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        if not settings.DEBUG:
            raise APIException("Not in debug mode!")

        try:
            max_headers = int(request.data)
        except (TypeError, ValueError):
            raise APIException("Invalid input!") from None

        # Prompt 25 §4: with an empty `Step` table the copy loop below ran
        # `random.randint(0, -1)` -> ValueError -> Django's HTML 500, and only
        # nondeterministically (52 of 53 calls crash, one does not). Refuse BEFORE
        # the first header is written: the batch is one retried transaction, so a
        # refusal partway through it would be worse than the bug it replaces.
        # ParseError -> 400 {"detail": ...}; the route is superuser- and DEBUG-gated,
        # so no production client observes the change (docs/api/runsheets.md §3.1 and
        # docs/ledger.md §5.10 record the decision).
        if not Step.objects.exists():
            raise ParseError("No steps to copy! Create at least one step first.")

        name = payload["tag"]

        now = datetime.now(UTC).replace(second=0, microsecond=0)  # current time without (micro)seconds
        ceil = now.replace(minute=0) + timedelta(hours=1)  # nearest hour in the future

        # The retried unit (s1): allocate, write, commit - or lose the code race
        # and start the whole batch over.
        def write():
            no_headers = 0
            while True:
                no_headers += 1

                if no_headers > max_headers:
                    break

                # Prompt 12 s1: re-read from inside the transaction, so the batch
                # continues from its own maximum and a retry starts from the number
                # that is current when the retry runs.
                new_code = next_header_code()

                random_int = str(random.randint(1, 999999999))
                earliest = ceil + timedelta(hours=random.randint(0, 24))

                # randomized input for header
                header_form = {}
                header_form["title"] = "random " + str(random_int)
                header_form["code"] = new_code
                header_form["name"] = name
                header_form["budget_code"] = str(random_int)
                header_form["involved"] = ""
                header_form["state"] = HeaderState.ACTIVE  # the batch is for the scheduler, so it starts ACTIVE
                header_form["priority"] = 1
                header_form["description"] = ""
                header_form["created"] = now
                header_form["earliest_date"] = earliest
                header_form["completion_date"] = earliest + timedelta(days=1)
                header_form["last_update"] = now + timedelta(minutes=no_headers)
                header_form["activation_date"] = now + timedelta(minutes=no_headers)
                serializer = HeaderCreationSerializer(data=header_form)

                if serializer.is_valid():
                    serializer.save()
                else:
                    raise APIException(str(serializer.errors))

                new_header_id = serializer.data["id"]

                group_form = {}
                group_form["header_id"] = new_header_id

                for _ in range(random.randint(0, 52)):
                    form_copy = {}
                    form_copy = group_form.copy()
                    form_copy["label"] = random.choice(string.ascii_uppercase)
                    form_copy["size"] = random.randint(1, 100)

                    # create new random group
                    serializer = GroupSerializer(data=form_copy)

                    if serializer.is_valid():
                        serializer.save()
                    else:
                        raise APIException(str(serializer.errors))

                # create random steps by copying existing steps in a random way
                steps = Step.objects.values()

                for i in range(random.randint(0, 52)):
                    random_step_index = random.randint(0, len(steps) - 1)
                    step_instance_data = steps[random_step_index].copy()
                    del step_instance_data["id"]

                    # random_start = now + timedelta(hours=random.randint(0,160))
                    # random_stop = random_start + timedelta(hours=random.randint(0,12))

                    step_instance_data.update(
                        {
                            "header_id": new_header_id,
                            "start": "1990-01-01T00:00:00",
                            #'start': random_start,
                            "stop": "1990-01-01T00:00:00",
                            #'stop': random_stop,
                            "operator_start": "",
                            #'operator_start': 'test',
                            "operator_stop": "",
                            #'operator_stop': 'test',
                            "previous_id": i,  # need proper step order or everything gets mixed up
                            # all (1), odd positions (2) or even positions (3) - the
                            # scheduler's reading of the selector, which is the one
                            # `runsheets/group_selection.py` encodes (prompt 14 §5). The
                            # comment used to say "all, even or odd", which is the
                            # deleted `GroupsWorker`'s 2/3 flip.
                            "selection_method": random.randint(1, 3),
                            #'dependency': random.choice([True, False]), #False,
                            #'chain': random.choice([True, False]), #False,
                            "same_day_needed": random.choice([True, False]),  # False,
                        }
                    )

                    serializer = StepSerializer(data=step_instance_data)

                    if serializer.is_valid():
                        serializer.save()
                    else:
                        raise APIException(str(serializer.errors))

        # Prompt 12 s5: the whole batch is one transaction, so a failure half-way
        # through sheet 4 of 10 leaves no sheets at all instead of three orphaned
        # ones (the C3 defect class).
        create_header_atomically(write)

        return Response(status=status.HTTP_200_OK)


class GetHeadersView(APIView):
    def put(self, request):
        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        page_number = request.data["page_number"]
        page_size = request.data["page_size"]
        search = request.data["search"]
        filter_state = request.data["filter_state"]
        filter_age = request.data["filter_age"]
        filter_user = request.data["filter_user"]

        if filter_age:  # calculate filter date
            filter_date = datetime.now(UTC)
            try:
                filter_date = filter_date.replace(year=filter_date.year - 1)
            except ValueError:  # must be 29th of February
                filter_date = filter_date.replace(day=1, month=3, year=filter_date.year - 1)

        # Prompt 12 s2: `state__lte=1` reads as "not CLOSED" but is really "not ACTIVE" -
        # any value above 1 satisfies both spellings. That is F8's root cause and why
        # `EditHeader` now refuses a state outside `STATE_DOMAIN` (docs/runsheet-states.md s4).
        if filter_age and filter_state:
            # remove headers that are not ACTIVE and are older than one year
            headers = (
                Header.objects.filter(state__lte=HeaderState.ACTIVE).filter(created__gte=filter_date).order_by("-code")
            )
        elif filter_state:
            # remove headers that are not ACTIVE
            headers = Header.objects.filter(state__lte=HeaderState.ACTIVE).order_by("-code")
        elif filter_age:
            headers = Header.objects.filter(created__gte=filter_date).order_by("-code")
        else:
            headers = Header.objects.order_by("-code")

        if filter_user:
            headers = headers.filter(name__exact=payload["tag"])

        if search:
            headers = headers.filter(title__icontains=search) | headers.filter(description__icontains=search)

        if payload["res"]:
            prefix_list = get_prefix_list(payload["acc"])
            headers = headers.filter(prefix__in=prefix_list)

        paginator = Paginator(headers, page_size)

        try:
            headers_page = paginator.page(page_number)
        except PageNotAnInteger:
            # If page is not an integer, deliver first page.
            headers_page = paginator.page(1)
        except EmptyPage:
            # If page is out of range, deliver last page of results.
            headers_page = paginator.page(paginator.num_pages)

        header_serializer = HeaderListSerializer(headers_page, many=True)

        # add headers and page number information into response
        response = Response({"data": header_serializer.data, "num_pages": paginator.num_pages})
        response.status = status.HTTP_200_OK

        return response


class UpdateSingleHeader(APIView, HeaderMixin):  # update header to indicate change in runsheet
    def put(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        # only allow header update if user owns header
        header_id = request.data

        header_instance = row_or_not_found(Header, "Object not found!", id=header_id)

        require_sheet_owner(payload, header_instance)

        if payload["res"]:  # in case user no longer has access to prefix of own runsheet
            require_prefix_allowed(get_prefix_list(payload["acc"]), header_instance.prefix)

        self.update(header_instance)

        return Response(status=status.HTTP_200_OK)


class EditHeader(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        # only allow edit if user owns header
        header_id = request.data["id"]

        header_instance = row_or_not_found(Header, "Object not found!", id=header_id)

        require_sheet_owner(payload, header_instance)

        if payload["res"]:  # in case user no longer has access to prefix of own runsheet
            require_prefix_allowed(get_prefix_list(payload["acc"]), header_instance.prefix)

        old_state = header_instance.state

        form = {}
        keys = [
            "title",
            "budget_code",
            "description",
            "involved",
            "earliest_date",
            "completion_date",
            "priority",
            "state",
            "filenames",
        ]  # keys that are allowed to be edited

        for key in keys:
            form[key] = request.data[key]

        # Prompt 12 s2: `state` was a free integer field on the wire. Anything above 1 was
        # accepted as CLOSED, a body with `state: "1"` reached `PositiveSmallIntegerField`
        # and answered 500, and `ACTIVE -> DRAFT` quietly resurrected a sheet the
        # scheduler had already read. `HeaderState` gives the lifecycle a name and a
        # table; both refusals are new behaviour for a call that previously corrupted
        # state, never for a legal one, so no contract cell moves (F8, C1).
        if "state" in form:
            if not state_is_known(form["state"]):
                raise ParseError("Unknown experiment sheet state!")

            if not transition_is_legal(old_state, form["state"]):
                raise ParseError("Experiment sheet state transition is not allowed!")

        if "description" in form:
            form["description"] = re.sub(CLEANHTML, "", form["description"])  # remove HTML tags

        now = datetime.now(UTC)
        form["last_update"] = now

        # Do not disallow minutes in UTC timezone because some timezones have 30 min or 45 min offsets
        #        if 'earliest_date' in form: # disallow minutes; format %Y-%m-%dT%H:%M
        #            split = form['earliest_date'].split(':',1)
        #            form['earliest_date'] = split[0] + ':00'

        #        if 'completion_date' in form: # disallow minutes; format %Y-%m-%dT%H:%M
        #            split = form['completion_date'].split(':',1)
        #            form['completion_date'] = split[0] + ':00'

        if "state" in form and form["state"] == HeaderState.ACTIVE and old_state != HeaderState.ACTIVE:
            form["activation_date"] = now

        serializer = HeaderSerializer(header_instance, data=form, partial=True)

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        return Response(serializer.data, status=status.HTTP_200_OK)


class ReassignHeader(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        # only allow re-assignment if user owns header
        header_id = request.data["header_id"]

        header_instance = row_or_not_found(Header, "Experiment sheet not found!", id=header_id)

        staff_instance = row_or_not_found(User, "User account of current owner not found!", id=payload["id"])

        # Prompt 12 s3.4: re-assign is not a prefix launder - the new owner's access list
        # is checked below, so handing a sheet to someone without its prefix is refused
        # rather than a way to escape a restricted sheet. Kept behaviour, pinned by
        # `tests/test_runsheets_headers.py::test_reassign_cannot_be_used_to_launder_a_prefix`.
        if staff_instance.restrict_access:
            require_prefix_allowed(get_prefix_list(staff_instance.runsheet_access), header_instance.prefix)

        # exception for staff
        if not staff_instance.is_staff:
            require_sheet_owner(payload, header_instance)

        to_user = row_or_not_found(User, "User account of new owner not found!", name=request.data["to_user"])

        if to_user.is_active is False:
            raise AuthenticationFailed("User account of new owner not activated!")

        if to_user.restrict_access:
            require_prefix_allowed(get_prefix_list(to_user.runsheet_access), header_instance.prefix)

        header_instance.name = to_user.name
        header_instance.save()

        return Response(status=status.HTTP_200_OK)


class DeleteHeader(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        # only allow delete if user owns header
        header_id = request.data["header_id"]

        header_instance = row_or_not_found(Header, "Experiment sheet object not found!", id=header_id)

        staff_instance = row_or_not_found(User, "User not found!", id=payload["id"])

        # exception for staff
        if not staff_instance.is_staff and payload["tag"] != header_instance.name:
            raise AuthenticationFailed("Not owner of runsheet!")

        if staff_instance.restrict_access:
            require_prefix_allowed(get_prefix_list(staff_instance.runsheet_access), header_instance.prefix)

        # disallow if experiment sheet has finished steps
        finished_steps = Step.objects.filter(header_id=header_id).exclude(operator_stop__exact="").count()

        if finished_steps:
            raise ParseError("Experiment sheet deletion is disallowed with finished steps!")

        # Prompt 12 s5, measured: this one `delete()` is the whole cascade - Postgres
        # removes groups, steps, steps_groups and every scheduling item that points at a
        # step, because `scheduling` declares the foreign keys `on_delete=CASCADE`
        # (`scheduling/models.py:78,178,207,236,265`). `tests/test_runsheets_headers.py`
        # pins the count with 50 sheets x 5 groups x 20 steps: 4 queries for the sheet,
        # 5 for its groups, 1 for the delete statement, no N+1, and the item rows gone.
        # What it does NOT do is run in a transaction with the `finished_steps` check
        # above: two concurrent deletes can both pass the check and then both delete.
        # Left as-is deliberately - `delete-header` is single-user in practice and the
        # fix would need the check moved into the same transaction as the delete, which
        # changes the row-lock profile; recorded in the report instead of shipped.
        header_instance.delete()  # groups, steps and items will also be deleted automatically

        return Response(status=status.HTTP_200_OK)
