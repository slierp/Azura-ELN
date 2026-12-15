"""The step-area views (prompt 13 §6, split step 1).

Verbatim move of the six step classes out of `_legacy.py`: no behaviour changes in the
split commit - the contract suite is the proof that a broken re-export cannot hide
behind a later functional change. Prompt 13 §6 then narrowed the bare `except:` families
to the `._base` vocabulary without moving an input-driven status code. Commit D (§2)
then put `add-step`, `delete-step` and `move-step` under the header-row lock and the
batched renumbering of `runsheets/integrity.py`; the validation work (§3) lands in the
commit that follows.

`groups_worker` belongs to `StartStopStepView` (it freezes `stop_groups`), not to
`views/groups.py`, so it travels with the step classes (plan §3 of
`docs/runsheets-split-plan.md`).
"""

from datetime import datetime, timezone

from django.db import transaction

from rest_framework import status
from rest_framework.exceptions import APIException, NotFound, ParseError
from rest_framework.response import Response
from rest_framework.views import APIView

from resources.models import ProcessCategory, ProcessRecipe
from resources.serializers import ProcessRecipeSerializer
from resources.views import RestrictedCategoriesMixin, category_id_text
from shared.utils import get_prefix_list
from shared.views import authentication_failed, check_authentication

from ..integrity import lock_header, renumber_sheet
from ..models import Header, Step
from ..serializers import StepSerializer
from ..utils import GroupsWorker
from ._base import (AUTH_ERRORS, HeaderMixin, require_draft, require_prefix_allowed,
                    require_sheet_owner, row_or_not_found)

groups_worker = GroupsWorker()


### Views for process steps ###

class AddStepView(APIView,RestrictedCategoriesMixin,HeaderMixin):
    def post(self,request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        request_data = {} # only allow listed keys
        keys = ['header_id','selected_recipe_id']

        for key in keys:
            if key in request.data:
                request_data[key] = request.data[key]

        # only allow add step if user owns associated header
        header_id = request_data['header_id']
        selected_recipe_id = request_data['selected_recipe_id']

        header_instance = row_or_not_found(Header, 'Object not found!', id=header_id)

        require_sheet_owner(payload, header_instance)

        require_draft(header_instance)

        if payload['res']:
            require_prefix_allowed(get_prefix_list(payload['acc']), header_instance.prefix)

        with transaction.atomic():
            # prompt 13 §2/§4: the header-row lock serialises every writer of this
            # sheet (runsheets/integrity.py), so the count below cannot be answered
            # from a stale snapshot and two concurrent adds cannot both take the
            # same ordinal.
            header_instance = lock_header(header_instance)

            header_steps_count = Step.objects.filter(header_id=header_id).count()

            if header_steps_count >= 128:
                raise ParseError('Maximum number of steps reached!')

            # repair anything an earlier racy add-step left behind; a healthy sheet
            # costs one locking SELECT and zero writes.
            renumber_sheet(header_id)

            # after the renumber the ordinals are 0..n-1, so the new step's position
            # is simply the count. The old `last_step.previous_id + 1` read answered
            # a duplicate ordinal on a sheet that was already broken.
            previous_id = header_steps_count

            # copy step settings from selected recipe
            try:
                recipe = ProcessRecipe.objects.filter(id=selected_recipe_id).first()
            except (TypeError, ValueError): # prompt 13 §6: only an unparseable id raises here;
                                            # a missing row answers None, which §3 (commit F) owns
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
        except AUTH_ERRORS:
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

        step_instance = row_or_not_found(Step, 'Object not found!', id=step_id)

        # only allow edit if user owns header
        header_instance = step_instance.header_id

        require_sheet_owner(payload, header_instance)

        require_draft(header_instance)

        if payload['res']:
            require_prefix_allowed(get_prefix_list(payload['acc']), header_instance.prefix)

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
        except AUTH_ERRORS:
            return authentication_failed(request)

        step_id = request.data

        step_instance = row_or_not_found(Step, 'Object not found!', id=step_id)

        header_id = step_instance.header_id.id

        operator_start = getattr(step_instance,'operator_start')
        operator_stop = getattr(step_instance,'operator_stop')

        if payload['res']: # C16 kept verbatim: the step's prefix, not the sheet's
            require_prefix_allowed(get_prefix_list(payload['acc']), step_instance.prefix)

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
        except AUTH_ERRORS:
            return authentication_failed(request)

        step_id = request.data

        step_instance = row_or_not_found(Step, 'Object not found!', id=step_id)

        if payload['res']: # C16 kept verbatim: the step's prefix, not the sheet's
            require_prefix_allowed(get_prefix_list(payload['acc']), step_instance.prefix)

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
        except AUTH_ERRORS:
            return authentication_failed(request)

        step_id = request.data

        step_instance = row_or_not_found(Step, 'Step object not found!', id=step_id)

        # only allow delete if step has not finished already
        operator_stop = getattr(step_instance,'operator_stop')
        
        if operator_stop:
            raise ParseError('Deletion not allowed when step has already finished!')

        header_id = step_instance.header_id.id

        header_instance = row_or_not_found(Header, 'Header object not found!', id=header_id)

        # only allow delete if user owns header
        require_sheet_owner(payload, header_instance)

        require_draft(header_instance)

        if payload['res']: # C16 kept verbatim: the step's prefix, not the sheet's
            require_prefix_allowed(get_prefix_list(payload['acc']), step_instance.prefix)

        with transaction.atomic():
            # prompt 13 §2/§4: header-row lock first, so the delete and the renumber
            # below run against the committed state of the sheet
            # (runsheets/integrity.py).
            header_instance = lock_header(header_instance)

            step_instance.delete()

            # rewrite positions; previous_id needs to start at zero - the rows that
            # actually moved are written as one batched UPDATE (prompt 13 commit D).
            renumber_sheet(header_id)

            self.update(header_instance)

        steps = Step.objects.filter(header_id=header_id).order_by('previous_id')
        step_serializer = StepSerializer(steps, many=True)
        return Response(step_serializer.data, status=status.HTTP_200_OK)

class MoveStepView(APIView,HeaderMixin):

    def post(self,request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        step_id = int(request.data[0]) # step to be moved
        move_by = int(request.data[1]) # number of steps to move up or down

        step_instance = row_or_not_found(Step, 'Step object not found!', id=step_id)

        if step_instance.operator_stop:
            raise ParseError('Step movement affecting finished step not allowed!')

        header_id = step_instance.header_id.id

        header_instance = row_or_not_found(Header, 'Experiment sheet object not found!', id=header_id)

        # only allow edit if user owns associated header
        require_sheet_owner(payload, header_instance)

        require_draft(header_instance)

        if payload['res']: # C16 kept verbatim: the step's prefix, not the sheet's
            require_prefix_allowed(get_prefix_list(payload['acc']), step_instance.prefix)

        with transaction.atomic():
            # prompt 13 §2/§4: the header-row lock is taken before the sheet is
            # read, so the order computed below is the committed order - two
            # concurrent moves serialise instead of both applying to one stale
            # snapshot (runsheets/integrity.py). The step's own `operator_stop`
            # guard above still reads the pre-lock row; §4 (commit E) owns that
            # side of the race.
            header_instance = lock_header(header_instance)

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

            # rewrite positions; previous_id needs to start at zero - the permuted
            # id list is applied as one batched UPDATE of the rows that moved
            renumber_sheet(header_id, order=[step['id'] for step in steps_list])

            self.update(header_instance)

        steps = Step.objects.filter(header_id=header_id).order_by('previous_id')
        step_serializer = StepSerializer(steps, many=True)
        return Response(step_serializer.data, status=status.HTTP_200_OK)
