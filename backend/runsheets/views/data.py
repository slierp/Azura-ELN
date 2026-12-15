"""`get-runsheet-data` (prompt 13 §6, split step 1).

Verbatim move of `GetRunsheetData` out of `_legacy.py`. This is the endpoint the
runsheet editor is built on, so the response-structure snapshot of
`tests/test_runsheets_steps.py` was taken before this move and pins the shape byte for
byte; the `select_related` addition of prompt 13 §5 lands in a later commit.
"""

from rest_framework.exceptions import AuthenticationFailed, NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from resources.models import ProcessCategory, ProcessRecipe, SampleType
from resources.serializers import (ProcessCategorySerializer, ProcessRecipeSerializer,
                                   SampleTypeSerializer)
from resources.views import RestrictedCategoriesMixin
from shared.utils import get_prefix_list
from shared.views import authentication_failed, check_authentication

from ..models import Group, Header, Step
from ..serializers import GroupSerializer, HeaderSerializer, StepSerializer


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
