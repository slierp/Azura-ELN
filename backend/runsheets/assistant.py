# these imports need to be at the top
import django
django.setup()
import multiprocessing as mp

from .serializers import HeaderCreationSerializer, GroupBackupSerializer, StepBackupSerializer, BackupEventLogSerializer
from .models import Header, Group, Step, BackupInternal, BackupExternal
from scheduling.models import ToolItem, WaitItem, SchedulingPriorityItem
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

            i_file_list = [int_instance.headers.path,int_instance.groups.path,int_instance.steps.path]

            event_form = {}
            event_form['message'] = 'Backup restore from internal backup file started'
            event_serializer = BackupEventLogSerializer(data=event_form, partial=True)

            if event_serializer.is_valid():
                event_serializer.save()

        else:
            try:
                ext_instance = BackupExternal.objects.get(pk=1)
            except:          
                raise Exception('No backup found!')

            event_form = {}
            event_form['message'] = 'Backup restore from external backup file started'
            event_serializer = BackupEventLogSerializer(data=event_form, partial=True)

            if event_serializer.is_valid():
                event_serializer.save()

            i_file_list_encrypted = ['ext_bu_headers.encrypted','ext_bu_groups.encrypted','ext_bu_steps.encrypted']        
            i_file_list = ['ext_bu_headers.pickle','ext_bu_groups.pickle','ext_bu_steps.pickle']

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
            serializer = HeaderCreationSerializer(data=pickle.load(f), many=True)

            if not serializer.is_valid():
                errors = list(serializer.errors)
                for error in errors:
                    if len(error):
                        if 'code' not in error: # ignore code uniqueness error
                            raise Exception('Backup file integrity check failed! ' + str(error))  

        with open(i_file_list[1], 'rb') as f:
            serializer = GroupBackupSerializer(data=pickle.load(f), many=True)
        
            if not serializer.is_valid():
                errors = list(serializer.errors)
                for error in errors:
                    if len(error):
                        if 'header_id' not in error: # ignore header_id error
                            raise Exception('Backup file integrity check failed! ' + str(error))  

        with open(i_file_list[2], 'rb') as f:
            serializer = StepBackupSerializer(data=pickle.load(f), many=True)
        
            if not serializer.is_valid():
                errors = list(serializer.errors)
                for error in errors:
                    if len(error):
                        if 'header_id' not in error: # ignore header_id error
                            raise Exception('Backup file integrity check failed! ' + str(error))  

        # remove ToolItems from schedule before changing resources as they are linked through ForeignKey
        # correct re-coupling cannot be guaranteed so better to remove it       
        SchedulingPriorityItem.objects.all().delete()          
        ToolItem.objects.all().delete()
        WaitItem.objects.all().delete() # might as well remove WaitItem then too

        # as a next step, write backup files to database

        with open(i_file_list[0], 'rb') as f:

            data = pickle.load(f)
            model = Header
            model_serializer = HeaderCreationSerializer
            pk_type = uuid.UUID
            backup_event_serializer = BackupEventLogSerializer

            self.restore(data,model,model_serializer,pk_type,backup_event_serializer)

        with open(i_file_list[1], 'rb') as f:

            data = pickle.load(f)
            model = Group
            model_serializer = GroupBackupSerializer
            pk_type = int
            backup_event_serializer = BackupEventLogSerializer

            self.restore(data,model,model_serializer,pk_type,backup_event_serializer)
        
        # reset pk/id indexing; you get duplicate erros otherwise; only needed for pk_type int
        sequence_sql = connection.ops.sequence_reset_sql(no_style(), [Group])
        with connection.cursor() as cursor:
            for sql in sequence_sql:
                cursor.execute(sql)

        with open(i_file_list[2], 'rb') as f:

            data = pickle.load(f)
            model = Step
            model_serializer = StepBackupSerializer
            pk_type = int
            backup_event_serializer = BackupEventLogSerializer

            self.restore(data,model,model_serializer,pk_type,backup_event_serializer)

        # reset pk/id indexing; you get duplicate erros otherwise; only needed for pk_type int
        sequence_sql = connection.ops.sequence_reset_sql(no_style(), [Step])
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
