# these imports need to be at the top
import django
django.setup()
import multiprocessing as mp

from .serializers import SampleTypeSerializer, ProcessCategorySerializer, ProcessRecipeSerializer, ToolSerializer, ToolQualificationSerializer, BackupEventLogSerializer
from .models import SampleType, ProcessCategory, ProcessRecipe, Tool, ToolQualification, BackupInternal, BackupExternal
from scheduling.models import ToolItem, WaitItem
import pickle, os, glob
from django.core.management.color import no_style
from django.db import connection
import tarfile
import uuid
from shared.assistant import RestoreBackupMixin, BackupEncryptionMixin

class BackupRestoreProcess(mp.Process,RestoreBackupMixin,BackupEncryptionMixin):
    
    def __init__(self, args=()):
        mp.Process.__init__(self)
        self.exit = mp.Event()

        self.name = "BackupRestoreProcess"

        # shared class instance is first created without args
        # so return without throwing error in that case
        if not len(args):
            return

        if 'internal' in args:
            self.internal_backup = args['internal']

    def shutdown(self):
        self.exit.set()

    def run(self): # special function called after start()

        try:
            self.run_backup_restore()
        except Exception as error_message:

            event_form = {}
            event_form['message'] = 'Error: ' + str(error_message)
            event_serializer = BackupEventLogSerializer(data=event_form, partial=True)

            if event_serializer.is_valid():
                event_serializer.save()
            else:
                print(str(event_serializer.errors))

    def run_backup_restore(self): # special function called after start()

        if not hasattr(self, 'internal_backup'):
            raise Exception("Input error!")

        django.db.connections.close_all() # child processes need to start new connections

        i_file_list = []

        if self.internal_backup: # if internal backup
            try:
                int_instance = BackupInternal.objects.get(pk=1)
            except:          
                raise Exception('No backup found!')

            i_file_list = [int_instance.sampletypes.path,int_instance.categories.path,int_instance.recipes.path,int_instance.tools.path,int_instance.qualifications.path]

            event_form = {}
            event_form['message'] = 'Backup restore from internal backup file started'
            event_serializer = BackupEventLogSerializer(data=event_form, partial=True)

            if event_serializer.is_valid():
                event_serializer.save()

        else: # if external backup
            try:
                ext_instance = BackupExternal.objects.get(pk=1)
            except:          
                raise Exception('No backup found!')

            event_form = {}
            event_form['message'] = 'Backup restore from external backup file started'
            event_serializer = BackupEventLogSerializer(data=event_form, partial=True)

            if event_serializer.is_valid():
                event_serializer.save()

            i_file_list_encrypted = ['ext_bu_sampletypes.encrypted','ext_bu_categories.encrypted','ext_bu_recipes.encrypted','ext_bu_tools.encrypted','ext_bu_qualifications.encrypted']        
            i_file_list = ['ext_bu_sampletypes.pickle','ext_bu_categories.pickle','ext_bu_recipes.pickle','ext_bu_tools.pickle','ext_bu_qualifications.pickle']

            # make sure previous backup files are removed and not re-used
            for file in i_file_list_encrypted + i_file_list:
                if os.path.exists(file):
                    os.remove(file)

            # extract tar ball of encrypted backup files
            tar = tarfile.open(ext_instance.backup.path)
            tar.extractall()
            tar.close()

            # check presence of required backup files
            for file in i_file_list_encrypted:
                if not os.path.exists(file):
                    raise Exception('Files are missing!')

            try:
                self.decrypt(i_file_list_encrypted,i_file_list)
            except:
                for file in i_file_list_encrypted:
                    if os.path.exists(file):
                        os.remove(file)

                raise Exception('File decryption failed!')

            for file in i_file_list_encrypted:
                if os.path.exists(file):
                    os.remove(file)

        # as a first step, check integrity of all backup files
        with open(i_file_list[0], 'rb') as f:
            serializer = SampleTypeSerializer(data=pickle.load(f), many=True)
        
            if not serializer.is_valid():
                errors = list(serializer.errors)
                for error in errors:
                    if len(error):
                        if 'name' not in error: # ignore unique name error
                            raise Exception('Backup file integrity check failed! ' + str(error))                            

        with open(i_file_list[1], 'rb') as f:
            serializer = ProcessCategorySerializer(data=pickle.load(f), many=True)
        
            if not serializer.is_valid():
                errors = list(serializer.errors)
                for error in errors:
                    if len(error):
                        if 'name' not in error and 'parent_id' not in error: # ignore unique name and parent_id error
                            raise Exception('Backup file integrity check failed! ' + str(error))  

        with open(i_file_list[2], 'rb') as f:
            serializer = ProcessRecipeSerializer(data=pickle.load(f), many=True)
        
            if not serializer.is_valid():
                errors = list(serializer.errors)
                for error in errors:
                    if len(error):
                        if 'category_id' not in error: # ignore category_id error
                            raise Exception('Backup file integrity check failed! ' + str(error))  

        with open(i_file_list[3], 'rb') as f:
            serializer = ToolSerializer(data=pickle.load(f), many=True)
        
            if not serializer.is_valid():
                errors = list(serializer.errors)
                for error in errors:
                    if len(error):
                        if 'name' not in error: # ignore unique name error
                            raise Exception('Backup file integrity check failed! ' + str(error))  

        with open(i_file_list[4], 'rb') as f:
            serializer = ToolQualificationSerializer(data=pickle.load(f), many=True)
        
            if not serializer.is_valid():
                errors = list(serializer.errors)
                for error in errors:
                    if len(error):
                        if 'category_id' not in error and 'object_id' not in error: # ignore category_id and object_id error
                            raise Exception('Backup file integrity check failed! ' + str(error))  

        # remove ToolItems from schedule before changing resources as they are linked through ForeignKey
        # correct re-coupling cannot be guaranteed so better to remove it        
        ToolItem.objects.all().delete()
        WaitItem.objects.all().delete() # might as well remove WaitItem then too

        # as a next step, write backup files to database
        with open(i_file_list[0], 'rb') as f:

            data = pickle.load(f)
            model = SampleType
            model_serializer = SampleTypeSerializer
            pk_type = uuid.UUID
            backup_event_serializer = BackupEventLogSerializer

            self.restore(data,model,model_serializer,pk_type,backup_event_serializer)

        with open(i_file_list[1], 'rb') as f:

            data = pickle.load(f)
            model = ProcessCategory
            model_serializer = ProcessCategorySerializer
            pk_type = uuid.UUID
            backup_event_serializer = BackupEventLogSerializer

            self.restore(data,model,model_serializer,pk_type,backup_event_serializer)

        with open(i_file_list[2], 'rb') as f:

            data = pickle.load(f)
            model = ProcessRecipe
            model_serializer = ProcessRecipeSerializer
            pk_type = int
            backup_event_serializer = BackupEventLogSerializer

            self.restore(data,model,model_serializer,pk_type,backup_event_serializer)

        # reset pk/id indexing; you get duplicate erros otherwise; only needed for pk_type int
        sequence_sql = connection.ops.sequence_reset_sql(no_style(), [ProcessRecipe])
        with connection.cursor() as cursor:
            for sql in sequence_sql:
                cursor.execute(sql)

        with open(i_file_list[3], 'rb') as f:

            data = pickle.load(f)
            model = Tool
            model_serializer = ToolSerializer
            pk_type = uuid.UUID
            backup_event_serializer = BackupEventLogSerializer

            self.restore(data,model,model_serializer,pk_type,backup_event_serializer)

        with open(i_file_list[4], 'rb') as f:

            data = pickle.load(f)
            model = ToolQualification
            model_serializer = ToolQualificationSerializer
            pk_type = int
            backup_event_serializer = BackupEventLogSerializer

            self.restore(data,model,model_serializer,pk_type,backup_event_serializer)       

        # reset pk/id indexing; you get duplicate erros otherwise; only needed for pk_type int
        sequence_sql = connection.ops.sequence_reset_sql(no_style(), [ToolQualification])
        with connection.cursor() as cursor:
            for sql in sequence_sql:
                cursor.execute(sql)

        if not self.internal_backup:
            for file in i_file_list:
                if os.path.exists(file):
                    os.remove(file)

        event_form = {}

        if self.internal_backup:
            event_form['message'] = 'Backup restore from internal backup file finished'
        else:
            event_form['message'] = 'Backup restore from external backup file finished'

        event_serializer = BackupEventLogSerializer(data=event_form, partial=True)

        if event_serializer.is_valid():
            event_serializer.save()