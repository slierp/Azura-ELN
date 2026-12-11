from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import APIException, NotFound
from rest_framework import status
from .serializers import SampleTypeSerializer, ProcessCategorySerializer, ProcessRecipeSerializer, ToolSerializer, ToolQualificationSerializer
from .models import SampleType, ProcessCategory, ProcessRecipe, Tool, ToolQualification
from django.shortcuts import get_object_or_404
from shared.views import check_authentication, check_authentication_staff, authentication_failed

import logging
import uuid

# The project logger configured in `backend/settings/base.py` (prompt 09 removes the
# `print(excluded_categories | excluded_children)` that ran in every restricted
# category request, defect C20).
logger = logging.getLogger("azura.resources")

# The access mask (`User.runsheet_access`, `ProcessCategory.runsheet_access`) is a
# **32-bit** integer, one bit per run-sheet prefix: bit 0 is prefix 'A'. Values
# outside that domain are **rejected** (access denied, warning logged) instead of
# being compared digit-by-digit, which is what silently shifted every bit position
# in the old `'{:032b}'.format(...)` scan (prompt 09 §4.2, defect class of C32).
# Widening the fields means widening this constant deliberately, together with the
# tests in `tests/test_resources_access.py`.
ACCESS_MASK_BITS = 32

# The prefixes a mask can name: 'A'..'Z', i.e. the first 26 of the 32 bits.
PREFIX_ALPHABET = tuple(map(chr, range(65, 91)))


def get_prefix_list(runsheet_access):
    """Map an access mask to the prefix letters it selects, bit 0 -> 'A'.

    The old implementation reversed the `bin()` string and indexed `alphabet[i]`,
    which raised `IndexError` — an opaque HTTP 500 — as soon as bit 26 was set,
    while `PositiveIntegerField` allows bits up to 30 (defect C32). The mask is now
    validated against its type, the sign, the 32-bit domain and the prefix alphabet
    before anything is mapped, and a mask the alphabet cannot name is a diagnosed
    input error rather than an index error.
    """
    if isinstance(runsheet_access, bool) or not isinstance(runsheet_access, int):
        raise ValueError(f'invalid access mask: {runsheet_access!r} is not an integer')

    if runsheet_access < 0:
        raise ValueError(f'invalid access mask: {runsheet_access} is negative')

    if runsheet_access >> ACCESS_MASK_BITS:
        raise ValueError(
            f'invalid access mask: {runsheet_access} exceeds the '
            f'{ACCESS_MASK_BITS}-bit domain the access fields define')

    prefix_list = []
    for bit in range(runsheet_access.bit_length()):

        if (runsheet_access >> bit) & 1:
            if bit >= len(PREFIX_ALPHABET):
                raise ValueError(
                    f'invalid access mask: bit {bit} selects no prefix; only '
                    f'{PREFIX_ALPHABET[0]}..{PREFIX_ALPHABET[-1]} '
                    f'({len(PREFIX_ALPHABET)} bits) are defined')
            prefix_list.append(PREFIX_ALPHABET[bit])

    return prefix_list


def category_id_text(value):
    """Normalise anything that names a category row to the **text of its pk**.

    `getRestrictedCategories` returns pk text, and the per-request guards of prompt
    09 §5 receive three different shapes: a `str` out of the request body, a `uuid`
    out of a model, and a `ProcessCategory` instance read off an FK. Comparing those
    to a set of UUID objects is how every guard of that kind ended up dead code
    (`docs/api/resources.md` §6)."""
    if value is None:
        return None

    if isinstance(value, str):
        return value

    identifier = getattr(value, 'id', None)
    if isinstance(identifier, uuid.UUID):
        return str(identifier)

    return str(value)

### Views for samples ###
class CreateSampleTypeView(APIView):
    def post(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        form_data = request.data

        serializer = SampleTypeSerializer(data=form_data)

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        objects = SampleType.objects.order_by('name') 
        serializer = SampleTypeSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class GetSampleTypesView(APIView):

    def put(self, request):

        try:
            check_authentication(request)
        except:
            return authentication_failed(request)

        objects = SampleType.objects.order_by('name') 

        if request.data == True:
            objects = objects.filter(active=True)

        serializer = SampleTypeSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class EditSampleTypesView(APIView):
    def put(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        for sampletype in request.data:
            # get type based on id in request; only updates if type already exists
            type_instance = get_object_or_404(SampleType, id=sampletype['id'])

            serializer = SampleTypeSerializer(type_instance, data=sampletype, partial=True)

            if serializer.is_valid():
                serializer.save()
            else:
                raise APIException(str(serializer.errors))

        objects = SampleType.objects.order_by('name') 
        serializer = SampleTypeSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class DeleteSampleTypeView(APIView):

    def put(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        sampletype_id = request.data['sampletype_id']

        try:
            instance = SampleType.objects.get(id=sampletype_id)
        except:
            raise NotFound('Material type not found!')

        try:
            instance.delete()
        except:
            raise APIException('Material type could not be deleted!')

        objects = SampleType.objects.order_by('name') 
        serializer = SampleTypeSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

### Views for process categories ###
class CreateProcessCategoryView(APIView):
    def post(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        form_data = request.data
        serializer = ProcessCategorySerializer(data=form_data)

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        objects = ProcessCategory.objects.order_by('name').select_related('parent_id')
        serializer = ProcessCategorySerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class RestrictedCategoriesMixin(object):

    """Category access control (defect C1, prompt 09).

    A category is visible **iff it and every ancestor of it** grant the session's
    prefix mask. `getRestrictedCategories` returns the **pk text** of the categories
    the session may not touch — text, because the call sites hold either a `str`
    out of the request body or a `ProcessCategory` instance read off an FK, and
    comparing either of those to a set of `uuid.UUID` objects is what made every
    per-request guard of prompt 09 §5 dead code (`docs/api/resources.md` §6).
    """

    def getRestrictedCategories(self,objects,payload):

        # One query for the shape of the whole tree. `parent_id_id` is a local
        # column, so no FK hop is needed: the old code iterated `objects` twice and
        # then dereferenced `instance.parent_id` row by row (one SELECT per hop,
        # per row) while the response serialised `parent_id` again per row —
        # 200 queries for a 100-category tree, prompt 09 §7.
        rows = {row['id']: row for row in objects.values(
            'id', 'parent_id_id', 'restrict_access', 'runsheet_access')}

        # The call sites pass **filtered** querysets (`ProcessCategory.objects.filter(active=True)`
        # in `GetActiveResourcesView` and in `runsheets/views.py:1234`), so an ancestor may be
        # absent from `objects`. Resolve the chain from the database — one query per unresolved
        # level — so an inactive-but-restricting parent is honoured rather than guessed at
        # (prompt 09 §4.1).
        unresolved = {row['parent_id_id'] for row in rows.values()
                      if row['parent_id_id'] is not None and row['parent_id_id'] not in rows}
        while unresolved:
            level = {row['id']: row for row in ProcessCategory.objects.filter(
                id__in=unresolved).values('id', 'parent_id_id', 'restrict_access',
                'runsheet_access')}
            rows.update(level)
            unresolved = {row['parent_id_id'] for row in level.values()
                          if row['parent_id_id'] is not None and row['parent_id_id'] not in rows}

        user_mask = self._access_mask_of(payload)
        if user_mask is None:
            # The mask claim cannot be interpreted at all: hide every category in
            # scope rather than crash or guess an alignment.
            logger.warning('auth event=access_mask_out_of_domain detail=unusable_session_mask')
            return {category_id_text(identifier) for identifier in rows}

        excluded = set()
        for identifier in rows:
            if self._category_excluded(identifier, rows, user_mask):
                excluded.add(category_id_text(identifier))

        return excluded

    def _access_mask_of(self, payload):
        """The session's mask as an int inside the declared domain, else None."""
        try:
            mask = int(payload['acc'])
        except (TypeError, ValueError):
            return None

        if mask < 0 or mask >> ACCESS_MASK_BITS:
            return None

        return mask

    def _grants(self, row, user_mask):
        """Does the row's own mask fit inside the session's mask?"""
        if not row['restrict_access']:
            return True

        category_mask = row['runsheet_access']
        if isinstance(category_mask, bool) or not isinstance(category_mask, int):
            logger.warning('access event=category_mask_out_of_domain detail=%s row=%s',
                           category_mask, row['id'])
            return False

        if category_mask < 0 or category_mask >> ACCESS_MASK_BITS:
            # Prompt 09 §4.2: `'{:032b}'.format(value)` silently produced a longer
            # string, shifting every bit position and granting or denying the wrong
            # prefixes with no error at all. An out-of-domain mask is never granted.
            logger.warning('access event=category_mask_out_of_domain detail=%s row=%s',
                           category_mask, row['id'])
            return False

        # Bit arithmetic replaces the digit-by-digit comparison of two `{:032b}`
        # strings: the category is granted exactly when every bit it requires is
        # present in the session's mask.
        return (category_mask & ~user_mask) == 0

    def _category_excluded(self, identifier, rows, user_mask):
        """True when `identifier` itself or any ancestor of it refuses the session.

        The old loop walked up from the row but recorded the **ancestor** it
        happened to test, so a grandchild of an excluded root stayed visible
        (C1): this marks the row the caller asked about.
        """
        node_id = identifier
        seen = set()

        while node_id is not None:
            if node_id in seen:
                # A cycle in the self-FK: nothing in the model prevents A->B->A,
                # and the old `while True:` loop spun forever on it (prompt 09 §3).
                # Fail closed.
                return True

            seen.add(node_id)
            row = rows.get(node_id)
            if row is None:
                # An ancestor that cannot be resolved at all: fail closed
                # (prompt 09 §4.1) — an unknown restriction is a restriction.
                return True

            if not self._grants(row, user_mask):
                return True

            node_id = row['parent_id_id']

        return False

class GetProcessCategoriesView(APIView,RestrictedCategoriesMixin):

    def put(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        objects = ProcessCategory.objects.order_by('name').select_related('parent_id')

        if request.data == True:
            objects = objects.filter(active=True)

        if payload['res']: # if user has prefix restrictions, exclude restricted categories

            excluded_categories = self.getRestrictedCategories(objects,payload)

            objects = objects.exclude(id__in=excluded_categories)

        serializer = ProcessCategorySerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class EditProcessCategoriesView(APIView,RestrictedCategoriesMixin):
    def put(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        category_ids = set()
        for category in request.data:
            category_ids.add(category['id'])

        objects = ProcessCategory.objects.order_by('name').select_related('parent_id')

        if payload['res']:
            # stop if user has prefix restrictions and no access to one of the categories
            excluded_categories = self.getRestrictedCategories(objects,payload)

            if len(category_ids.intersection(excluded_categories)):
                raise APIException('No access to one or more categories!')

        for category in request.data:
            instance = objects.get(id=category['id'])
            
            serializer = ProcessCategorySerializer(instance,data=category,partial=True)

            if serializer.is_valid():
                serializer.save()
            else:
                raise APIException(str(serializer.errors))

        if payload['res']: # if user has prefix restrictions, exclude restricted categories
            objects = objects.exclude(id__in=excluded_categories)

        serializer = ProcessCategorySerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class DeleteProcessCategoryView(APIView,RestrictedCategoriesMixin):

    def put(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        category_id = request.data['category_id']

        objects = ProcessCategory.objects.order_by('name').select_related('parent_id')

        try:
            instance = objects.get(id=category_id)
        except:
            raise NotFound('Category object not found!')

        if payload['res']:
            # stop if user has prefix restrictions and no access to one of the categories
            excluded_categories = self.getRestrictedCategories(objects,payload)

            if category_id in excluded_categories:
                raise APIException('No access to category selected for deletion!')
               
        try:
            instance.delete()
        except:
            raise APIException('Category object could not be deleted!')

        serializer = ProcessCategorySerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

### Views for process recipes ###
class CreateProcessRecipeView(APIView,RestrictedCategoriesMixin):
    def post(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        form_data = request.data
        category_id = form_data['selected_category']
        del form_data['selected_category']

        if payload['res']: # if user has prefix restrictions, check for restricted categories
            categories = ProcessCategory.objects.all()
            excluded_categories = self.getRestrictedCategories(categories,payload)
            if category_id in excluded_categories:
                raise APIException('No access to category selected for recipe!')

        form_data['category_id'] = category_id

        serializer = ProcessRecipeSerializer(data=form_data, partial=True)

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        objects = ProcessRecipe.objects.filter(category_id=category_id).order_by('name') 
        serializer = ProcessRecipeSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class GetProcessRecipesView(APIView,RestrictedCategoriesMixin):

    # get all active recipes
    def get(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        items = ProcessRecipe.objects.filter(active=True).order_by('name') 

        if payload['res']: # if user has prefix restrictions, exclude restricted recipes
            categories = ProcessCategory.objects.all()
            excluded_categories = self.getRestrictedCategories(categories,payload)
            items = items.exclude(category_id__in=excluded_categories)

        serializer = ProcessRecipeSerializer(items, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    # get recipes for selected category
    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        category_id = request.data['category_id']

        items = ProcessRecipe.objects.filter(category_id=category_id).order_by('name') 

        if payload['res']: # if user has prefix restrictions, check for restricted categories
            categories = ProcessCategory.objects.all()
            excluded_categories = self.getRestrictedCategories(categories,payload)
            items = items.exclude(category_id__in=excluded_categories)

            # `category_id` is pk text now, so this guard does resolve — and with it the
            # branch below becomes reachable. That was **never** observable before: the
            # queryset filter above already answers the JSON list `[]`, while this branch
            # answers the JSON object `{}`. Turning it on is a response-shape change
            # the frozen frontend was never asked for, so prompt 09 §5 flags it for the
            # the operator instead of shipping it (`docs/api/resources.md` §6.1, decision D2).

        serializer = ProcessRecipeSerializer(items, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class EditProcessRecipesView(APIView,RestrictedCategoriesMixin):
    def put(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        forms = request.data
        category_id = forms[-1]
        forms.pop()

        if payload['res']: # if user has prefix restrictions, check for restricted categories
            categories = ProcessCategory.objects.all()
            excluded_categories = self.getRestrictedCategories(categories,payload)
            if category_id in excluded_categories:
                raise APIException('No access to category that the recipe belongs to!')

        for item in forms:
            # get instance based on id in request; only updates if instance already exists
            instance = get_object_or_404(ProcessRecipe, id=item['id'])
            serializer = ProcessRecipeSerializer(instance, data=item, partial=True)
            if serializer.is_valid():
                serializer.save()
            else:
                raise APIException(str(serializer.errors))

        objects = ProcessRecipe.objects.filter(category_id=category_id).order_by('name') 
        serializer = ProcessRecipeSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class EditProcessRecipeView(APIView,RestrictedCategoriesMixin):
    def put(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        instance = get_object_or_404(ProcessRecipe, id=request.data['id'])

        if payload['res']: # if user has prefix restrictions, check for restricted categories
            categories = ProcessCategory.objects.all()
            excluded_categories = self.getRestrictedCategories(categories,payload)
            if category_id_text(instance.category_id) in excluded_categories:  # normalised: the guard used to compare an instance to pk text
                raise APIException('No access to category that the recipe belongs to!')

        serializer = ProcessRecipeSerializer(instance, data=request.data, partial=True)

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        return Response(status=status.HTTP_200_OK)

class DeleteProcessRecipeView(APIView,RestrictedCategoriesMixin):

    def put(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        try:
            instance = ProcessRecipe.objects.get(id=request.data)
        except:
            raise NotFound('Recipe not found!')

        if payload['res']: # if user has prefix restrictions, check for restricted categories
            categories = ProcessCategory.objects.all()
            excluded_categories = self.getRestrictedCategories(categories,payload)
            if category_id_text(instance.category_id) in excluded_categories:  # normalised: the guard used to compare an instance to pk text
                raise APIException('No access to category that the recipe belongs to!')

        try:
            instance.delete()
        except:
            raise APIException('Recipe could not be deleted!')

        return Response(status=status.HTTP_200_OK)

### Views for tools ###
class GetToolsView(APIView):

    def put(self, request):

        try:
            check_authentication(request)
        except:
            return authentication_failed(request)

        objects = Tool.objects.filter(object_type=0).order_by('name')

        if request.data == True:
            objects = objects.filter(active=True)

        serializer = ToolSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class CreateToolView(APIView):
    def post(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        count = Tool.objects.filter(object_type=0).count()

        if count > 52:
            raise APIException('Maximum amount of equipment reached!')

        form_data = request.data
        form_data['object_type'] = 0
        serializer = ToolSerializer(data=form_data, partial=True)

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        objects = Tool.objects.filter(object_type=0).order_by('name')
        serializer = ToolSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class EditToolsView(APIView):
    def put(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        for item in request.data:
            # get instance based on id in request; only updates if instance already exists
            instance = get_object_or_404(Tool, id=item['id'])
            serializer = ToolSerializer(instance, data=item, partial=True)

            if serializer.is_valid():
                serializer.save()
            else:
                raise APIException(str(serializer.errors))

        objects = Tool.objects.filter(object_type=0).order_by('name')
        serializer = ToolSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class DeleteToolView(APIView):
    def put(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        tool_id = request.data['tool_id']

        try:
            instance = Tool.objects.get(id=tool_id)
        except:
            raise NotFound('Object not found!')

        instance.delete()

        objects = Tool.objects.filter(object_type=0).order_by('name')
        serializer = ToolSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

### Views for operators ###
class GetOperatorsView(APIView):

    def put(self, request):

        try:
            check_authentication(request)
        except:
            return authentication_failed(request)

        objects = Tool.objects.filter(object_type=1).order_by('name')

        if request.data == True:
            objects = objects.filter(active=True)

        serializer = ToolSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class CreateOperatorView(APIView):
    def post(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        count = Tool.objects.filter(object_type=1).count()

        if count > 52:
            raise APIException('Maximum number of operators reached!')

        form_data = request.data
        form_data['object_type'] = 1
        serializer = ToolSerializer(data=form_data, partial=True)

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        objects = Tool.objects.filter(object_type=1).order_by('name')
        serializer = ToolSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class EditOperatorsView(APIView):
    def put(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        for item in request.data:
            # get instance based on id in request; only updates if instance already exists
            instance = get_object_or_404(Tool, id=item['id'])
            serializer = ToolSerializer(instance, data=item, partial=True)

            if serializer.is_valid():
                serializer.save()
            else:
                raise APIException(str(serializer.errors))

        objects = Tool.objects.filter(object_type=1).order_by('name')
        serializer = ToolSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class DeleteOperatorView(APIView):
    def put(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        operator_id = request.data['operator_id']

        try:
            instance = Tool.objects.get(id=operator_id)
        except:
            raise NotFound('Object not found!')

        instance.delete()

        objects = Tool.objects.filter(object_type=1).order_by('name')
        serializer = ToolSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class CreateQualificationView(APIView,RestrictedCategoriesMixin):
    def post(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        form_data = request.data

        # check for duplicates
        category_id = form_data['category_id']
        object_id = form_data['object_id']

        found_items = ToolQualification.objects.filter(category_id=category_id).filter(object_id=object_id)

        if len(found_items):
            raise APIException('Duplicate items found!')

        if payload['res']: # if user has prefix restrictions, check for restricted categories
            categories = ProcessCategory.objects.all()
            excluded_categories = self.getRestrictedCategories(categories,payload)
            if category_id in excluded_categories:
                raise APIException('No access to category selected for the qualification!')

        serializer = ToolQualificationSerializer(data=form_data)

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        objects = ToolQualification.objects.all()
        serializer = ToolQualificationSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class DeleteQualificationView(APIView,RestrictedCategoriesMixin):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        instance_id = request.data

        try:
            instance = ToolQualification.objects.get(id=instance_id)
        except:
            raise NotFound('Object not found!')

        if payload['res']: # if user has prefix restrictions, check for restricted categories
            categories = ProcessCategory.objects.all()
            excluded_categories = self.getRestrictedCategories(categories,payload)
            if category_id_text(instance.category_id) in excluded_categories:  # normalised: the guard used to compare an instance to pk text
                raise APIException('No access to category that the qualification belongs to!')

        instance.delete()

        objects = ToolQualification.objects.all()
        serializer = ToolQualificationSerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class GetActiveResourcesView(APIView,RestrictedCategoriesMixin):

    def get(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        categories = ProcessCategory.objects.filter(active=True).order_by('name').select_related('parent_id')

        if payload['res']: # if user has prefix restrictions, exclude restricted categories
            excluded_categories = self.getRestrictedCategories(categories,payload)
            categories = categories.exclude(id__in=excluded_categories)

        category_serializer = ProcessCategorySerializer(categories, many=True)

        recipes = ProcessRecipe.objects.filter(active=True).order_by('name')

        if payload['res']: # if user has prefix restrictions, exclude restricted recipes
            recipes = recipes.exclude(category_id__in=excluded_categories)

        recipe_serializer = ProcessRecipeSerializer(recipes, many=True)

        qualifications = ToolQualification.objects.order_by('id') 

        if payload['res']: # if user has prefix restrictions, exclude restricted qualifications
            qualifications = qualifications.exclude(category_id__in=excluded_categories)

        qualification_serializer = ToolQualificationSerializer(qualifications, many=True)

        tools = Tool.objects.filter(active=True).filter(object_type=0).order_by('name')
        tool_serializer = ToolSerializer(tools, many=True)

        operators = Tool.objects.filter(active=True).filter(object_type=1).order_by('name')
        operator_serializer = ToolSerializer(operators, many=True)

        response = Response()
        response.status_code = 200
        response.data = {
            "categories": category_serializer.data,
            "recipes": recipe_serializer.data,
            "qualifications": qualification_serializer.data,
            "tools": tool_serializer.data,
            "operators": operator_serializer.data,
        }

        return response