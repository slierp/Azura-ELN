"""Sample groups: the three routes that edit a sheet's group table.

Moved verbatim out of `runsheets/views.py` by prompt 12 §6, landing here rather than with
prompt 13 because prompt 12 §4 owns the group findings; the split plan's row for `groups.py`
is amended to say so. Routes (docs/api/runsheets.md §3.2): `add-group`, `edit-groups`,
`delete-group`.

The model comment "order in database is order in groups" is load-bearing: `Group.id` order
is the bit position of `Step.selected_groups` (`runsheets/group_selection.py`,
`scheduling/utils.py:925-936`), so the ordering of every response here is a contract.
"""

from django.db import DatabaseError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import APIException, ParseError
from rest_framework.response import Response
from rest_framework.views import APIView

from shared.utils import get_prefix_list
from shared.views import authentication_failed, check_authentication

from ..integrity import lock_header
from ..models import Group, Header, Step
from ..serializers import GroupSerializer
from ._base import (
    AUTH_ERRORS,
    HeaderMixin,
    require_draft,
    require_prefix_allowed,
    require_sheet_owner,
    row_or_not_found,
)


### Views for sample groups ###
class AddGroupView(APIView, HeaderMixin):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        # only allow add group if user owns associated header
        header_id = request.data["header_id"]

        header_instance = row_or_not_found(Header, "Object not found!", id=header_id)

        require_sheet_owner(payload, header_instance)

        require_draft(header_instance)

        if payload["res"]:
            require_prefix_allowed(get_prefix_list(payload["acc"]), header_instance.prefix)

        groups = Group.objects.filter(header_id=header_id)
        count = groups.count()

        if count >= 52:
            raise APIException("Maximum number of groups reached!")

        form = request.data
        form["prefix"] = header_instance.prefix

        # create new group
        serializer = GroupSerializer(data=form)

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        self.update(header_instance)

        # return stored group objects
        groups = Group.objects.filter(header_id=header_id).order_by("id")
        group_serializer = GroupSerializer(groups, many=True)

        return Response(group_serializer.data, status=status.HTTP_200_OK)


class EditGroupsView(APIView, HeaderMixin):
    def put(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        # check that all groups have the same header_id
        header_id = request.data[0]["header_id"]

        for group in request.data:
            if group["header_id"] != header_id:
                raise ParseError("Inconsistent data!")

        # only allow edit if user owns associated header
        header_instance = row_or_not_found(Header, "Experiment sheet object not found!", id=header_id)

        require_sheet_owner(payload, header_instance)

        require_draft(header_instance)

        if payload["res"]:
            require_prefix_allowed(get_prefix_list(payload["acc"]), header_instance.prefix)

        # Prompt 12 s4.4: the loop below writes every group of the sheet from a body the
        # user assembled in a browser tab. Group N of N+1 failing validation left the
        # earlier ones saved, so the sheet came back half-renamed with a 500 and no way
        # to tell which half. One transaction for the whole body, and the `label` order
        # contract of §4.2 then holds for the response that is returned.
        with transaction.atomic():
            for group in request.data:
                # get group based on id in request; only updates if group already exists
                group_instance = get_object_or_404(Group, id=group["id"])

                request_data = {}  # only allow listed keys
                keys = ["label", "description", "sample_type", "size"]

                for key in keys:
                    if key in group:
                        request_data[key] = group[key]

                serializer = GroupSerializer(group_instance, data=request_data, partial=True)

                if serializer.is_valid():
                    serializer.save()
                else:
                    raise APIException(str(serializer.errors))

        self.update(header_instance)

        # return stored group objects
        groups = Group.objects.filter(header_id=header_id).order_by("id")
        group_serializer = GroupSerializer(groups, many=True)

        return Response(group_serializer.data, status=status.HTTP_200_OK)


class DeleteGroupView(APIView, HeaderMixin):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        group_id = request.data

        group_instance = row_or_not_found(Group, "Group object not found!", id=group_id)

        header_instance = group_instance.header_id

        # only allow delete if user owns header
        require_sheet_owner(payload, header_instance)

        require_draft(header_instance)

        if payload["res"]:
            require_prefix_allowed(get_prefix_list(payload["acc"]), header_instance.prefix)

        # Prompt 12 s4.5, verdict from the measurement: this route does **not** leave a
        # dangling bitmask. `Step.selected_groups` is cleared to 0 - and `selection_method`
        # to 0, which is "nothing selected" - for every unfinished step *before* the group
        # goes, so no step can silently point at the deleted group's bit. Only unfinished
        # steps are touched: a finished step keeps the record of what it ran.
        #
        # The three writes are one transaction (§4.4/§5), so a failure in the middle
        # cannot leave selections cleared against a group that still exists. The bare
        # `except:` became `DatabaseError`, which keeps the pinned 400 for every input
        # that ever produced it and stops the handler from swallowing a programming
        # error into "Error during group deletion!".
        with transaction.atomic():
            # prompt 13 §4 (commit E): the header lock is taken before the step rows -
            # the global order every sheet writer follows (`_base.locked_row_or_not_found`).
            # This route updates Step rows and then the Header row; in the old order that
            # is the mirror of `add-step`'s (header lock, then step rows), and the two
            # deadlock - PostgreSQL kills one, a 500 that looks random. The lock sits
            # outside the `try` so a lock failure stays a 500 (commit B's precedent)
            # while the pinned 400 mapping below is untouched.
            header_instance = lock_header(header_instance)
            try:
                # delete group selection for runsheets
                Step.objects.filter(header_id=header_instance.id).filter(operator_stop__exact="").update(
                    selection_method=0, selected_groups=0
                )

                group_instance.delete()

                self.update(header_instance)
            except DatabaseError:
                raise ParseError("Error during group deletion!") from None

        groups = Group.objects.filter(header_id=header_instance.id).order_by("id")
        group_serializer = GroupSerializer(groups, many=True)
        return Response(group_serializer.data, status=status.HTTP_200_OK)
