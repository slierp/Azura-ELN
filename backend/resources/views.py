from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import APIException, NotFound
from rest_framework import status
from .serializers import SampleTypeSerializer, ProcessCategorySerializer, ProcessRecipeSerializer, ToolSerializer, ToolQualificationSerializer
from .models import SampleType, ProcessCategory, ProcessRecipe, Tool, ToolQualification
from django.shortcuts import get_object_or_404
from shared.views import check_authentication, check_authentication_staff, authentication_failed

def get_prefix_list(runsheet_access):

    # convert binary number to list of booleans
    binary_list = bin(runsheet_access)
    reverse_list = binary_list[-1:1:-1] # 0b part cut out as well

    alphabet = list(map(chr, range(65, 91))) # A-Z in upper case

    prefix_list = []
    for i,x in enumerate(reverse_list):
               
        if x == '1':
            prefix_list.append(alphabet[i])

    return prefix_list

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

        objects = ProcessCategory.objects.order_by('name')
        serializer = ProcessCategorySerializer(objects, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

class RestrictedCategoriesMixin(object):

    def getRestrictedCategories(self,objects,payload):
        excluded_categories = set()

        for instance in objects:
            if instance.restrict_access:

                # convert binary number to list of booleans
                category_access = '{:032b}'.format(instance.runsheet_access) # 32-bit integer binary number
                user_access = '{:032b}'.format(payload['acc'])

                for i,x in enumerate(category_access):
               
                    # if category requires prefix access and user does not have it
                    # then exclude category
                    if x == '1' and user_access[i] != '1':
                        excluded_categories.add(instance.id)

        excluded_children = set()
        for instance in objects:

            while True:
                # recursively find children of excluded parent categories
                if instance.parent_id:
                    if instance.parent_id.id in excluded_categories:
                        excluded_children.add(instance.id)
                else:
                    break

                instance = instance.parent_id
        print(excluded_categories | excluded_children)
        return excluded_categories | excluded_children # combine both sets

class GetProcessCategoriesView(APIView,RestrictedCategoriesMixin):

    def put(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        objects = ProcessCategory.objects.order_by('name')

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

        objects = ProcessCategory.objects.order_by('name')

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

        objects = ProcessCategory.objects.order_by('name')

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

            if category_id in excluded_categories:
                return Response({}, status=status.HTTP_200_OK)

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
            if instance.category_id in excluded_categories:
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
            if instance.category_id in excluded_categories:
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
            if instance.category_id in excluded_categories:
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

        categories = ProcessCategory.objects.filter(active=True).order_by('name')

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