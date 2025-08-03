from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import APIException
from rest_framework import status
from .serializers import SampleTypeSerializer, ProcessCategorySerializer, ProcessRecipeSerializer, ToolSerializer, ToolQualificationSerializer, BackupInternalSerializer, BackupExternalSerializer, BackupEventLogSerializer
from .models import SampleType, ProcessCategory, ProcessRecipe, Tool, ToolQualification, BackupInternal, BackupExternal, BackupEventLog
from shared.views import check_authentication, check_authentication_superuser, authentication_failed
import pickle, os, glob
from django.core.files.base import File
import tarfile
from django.conf import settings
from django.http.response import FileResponse
from shared.assistant import BackupEncryptionMixin
from .assistant import BackupRestoreProcess

backuprestoreworker = BackupRestoreProcess()

class BackupStatusView(APIView):

    def get(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        int_response = {'last_update': ''}
        ext_response = {'last_update': ''}

        try:
            instance = BackupInternal.objects.get(pk=1)
            int_serializer = BackupInternalSerializer(instance)
            int_response['last_update'] = int_serializer.data['last_update']
        except:
            pass

        try:
            instance = BackupExternal.objects.get(pk=1)
            ext_serializer = BackupExternalSerializer(instance)
            ext_response['last_update'] = ext_serializer.data['last_update']
        except:
            pass

        response = Response()
        response.status_code = 200
        response.data = {
            "internal": int_response,
            "external": ext_response,
        }

        return response

class CreateInternalBackupView(APIView):

    def get(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        try:
            instance = BackupInternal.objects.get(pk=1)
        except: # create pk=1 if it does not exist            
            serializer = BackupInternalSerializer(data={}, partial=True)

            if serializer.is_valid():
                serializer.save()
                instance = BackupInternal.objects.get(pk=1)

        sampletypes = SampleType.objects.order_by('id')
        sampletypes_serializer = SampleTypeSerializer(sampletypes, many=True)

        categories = ProcessCategory.objects.order_by('id')
        category_serializer = ProcessCategorySerializer(categories, many=True)

        recipes = ProcessRecipe.objects.order_by('id') 
        recipe_serializer = ProcessRecipeSerializer(recipes, many=True)

        tools = Tool.objects.order_by('id')
        tool_serializer = ToolSerializer(tools, many=True)

        qualifications = ToolQualification.objects.order_by('id') 
        qualification_serializer = ToolQualificationSerializer(qualifications, many=True)

        # save database to temporary files to save memory in case of large database
        with open('temp01.pickle', 'wb') as f:
            pickle.dump(sampletypes_serializer.data, f)

        with open('temp02.pickle', 'wb') as f:
            pickle.dump(category_serializer.data, f)

        with open('temp03.pickle', 'wb') as f:
            pickle.dump(recipe_serializer.data, f)

        with open('temp04.pickle', 'wb') as f:
            pickle.dump(tool_serializer.data, f)

        with open('temp05.pickle', 'wb') as f:
            pickle.dump(qualification_serializer.data, f)

        # transfer files to database
        with open('temp01.pickle', 'rb') as f:
            form = {}
            form['sampletypes'] = File(file=f, name='int_bu_sampletypes.pickle')

            serializer = BackupInternalSerializer(instance, data=form, partial=True)
        
            if serializer.is_valid():
                instance.sampletypes.delete()
                serializer.save()

        with open('temp02.pickle', 'rb') as f:
            form = {}
            form['categories'] = File(file=f, name='int_bu_categories.pickle')

            serializer = BackupInternalSerializer(instance, data=form, partial=True)
        
            if serializer.is_valid():
                instance.categories.delete()
                serializer.save()

        with open('temp03.pickle', 'rb') as f:
            form = {}
            form['recipes'] = File(file=f, name='int_bu_recipes.pickle')

            serializer = BackupInternalSerializer(instance, data=form, partial=True)
        
            if serializer.is_valid():
                instance.recipes.delete()
                serializer.save()

        with open('temp04.pickle', 'rb') as f:
            form = {}
            form['tools'] = File(file=f, name='int_bu_tools.pickle')

            serializer = BackupInternalSerializer(instance, data=form, partial=True)
        
            if serializer.is_valid():
                instance.tools.delete()
                serializer.save()

        with open('temp05.pickle', 'rb') as f:
            form = {}
            form['qualifications'] = File(file=f, name='int_bu_qualifications.pickle')

            serializer = BackupInternalSerializer(instance, data=form, partial=True)
        
            if serializer.is_valid():
                instance.qualifications.delete()
                serializer.save()

        # delete temporary files
        pattern = "temp*.pickle"
        files = glob.glob(pattern)

        for file in files:
            if os.path.exists(file):
                os.remove(file)

        response = {'last_update': ''}
        response['last_update'] = serializer.data['last_update']

        return Response(response, status=status.HTTP_200_OK)

class CreateExternalBackupView(APIView,BackupEncryptionMixin):

    def get(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        try:
            int_instance = BackupInternal.objects.get(pk=1)
        except:
            raise APIException('No existing backup found to copy!')

        try:
            ext_instance = BackupExternal.objects.get(pk=1)
        except: # create pk=1 if it does not exist            
            serializer = BackupExternalSerializer(data={}, partial=True)

            if serializer.is_valid():
                serializer.save()
                ext_instance = BackupExternal.objects.get(pk=1)

        # simple XOR encryption of backup files
        i_file_list = [int_instance.sampletypes.path,int_instance.categories.path,int_instance.recipes.path,int_instance.tools.path,int_instance.qualifications.path]
        o_file_list = ['ext_bu_sampletypes.encrypted','ext_bu_categories.encrypted','ext_bu_recipes.encrypted','ext_bu_tools.encrypted','ext_bu_qualifications.encrypted']        

        self.encrypt(i_file_list,o_file_list)

        # create tar ball of encrypted backup files
        backup_file = "temp_resources_backup.tar.gz"
        with tarfile.open(backup_file, "w:gz") as tar:

            for f in o_file_list:
                tar.add(f)

        with open(backup_file, 'rb') as f:
            form = {}
            form['backup'] = File(file=f, name='ext_bu_resources.tar.gz')

            serializer = BackupExternalSerializer(ext_instance, data=form, partial=True)
        
            if serializer.is_valid():
                ext_instance.backup.delete()
                serializer.save()

        for file in o_file_list:
            if os.path.exists(file):
                os.remove(file)

        if os.path.exists(backup_file):
            os.remove(backup_file)

        response = {'last_update': ''}
        response['last_update'] = serializer.data['last_update']

        return Response(response, status=status.HTTP_200_OK)

class ExternalBackupView(APIView):

    def get(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        try:
            instance = BackupExternal.objects.get(pk=1)
            filename = instance.backup.name
        except:
            raise APIException('No existing backup found!')        

        joined_request_path = os.path.join(settings.MEDIA_ROOT, filename)

        # in production, fileresponse should transfer to uwsgi filewrapper, which is more efficient than django
        # even more efficient would be apache, but that is currently not as secure as through django
        response = FileResponse(open(joined_request_path,'rb'))
        return response

    def put(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        try:
            ext_instance = BackupExternal.objects.get(pk=1)
        except: # create pk=1 if it does not exist            
            serializer = BackupExternalSerializer(data={}, partial=True)

            if serializer.is_valid():
                serializer.save()
                ext_instance = BackupExternal.objects.get(pk=1)

        serializer = BackupExternalSerializer(ext_instance,data=request.data)

        if serializer.is_valid():
            ext_instance.backup.delete()
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        response = {'last_update': ''}
        response['last_update'] = serializer.data['last_update']

        return Response(response, status=status.HTTP_200_OK)

class RestoreBackupView(APIView):

    def put(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        if backuprestoreworker.is_alive():
            raise APIException('Work on backup restore is already ongoing!')

        form = {}
        form['internal'] = request.data

        if not isinstance(form['internal'], bool): # sanity check
            raise APIException('Backup type input error!')

        try:
            backuprestoreworker.__init__(form)
        except:
            raise APIException('Backup restore initialization was not successful!')
        
        try:
            backuprestoreworker.start()
        except:
            raise APIException('Backup restore was not successful!')

        return Response(status=status.HTTP_200_OK)

class GetBackupEventLog(APIView):

    def get(self, request):
        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        events = BackupEventLog.objects.order_by('-last_event')
        event_serializer = BackupEventLogSerializer(events, many=True)
        return Response(event_serializer.data,status=status.HTTP_200_OK)

class ClearBackupEventLog(APIView):

    def get(self, request):
        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        events = BackupEventLog.objects.all()
        events.delete()

        return Response(status=status.HTTP_200_OK)
