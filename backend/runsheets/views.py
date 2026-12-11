from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import AuthenticationFailed, NotFound, ParseError, APIException
from rest_framework import status
from django.conf import settings
import json, random, string
from .serializers import HeaderSerializer, HeaderCreationSerializer, HeaderListSerializer, GroupSerializer, StepSerializer
from .models import Header, Group, Step
from resources.serializers import ProcessRecipeSerializer, ProcessCategorySerializer, SampleTypeSerializer
from resources.models import ProcessRecipe, ProcessCategory, SampleType
from shared.models import User
from shared.views import check_authentication, check_authentication_staff, check_authentication_superuser, authentication_failed
from django.shortcuts import get_object_or_404
from datetime import datetime, timezone, timedelta

from django.core.paginator import Paginator, PageNotAnInteger, EmptyPage

from .utils import UtilizationWorker, GroupsWorker

from resources.views import RestrictedCategoriesMixin, category_id_text
from django.db.models import Max

import re
CLEANHTML = re.compile('<.*?>')

utilization_worker = UtilizationWorker()
groups_worker = GroupsWorker()

def get_prefix_list(runsheet_access):

    # convert binary number representing week days to list of booleans
    binary_list = bin(runsheet_access)
    reverse_list = binary_list[-1:1:-1] # 0b part cut out as well

    alphabet = list(map(chr, range(65, 91))) # A-Z in upper case

    prefix_list = []
    for i,x in enumerate(reverse_list):
               
        if x == '1':
            prefix_list.append(alphabet[i])

    return prefix_list

class HeaderMixin(object):

    def update(self,header_instance): # save to update 'last update'; do not use serializer as there is no new data
        header_instance.last_update = datetime.now(timezone.utc).astimezone().isoformat()
        header_instance.save()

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

### Views for process steps ###

class AddStepView(APIView,RestrictedCategoriesMixin,HeaderMixin):
    def post(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        request_data = {} # only allow listed keys
        keys = ['header_id','selected_recipe_id']

        for key in keys:
            if key in request.data:
                request_data[key] = request.data[key]

        # only allow add step if user owns associated header
        header_id = request_data['header_id']
        selected_recipe_id = request_data['selected_recipe_id']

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

        header_steps_count = Step.objects.filter(header_id=header_id).count()

        if header_steps_count >= 128:
            raise ParseError('Maximum number of steps reached!')

        last_step = Step.objects.filter(header_id=header_id).order_by('previous_id').last()

        if last_step:
            previous_id = int(last_step.previous_id or 0) + 1
        else:
            previous_id = 0

        # copy step settings from selected recipe
        try:
            recipe = ProcessRecipe.objects.filter(id=selected_recipe_id).first()
        except:
            raise NotFound('Recipe not found!')

        if payload['res']: # if user has prefix restrictions, check for restricted categories
            categories = ProcessCategory.objects.order_by('id')
            excluded_categories = self.getRestrictedCategories(categories,payload)
            if category_id_text(recipe.category_id) in excluded_categories: # normalised: an FK instance is never pk text
                raise APIException('No access to category that the recipe belongs to!')

        serializer = ProcessRecipeSerializer(recipe)
        resource_data = serializer.data
        resource_data['process_recipe'] = recipe.name
        del resource_data['id']
        del resource_data['name']
        del resource_data['active']

        category = recipe.category_id

        #try:
        #    category = ProcessCategory.objects.filter(id=resource_data['category_id']).first()
        #except:
        #    raise NotFound('Category not found!')

        del resource_data['category_id']
        resource_data['process_category'] = category.name
        resource_data['tool'] = category.tool
        resource_data['tool_needed'] = category.tool # turn on if function available
        resource_data['operator'] = category.operator
        resource_data['operator_needed'] = category.operator # turn on if function available
        resource_data['groups'] = category.groups
        resource_data['dependency'] = category.dependency
        resource_data['time'] = category.time
        resource_data['chain'] = category.chain

        form = dict()
        form.update(resource_data)
        form['header_id'] = header_id
        form['previous_id'] = previous_id
        form['start'] = '1990-01-01T00:00:00'
        form['stop'] = '1990-01-01T00:00:00'
        form['prefix'] = header_instance.prefix

        # create new step
        serializer = StepSerializer(data=form)

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        self.update(header_instance)

        steps = Step.objects.filter(header_id=header_id).order_by('previous_id')
        step_serializer = StepSerializer(steps, many=True)
        return Response(step_serializer.data, status=status.HTTP_200_OK)

class EditStepView(APIView,HeaderMixin):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        form = {} # only allow listed keys
        keys = ['id','tool_needed','operator_needed','selection_method',
                'selected_groups','customization_needed','custom_settings','dependency_needed',
                'time_delta','time_delta_sign','chain_needed','protocol']

        for key in keys:
            if key in request.data:
                form[key] = request.data[key]

        if 'dependency_needed' in form and 'chain_needed' in form:
            if form['dependency_needed'] and form['chain_needed']:
                raise ParseError('Dependency and chain functions cannot both be active!')

        step_id = form['id']

        try:
            step_instance = Step.objects.get(id=step_id)
        except:
            raise NotFound('Object not found!')

        # only allow edit if user owns header
        header_instance = step_instance.header_id

        if payload['tag'] != header_instance.name:
            raise AuthenticationFailed('Not owner of experiment sheet!')

        if getattr(header_instance,'state') != 0:
            raise ParseError('Experiment sheet is not in draft mode!')

        if payload['res']:
            prefix_list = get_prefix_list(payload['acc'])

            if not header_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        serializer = StepSerializer(step_instance, data=form, partial=True)

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        self.update(header_instance)

        return Response(serializer.data, status=status.HTTP_200_OK)

class StartStopStepView(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        step_id = request.data

        try:
            step_instance = Step.objects.get(id=step_id)
        except:
            raise NotFound('Object not found!')

        header_id = step_instance.header_id.id

        operator_start = getattr(step_instance,'operator_start')
        operator_stop = getattr(step_instance,'operator_stop')

        if payload['res']:
            prefix_list = get_prefix_list(payload['acc'])

            if not step_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        if not operator_start:
            step_instance.start = datetime.now(timezone.utc)
            step_instance.operator_start = payload['tag']
            step_instance.save()
        elif not operator_stop:
            step_instance.stop = datetime.now(timezone.utc)
            step_instance.operator_stop = payload['tag']

            if step_instance.groups:
                step_instance.stop_groups = groups_worker.process_groups_data(step_instance)

            step_instance.save()

        steps = Step.objects.filter(header_id=header_id).order_by('previous_id')
        step_serializer = StepSerializer(steps, many=True)
        return Response(step_serializer.data, status=status.HTTP_200_OK)

class CancelStartView(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        step_id = request.data

        try:
            step_instance = Step.objects.get(id=step_id)
        except:
            raise NotFound('Object not found!')

        if payload['res']:
            prefix_list = get_prefix_list(payload['acc'])

            if not step_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        operator_start = getattr(step_instance,'operator_start')
        operator_stop = getattr(step_instance,'operator_stop')

        if operator_start and not operator_stop:
            step_instance.operator_start = ''
            step_instance.save()

        header_id = step_instance.header_id.id
        steps = Step.objects.filter(header_id=header_id).order_by('previous_id')
        step_serializer = StepSerializer(steps, many=True)
        return Response(step_serializer.data, status=status.HTTP_200_OK)

class AddNoteView(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        # allow add note by any logged in user

        step_id = request.data['id']
        note_text = request.data['note_text']

        if not len(note_text):
            raise ParseError('Empty note not permitted!')

        note_text = re.sub(CLEANHTML, '', note_text) # remove HTML tags        

        name = payload['tag']

        try:
            step_instance = Step.objects.get(id=step_id)
        except:
            raise NotFound('Object not found!')

        if len(getattr(step_instance,'operator_stop')):
            raise ParseError('Edit not permitted for finished step!')

        if payload['res']:
            prefix_list = get_prefix_list(payload['acc'])

            if not step_instance.header_id.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        if step_instance.notes:
            try:
                json_object = json.loads(step_instance.notes)
            except:
                raise ParseError('JSON storage error!')
        else:
            json_object = []

        json_object.append({'name': name, 'user_id': payload['id'], 'text': note_text})
        
        try:
            step_instance.notes = json.dumps(json_object)
            step_instance.save()
        except:
            raise ParseError('Error saving JSON object!')

        return Response(step_instance.notes,status=status.HTTP_200_OK)

class DeleteNoteView(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        # allow delete note maker and experiment sheet owner

        step_id = request.data['id']
        note_index = request.data['note_index']       

        try:
            step_instance = Step.objects.get(id=step_id)
        except:
            raise NotFound('Object not found!')

        if len(getattr(step_instance,'operator_stop')):
            raise ParseError('Edit not permitted for finished step!')

        if payload['res']:
            prefix_list = get_prefix_list(payload['acc'])

            if not step_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        try:
            json_object = json.loads(step_instance.notes)
        except:
            raise ParseError('JSON storage error!')

        if not len(json_object) > note_index:
            raise ParseError('Note to be deleted not found!')

        if json_object[note_index]['user_id'] == payload['id']:
            json_object.pop(note_index)
        else:
            header_id = step_instance.header_id.id

            try:
                header_instance = Header.objects.get(id=header_id)
            except:
                raise NotFound('Header object not found!')

            # only allow delete if user owns header
            if payload['tag'] != header_instance.name:
                raise AuthenticationFailed('Not author or owner of experiment sheet!')

            json_object.pop(note_index)

        try:
            step_instance.notes = json.dumps(json_object)
            step_instance.save()
        except:
            raise ParseError('Error saving JSON object!')

        return Response(step_instance.notes,status=status.HTTP_200_OK)

class DeleteStep(APIView,HeaderMixin):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        step_id = request.data

        try:
            step_instance = Step.objects.get(id=step_id)
        except:
            raise NotFound('Step object not found!')

        # only allow delete if step has not finished already
        operator_stop = getattr(step_instance,'operator_stop')
        
        if operator_stop:
            raise ParseError('Deletion not allowed when step has already finished!')

        header_id = step_instance.header_id.id

        try:
            header_instance = Header.objects.get(id=header_id)
        except:
            raise NotFound('Header object not found!')

        # only allow delete if user owns header
        if payload['tag'] != header_instance.name:
            raise AuthenticationFailed('Not owner of experiment sheet!')

        if getattr(header_instance,'state') != 0:
            raise ParseError('Experiment sheet is not in draft mode!')

        if payload['res']:
            prefix_list = get_prefix_list(payload['acc'])

            if not step_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        step_instance.delete()

        # rewrite positions; previous_id needs to start at zero
        steps = Step.objects.filter(header_id=header_id).order_by('previous_id')        
        for index, step in enumerate(steps):      
            Step.objects.filter(id = step.id).update(previous_id = index)

        self.update(header_instance)

        steps = Step.objects.filter(header_id=header_id).order_by('previous_id')
        step_serializer = StepSerializer(steps, many=True)
        return Response(step_serializer.data, status=status.HTTP_200_OK)

class MoveStepView(APIView,HeaderMixin):

    def post(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        step_id = int(request.data[0]) # step to be moved
        move_by = int(request.data[1]) # number of steps to move up or down

        try:
            step_instance = Step.objects.get(id=step_id)
        except:
            raise NotFound('Step object not found!')

        if step_instance.operator_stop:
            raise ParseError('Step movement affecting finished step not allowed!')

        header_id = step_instance.header_id.id

        try:
            header_instance = Header.objects.get(id=header_id)
        except:
            raise NotFound('Experiment sheet object not found!')

        # only allow edit if user owns associated header
        if payload['tag'] != header_instance.name:
            raise AuthenticationFailed('Not owner of experiment sheet!')

        if getattr(header_instance,'state') != 0:
            raise ParseError('Experiment sheet is not in draft mode!')

        if payload['res']:
            prefix_list = get_prefix_list(payload['acc'])

            if not step_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        steps = Step.objects.filter(header_id=header_id).order_by('previous_id')
        step_serializer = StepSerializer(steps, many=True)
        steps_list = step_serializer.data

        # only keep selected fields; less writing to do later on
        for index, step in enumerate(steps_list):          
            step = { key: step[key] for key in ['id','previous_id','operator_stop'] }
            steps_list[index] = step

        old_position = -1

        # check if moving id is in steps and find position
        for index, step in enumerate(steps_list): 
            if step['id'] == step_id:
                old_position = index

        new_position = old_position + move_by

        if new_position < 0 or new_position >= len(steps_list):
            raise ParseError('Step movement is out of range!')

        # only allow move if step itself and step after has not finished
        if steps_list[new_position]['operator_stop']:
            raise ParseError('Step movement affecting finished step not allowed!')

        steps_list.insert(new_position, steps_list.pop(old_position))

        # rewrite positions; previous_id needs to start at zero
        for index, step in enumerate(steps_list):
            Step.objects.filter(id = step['id']).update(previous_id = index)

        self.update(header_instance)

        steps = Step.objects.filter(header_id=header_id).order_by('previous_id')
        step_serializer = StepSerializer(steps, many=True)
        return Response(step_serializer.data, status=status.HTTP_200_OK)

class GetRunsheetData(APIView,RestrictedCategoriesMixin):

    def put(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        try:
            header_instance = Header.objects.get(code=request.data)
        except:
            raise NotFound('Object not found!')

        header_id = header_instance.id

        if payload['res']:
            prefix_list = get_prefix_list(payload['acc'])

            if not header_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        header_serializer = HeaderSerializer(header_instance, many=False)

        groups = Group.objects.filter(header_id=header_id).order_by('id')
        group_serializer = GroupSerializer(groups, many=True)

        steps = Step.objects.filter(header_id=header_id).order_by('previous_id')
        step_serializer = StepSerializer(steps, many=True)

        categories = ProcessCategory.objects.filter(active=True).order_by('id')

        if payload['res']: # if user has prefix restrictions, exclude restricted categories
            excluded_categories = self.getRestrictedCategories(categories,payload)
            categories = categories.exclude(id__in=excluded_categories)

        category_serializer = ProcessCategorySerializer(categories, many=True)

        recipes = ProcessRecipe.objects.filter(active=True).order_by('id') 

        if payload['res']: # if user has prefix restrictions, exclude restricted recipes
            recipes = recipes.exclude(category_id__in=excluded_categories)

        recipe_serializer = ProcessRecipeSerializer(recipes, many=True)

        sampletypes = SampleType.objects.filter(active=True).order_by('id') 
        sampletype_serializer = SampleTypeSerializer(sampletypes, many=True)

        response = Response()
        response.status_code = 200
        response.data = {
            "header": header_serializer.data,
            "groups": group_serializer.data,
            "steps": step_serializer.data,
            "categories": category_serializer.data,
            "recipes": recipe_serializer.data,
            "sampletypes": sampletype_serializer.data,
        }

        return response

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