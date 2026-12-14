"""Experiment-sheet headers: the seven routes the sheet list and editor live on.

Moved verbatim out of `runsheets/views.py` by prompt 12 §6 (plan §5 row 1) - the only
changes are the import block, the `get_prefix_list` import (now `shared.utils`, §3.2) and
the module docstring. `runsheets/urls.py` is not edited: `from .views import X` resolves
through `runsheets/views/__init__.py`.

Routes in this module (docs/api/runsheets.md §3.1): `create-header`, `create-random-headers`,
`get-headers`, `update-header`, `edit-header`, `delete-header`, `reassign-header`.
"""

import random
import re
import string
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.core.paginator import Paginator, PageNotAnInteger, EmptyPage
from django.db.models import Max
from rest_framework import status
from rest_framework.exceptions import APIException, AuthenticationFailed, NotFound, ParseError
from rest_framework.response import Response
from rest_framework.views import APIView

from shared.models import User
from shared.utils import get_prefix_list
from shared.views import (authentication_failed, check_authentication,
                          check_authentication_superuser)

from ..models import Group, Header, Step
from ..serializers import (GroupSerializer, HeaderCreationSerializer, HeaderListSerializer,
                           HeaderSerializer, StepSerializer)
from ._base import CLEANHTML, HeaderMixin


### Views for experiment sheet headers ###
class CreateHeaderView(APIView):
    def put(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        name = payload['tag']       

        form_data = request.data
       
        code_copy = form_data['code_copy']
        del form_data['code_copy']

        copy_notes = form_data['copy_notes']
        del form_data['copy_notes']

        header_instance_data = None
        if code_copy:

            header_instance = Header.objects.filter(code=code_copy)

            if header_instance.exists():
                header_instance_data = header_instance.values().first()
            else:
                raise NotFound('Object to be copied not found!')

        return_id = 0

        if payload['res']:

            prefix_list = get_prefix_list(payload['acc'])

            if not form_data['prefix'] in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        # generate new experiment sheet code
        max_code = Header.objects.aggregate(Max('code'))

        if max_code['code__max']:
            new_code = max_code['code__max'] + 1
        else: # if no headers
            new_code = 1

        now = datetime.now(timezone.utc).replace(second=0,microsecond=0) # current time without (micro)seconds
        ceil = now.replace(minute=0) + timedelta(hours=1) # nearest hour in the future

        if code_copy and header_instance_data: # copy existing header to header with new code and reset selected parameters
            original_header_id = header_instance_data['id']
            del header_instance_data['id']

            header_instance_data.update({
                'code': new_code,
                'title': form_data['title'],
                'prefix': form_data['prefix'],
                'name': name,
                'state': 0,
                'created': now,
                'earliest_date': ceil,
                'completion_date': ceil + timedelta(days=1),
                'last_update': now,
                'activation_date': now,
            })

            serializer = HeaderCreationSerializer(data=header_instance_data)

            if serializer.is_valid():
                serializer.save()
            else:
                raise APIException(str(serializer.errors))

            new_header_id = serializer.data['id']

            # create copies of original groups
            groups = Group.objects.filter(header_id=original_header_id).order_by('id').values()
            for group in groups:
                group_instance_data = group
                
                del group_instance_data['id']

                group_instance_data.update({
                'header_id': new_header_id,
                })

                serializer = GroupSerializer(data=group_instance_data)

                if serializer.is_valid():
                    serializer.save()
                else:
                    raise APIException(str(serializer.errors))

            # create copies of original steps
            steps = Step.objects.filter(header_id=original_header_id).values()
            for step in steps:
                step_instance_data = step

                del step_instance_data['id']

                step_instance_data.update({
                'header_id': new_header_id,
                'start': '1990-01-01T00:00:00',
                'stop': '1990-01-01T00:00:00',
                'operator_start': '',
                'operator_stop': '',
                })

                if not copy_notes:
                    step_instance_data.update({'notes': ''})

                serializer = StepSerializer(data=step_instance_data)

                if serializer.is_valid():
                    serializer.save()
                else:
                    raise APIException(str(serializer.errors))

            return_id = new_code

        if not code_copy:
            # provide default values; gives bad request otherwise
            form_data['code'] = new_code
            form_data['name'] = name
            form_data['budget_code'] = ''
            form_data['involved'] = ''
            form_data['state'] = 0
            form_data['priority'] = 1
            form_data['description'] = ''
            form_data['created'] = now
            form_data['earliest_date'] = ceil
            form_data['completion_date'] = ceil + timedelta(days=1)
            form_data['last_update'] = now
            form_data['activation_date'] = now
            form_data['filenames'] = {}
            serializer = HeaderCreationSerializer(data=form_data)

            if serializer.is_valid():
                serializer.save()
            else:
                raise APIException(str(serializer.errors))
            
            return_id = new_code

        return Response(return_id, status=status.HTTP_200_OK)

class CreateRandomHeadersView(APIView):
    def put(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        if not settings.DEBUG:
            raise APIException('Not in debug mode!')

        try:
            max_headers = int(request.data)
        except:
            raise APIException('Invalid input!')

        name = payload['tag']    

        now = datetime.now(timezone.utc).replace(second=0,microsecond=0) # current time without (micro)seconds
        ceil = now.replace(minute=0) + timedelta(hours=1) # nearest hour in the future

        no_headers = 0
        while True:

            no_headers += 1
            
            if no_headers > max_headers:
                break

            # generate new experiment sheet code
            max_code = Header.objects.aggregate(Max('code'))

            if max_code['code__max']:
                new_code = max_code['code__max'] + 1
            else: # if no headers
                new_code = 1

            random_int = str(random.randint(1, 999999999))
            earliest = ceil + timedelta(hours=random.randint(0,24))

            # randomized input for header
            header_form = {}
            header_form['title'] = 'random ' + str(random_int)
            header_form['code'] = new_code
            header_form['name'] = name
            header_form['budget_code'] = str(random_int)
            header_form['involved'] = ''
            header_form['state'] = 1
            header_form['priority'] = 1
            header_form['description'] = ''
            header_form['created'] = now
            header_form['earliest_date'] = earliest
            header_form['completion_date'] = earliest + timedelta(days=1)
            header_form['last_update'] = now + timedelta(minutes=no_headers)
            header_form['activation_date'] = now + timedelta(minutes=no_headers)
            serializer = HeaderCreationSerializer(data=header_form)

            if serializer.is_valid():
                serializer.save()
            else:
                raise APIException(str(serializer.errors))

            new_header_id = serializer.data['id']

            group_form = {}
            group_form['header_id'] = new_header_id

            for i in range(random.randint(0, 52)):
                form_copy = {}
                form_copy = group_form.copy()
                form_copy['label'] = random.choice(string.ascii_uppercase)
                form_copy['size'] = random.randint(1, 100)

                # create new random group
                serializer = GroupSerializer(data=form_copy)

                if serializer.is_valid():
                    serializer.save()
                else:
                    raise APIException(str(serializer.errors))            

            # create random steps by copying existing steps in a random way
            steps = Step.objects.values()

            for i in range(random.randint(0, 52)):
                random_step_index = random.randint(0, len(steps)-1)
                step_instance_data = steps[random_step_index].copy()
                del step_instance_data['id']

                #random_start = now + timedelta(hours=random.randint(0,160))
                #random_stop = random_start + timedelta(hours=random.randint(0,12))

                step_instance_data.update({
                    'header_id': new_header_id,
                    'start': '1990-01-01T00:00:00',
                    #'start': random_start,
                    'stop': '1990-01-01T00:00:00',
                    #'stop': random_stop,
                    'operator_start': '',
                    #'operator_start': 'test',
                    'operator_stop': '',
                    #'operator_stop': 'test',
                    'previous_id': i, # need proper step order or everything gets mixed up
                    'selection_method': random.randint(1, 3), # all, even or odd selection only
                    #'dependency': random.choice([True, False]), #False,
                    #'chain': random.choice([True, False]), #False,
                    "same_day_needed": random.choice([True, False]), #False,
                })

                serializer = StepSerializer(data=step_instance_data)

                if serializer.is_valid():
                    serializer.save()
                else:
                    raise APIException(str(serializer.errors))

        return Response(status=status.HTTP_200_OK)

class GetHeadersView(APIView):

    def put(self, request):
        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        page_number = request.data['page_number']
        page_size = request.data['page_size']
        search = request.data['search']
        filter_state = request.data['filter_state']
        filter_age = request.data['filter_age']
        filter_user = request.data['filter_user']

        if filter_age: # calculate filter date
            filter_date = datetime.now(timezone.utc)
            try:
                filter_date = filter_date.replace(year=filter_date.year - 1)
            except ValueError: # must be 29th of February
                filter_date = filter_date.replace(day=1, month=3, year=filter_date.year - 1)

        if filter_age and filter_state:
            # remove headers with state > 1 and age > 1 year
            headers = Header.objects.filter(state__lte=1).filter(created__gte=filter_date).order_by('-code')
        elif filter_state:
            # remove headers with state > 1
            headers = Header.objects.filter(state__lte=1).order_by('-code')
        elif filter_age:
            headers = Header.objects.filter(created__gte=filter_date).order_by('-code')
        else:
            headers = Header.objects.order_by('-code')

        if filter_user:
            headers = headers.filter(name__exact=payload['tag'])

        if search:
            headers = headers.filter(title__icontains=search) | headers.filter(description__icontains=search)

        if payload['res']:
            prefix_list = get_prefix_list(payload['acc'])
            headers = headers.filter(prefix__in=prefix_list)

        paginator = Paginator(headers,page_size)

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
        response = Response({'data': header_serializer.data,'num_pages': paginator.num_pages})
        response.status = status.HTTP_200_OK

        return response

class UpdateSingleHeader(APIView,HeaderMixin): # update header to indicate change in runsheet
    def put(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        # only allow header update if user owns header
        header_id = request.data

        try:
            header_instance = Header.objects.get(id=header_id)
        except:
            raise NotFound('Object not found!')

        if payload['tag'] != header_instance.name:
            raise AuthenticationFailed('Not owner of experiment sheet!')

        if payload['res']: # in case user no longer has access to prefix of own runsheet
            prefix_list = get_prefix_list(payload['acc'])

            if not header_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        self.update(header_instance)

        return Response(status=status.HTTP_200_OK)

class EditHeader(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        # only allow edit if user owns header
        header_id = request.data['id']

        try:
            header_instance = Header.objects.get(id=header_id)
        except:
            raise NotFound('Object not found!')

        if payload['tag'] != header_instance.name:
            raise AuthenticationFailed('Not owner of experiment sheet!')

        if payload['res']: # in case user no longer has access to prefix of own runsheet
            prefix_list = get_prefix_list(payload['acc'])

            if not header_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        old_state = getattr(header_instance,'state')

        form = {}
        keys = ['title','budget_code','description','involved','earliest_date','completion_date','priority','state','filenames'] # keys that are allowed to be edited

        for key in keys:
            form[key] = request.data[key]

        if 'description' in form:
            form['description'] = re.sub(CLEANHTML, '', form['description']) # remove HTML tags

        now = datetime.now(timezone.utc)
        form['last_update'] = now

# Do not disallow minutes in UTC timezone because some timezones have 30 min or 45 min offsets
#        if 'earliest_date' in form: # disallow minutes; format %Y-%m-%dT%H:%M
#            split = form['earliest_date'].split(':',1)
#            form['earliest_date'] = split[0] + ':00'

#        if 'completion_date' in form: # disallow minutes; format %Y-%m-%dT%H:%M
#            split = form['completion_date'].split(':',1)
#            form['completion_date'] = split[0] + ':00'

        if 'state' in form: # if header was newly set to active then update activation date
            if form['state'] == 1 and old_state != 1:
                form['activation_date'] = now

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
        except:
            return authentication_failed(request)

        # only allow re-assignment if user owns header
        header_id = request.data['header_id']

        try:
            header_instance = Header.objects.get(id=header_id)
        except:
            raise NotFound('Experiment sheet not found!')

        try:
            staff_instance = User.objects.get(id=payload['id'])
        except:
            raise NotFound('User account of current owner not found!')

        if staff_instance.restrict_access:
            prefix_list = get_prefix_list(staff_instance.runsheet_access)

            if not header_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        # exception for staff
        if getattr(staff_instance,'is_staff'):
            pass
        elif payload['tag'] != header_instance.name:
            raise AuthenticationFailed('Not owner of experiment sheet!')

        try:
            to_user = User.objects.get(name=request.data['to_user'])
        except:
            raise NotFound('User account of new owner not found!')

        if to_user.is_active is False:
            raise AuthenticationFailed('User account of new owner not activated!')

        if to_user.restrict_access:
            prefix_list = get_prefix_list(to_user.runsheet_access)

            if not header_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")        

        header_instance.name = to_user.name
        header_instance.save()

        return Response(status=status.HTTP_200_OK)

class DeleteHeader(APIView):

    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        # only allow delete if user owns header
        header_id = request.data['header_id']

        try:
            header_instance = Header.objects.get(id=header_id)
        except:
            raise NotFound('Experiment sheet object not found!')

        try:
            staff_instance = User.objects.get(id=payload['id'])
        except:
            raise NotFound('User not found!')

        # exception for staff
        if getattr(staff_instance,'is_staff'):
            pass
        elif payload['tag'] != header_instance.name:
            raise AuthenticationFailed('Not owner of runsheet!')

        if staff_instance.restrict_access:
            prefix_list = get_prefix_list(staff_instance.runsheet_access)

            if not header_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        # disallow if experiment sheet has finished steps
        finished_steps = Step.objects.filter(header_id=header_id).exclude(operator_stop__exact='').count()

        if finished_steps:
            raise ParseError('Experiment sheet deletion is disallowed with finished steps!')

        header_instance.delete() # groups, steps and items will also be deleted automatically

        return Response(status=status.HTTP_200_OK)
