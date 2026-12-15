"""The step-area views (prompt 13 §6, split step 1).

Verbatim move of the six step classes out of `_legacy.py`: no behaviour changes in this
commit - the contract suite is the proof that a broken re-export cannot hide behind a
later functional change. Prompt 13's locking, validation and renumbering work lands in
the commits that follow.

`groups_worker` belongs to `StartStopStepView` (it freezes `stop_groups`), not to
`views/groups.py`, so it travels with the step classes (plan §3 of
`docs/runsheets-split-plan.md`).
"""

from datetime import datetime, timezone

from rest_framework import status
from rest_framework.exceptions import APIException, AuthenticationFailed, NotFound, ParseError
from rest_framework.response import Response
from rest_framework.views import APIView

from resources.models import ProcessCategory, ProcessRecipe
from resources.serializers import ProcessRecipeSerializer
from resources.views import RestrictedCategoriesMixin, category_id_text
from shared.utils import get_prefix_list
from shared.views import authentication_failed, check_authentication

from ..enums import HeaderState  # prompt 12 s2: names the draft check
from ..models import Header, Step
from ..serializers import StepSerializer
from ..utils import GroupsWorker
from ._base import HeaderMixin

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
