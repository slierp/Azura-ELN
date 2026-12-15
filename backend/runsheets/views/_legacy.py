"""Not-yet-split views: steps, notes, `get-runsheet-data`, `get-utilization-data`.

Prompt 12 §6 may only move the header and group area, but a package named `runsheets.views`
and a module `runsheets/views.py` cannot coexist, so the ten classes prompts 13 and 14 own
travel here unchanged instead of being deleted. They are **verbatim** `runsheets/views.py`
classes except for two mechanical edits: `get_prefix_list` now comes from
`shared.utils` (§3.2) and the four draft-mode checks name
`HeaderState.DRAFT` instead of spelling `0` (§2).

This module must not grow new code and must be empty after prompt 14:

    prompt 13 takes  AddStepView, EditStepView, StartStopStepView, DeleteStep,
                     MoveStepView, CancelStartView -> views/steps.py
                     AddNoteView, DeleteNoteView -> views/notes.py
                     GetRunsheetData -> views/data.py
    prompt 14 takes  GetUtilizationData (+ `utilization_worker`) -> views/utilization.py

`groups_worker` belongs to `StartStopStepView` (it freezes `stop_groups`), not to
`views/groups.py`, so it travels to prompt 13 with the step classes.
"""

import json
import re
from datetime import datetime, timezone

from rest_framework import status
from rest_framework.exceptions import APIException, AuthenticationFailed, NotFound, ParseError
from rest_framework.response import Response
from rest_framework.views import APIView

from resources.models import ProcessCategory, ProcessRecipe, SampleType
from resources.serializers import (ProcessCategorySerializer, ProcessRecipeSerializer,
                                   SampleTypeSerializer)
from resources.views import RestrictedCategoriesMixin, category_id_text
from shared.utils import get_prefix_list
from shared.views import authentication_failed, check_authentication, check_authentication_staff

from ..enums import HeaderState # prompt 12 s2: names the draft check
from ..models import Header, Group, Step
from ..serializers import GroupSerializer, HeaderSerializer, StepSerializer
from ..utils import GroupsWorker, UtilizationWorker
from ._base import CLEANHTML, HeaderMixin

utilization_worker = UtilizationWorker()
groups_worker = GroupsWorker()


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

        if getattr(header_instance,'state') != HeaderState.DRAFT: # prompt 12 s2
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

        if getattr(header_instance,'state') != HeaderState.DRAFT: # prompt 12 s2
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

        if getattr(header_instance,'state') != HeaderState.DRAFT: # prompt 12 s2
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

        if getattr(header_instance,'state') != HeaderState.DRAFT: # prompt 12 s2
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
