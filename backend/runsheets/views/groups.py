"""Sample groups: the three routes that edit a sheet's group table.

Moved verbatim out of `runsheets/views.py` by prompt 12 §6, landing here rather than with
prompt 13 because prompt 12 §4 owns the group findings; the split plan's row for `groups.py`
is amended to say so. Routes (docs/api/runsheets.md §3.2): `add-group`, `edit-groups`,
`delete-group`.

The model comment "order in database is order in groups" is load-bearing: `Group.id` order
is the bit position of `Step.selected_groups` (`runsheets/utils.py:156-174`,
`scheduling/utils.py:925-936`), so the ordering of every response here is a contract.
"""

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import APIException, AuthenticationFailed, NotFound, ParseError
from rest_framework.response import Response
from rest_framework.views import APIView

from shared.utils import get_prefix_list
from shared.views import authentication_failed, check_authentication

from ..models import Group, Header, Step
from ..serializers import GroupSerializer
from ._base import HeaderMixin


### Views for sample groups ###
class AddGroupView(APIView,HeaderMixin):

    def post(self,request):       

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        # only allow add group if user owns associated header
        header_id = request.data['header_id']

        try:
            header_instance = Header.objects.get(id=header_id)
        except:
            raise NotFound('Object not found!')

        if payload['tag'] != header_instance.name:
            raise AuthenticationFailed('Not owner of experiment sheet!')

        if getattr(header_instance,'state') != 0:
            raise ParseError('Experiment sheet is not in draft mode!')

        if payload['res']:
            prefix_list = get_prefix_list(payload['acc'])

            if not header_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        groups = Group.objects.filter(header_id=header_id)
        count = groups.count()

        if count >= 52:
            raise APIException('Maximum number of groups reached!')

        form = request.data
        form['prefix'] = header_instance.prefix

        # create new group
        serializer = GroupSerializer(data=form)

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        self.update(header_instance)

        # return stored group objects
        groups = Group.objects.filter(header_id=header_id).order_by('id')
        group_serializer = GroupSerializer(groups, many=True)

        return Response(group_serializer.data, status=status.HTTP_200_OK)

class EditGroupsView(APIView,HeaderMixin):
    def put(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        # check that all groups have the same header_id
        header_id = request.data[0]['header_id']

        for group in request.data:
            if group['header_id'] != header_id:
                raise ParseError('Inconsistent data!')

        # only allow edit if user owns associated header
        try:
            header_instance = Header.objects.get(id=header_id)
        except:
            raise NotFound('Experiment sheet object not found!')

        if payload['tag'] != header_instance.name:
            raise AuthenticationFailed('Not owner of experiment sheet!')

        if getattr(header_instance,'state') != 0:
            raise ParseError('Experiment sheet is not in draft mode!')

        if payload['res']:
            prefix_list = get_prefix_list(payload['acc'])

            if not header_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        for group in request.data:
            # get group based on id in request; only updates if group already exists
            group_instance = get_object_or_404(Group, id=group['id'])

            request_data = {} # only allow listed keys
            keys = ['label','description','sample_type','size']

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
        groups = Group.objects.filter(header_id=header_id).order_by('id')
        group_serializer = GroupSerializer(groups, many=True)

        return Response(group_serializer.data, status=status.HTTP_200_OK)

class DeleteGroupView(APIView,HeaderMixin):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        group_id = request.data

        try:
            group_instance = Group.objects.get(id=group_id)
        except:
            raise NotFound('Group object not found!')

        header_instance = group_instance.header_id

        # only allow delete if user owns header
        if payload['tag'] != header_instance.name:
            raise AuthenticationFailed('Not owner of experiment sheet!')

        if getattr(header_instance,'state') != 0:
            raise ParseError('Experiment sheet is not in draft mode!')

        if payload['res']:
            prefix_list = get_prefix_list(payload['acc'])

            if not header_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        try:
            # delete group selection for runsheets
            Step.objects.filter(header_id=header_instance.id).filter(operator_stop__exact='').update(selection_method=0,selected_groups=0)

            group_instance.delete()

            self.update(header_instance)
        except:
            raise ParseError('Error during group deletion!')

        groups = Group.objects.filter(header_id=header_instance.id).order_by('id')
        group_serializer = GroupSerializer(groups, many=True)
        return Response(group_serializer.data, status=status.HTTP_200_OK)
