# these imports need to be at the top
import django
django.setup()
import multiprocessing as mp

from .serializers import UserBackupSerializer, BackupEventLogSerializer
from .models import User, Message, BackupInternal, BackupExternal
import pickle, os, glob
from django.db import connection
import tarfile
import uuid, base64
from django.conf import settings
from cryptography.fernet import Fernet

import logging

# The `azura` logger configured in settings (Phase 1). `django.setup()` above has
# already applied the LOGGING configuration, so this is safe at import time even
# though this module is also imported into a child process.
logger = logging.getLogger('azura')

class BackupEncryptionMixin(object):

    def encrypt(self,i_file_list,o_file_list):
        
        for i,f in enumerate(i_file_list):
            with open(f, 'rb') as i_file:

                in_content = i_file.read()

                backup_encryption_key = base64.b64encode(settings.BACKUP_ENCRYPTION_KEY.to_bytes(32, 'big'))
                fernet = Fernet(backup_encryption_key)
                encrypted = fernet.encrypt(in_content)
                
                with open(o_file_list[i], 'wb') as o_file:
                    o_file.write(encrypted)

    def decrypt(self,i_file_list,o_file_list):
        
        for i,f in enumerate(i_file_list):
            with open(f, 'rb') as i_file:

                in_content = i_file.read()

                backup_encryption_key = base64.b64encode(settings.BACKUP_ENCRYPTION_KEY.to_bytes(32, 'big'))
                fernet = Fernet(backup_encryption_key)
                decrypted = fernet.decrypt(in_content)
                
                with open(o_file_list[i], 'wb') as o_file:
                    o_file.write(decrypted)

class RestoreBackupMixin(object):

    def restore(self,data,model,model_serializer,pk_type,backup_event_serializer):

        ### BE AWARE: Backups of independently made databases can perhaps not be restored ###
        # By default, restore tries to overwrite existing objects; it does not first delete and then overwrites
        # Success will depend on field requirements
        # E.g. Header depends on unique ID and CODE; different combination will not work
        # Would need to delete previous objects to circumvent the issue by doing a restore from an empty database

        to_be_added_pks = []
        existing_pks = []
        new_pks = []

        for i in range(len(data)): # get stored pk values and convert to uuid
            to_be_added_pks.append(pk_type(data[i]['id']))

        search_existing_query = model.objects.filter(id__in=to_be_added_pks).values('id')

        for i,x in enumerate(list(search_existing_query)):
            existing_pks.append(x['id'])

        for i,x in enumerate(to_be_added_pks): # find new items
            if x not in existing_pks:
                new_pks.append(x)

        child_categories = []
        unsuccessful_save = []

        # iterate over objects; keeping original order is important for ProcessCategory due to self-references
        for i,item in enumerate(to_be_added_pks):
            
            if item in existing_pks: # overwrite existing items

                instance = model.objects.get(id=item)

                serializer = model_serializer(instance,data=data[i],partial=True)

                if serializer.is_valid():                    
                    serializer.save()
                else: # do not except in order to retain as many objects as possible
                    unsuccessful_save.append(item)
                    #print('Existing item: ' + str(serializer.errors))

            elif item in new_pks: # have serializer create new items with original pk stored in backup

                del data[i]['id'] # serializer will not save if you define id beforehand

                if 'username' in data[i] and 'email' in data[i]: # fix for User class
                    data[i]['username'] = data[i]['email']

                if 'parent_id' in data[i]: # if category
                    parent_id = data[i]['parent_id']
                    
                    # if category has parent which has not been added yet
                    # then create it without parent first and re-assign parent later
                    if parent_id in to_be_added_pks[i:]:

                        child_categories.append([item, parent_id])
                        data[i]['parent_id'] = None

                serializer = model_serializer(data=data[i],partial=True)

                if serializer.is_valid():                    
                    serializer.save(id=item) # have to define id here
                else: # do not except in order to retain as many objects as possible
                    unsuccessful_save.append(item)
                    #print('New item: ' + str(serializer.errors))

        for i,x in enumerate(child_categories): # re-assign parent_ids

            # save value and remove from list
            child = model.objects.get(id=x[0])
            parent = model.objects.get(id=x[1])
            child.parent_id = parent
            child.save()

        added_pks = []

        if len(unsuccessful_save):

            for i,item in enumerate(new_pks):
                if item not in unsuccessful_save:
                    added_pks.append(item)
            
            event_form = {}
            event_form['message'] = 'Error: Save was unsuccessful for one or more objects'
            event_serializer = backup_event_serializer(data=event_form, partial=True)

            if event_serializer.is_valid():
                event_serializer.save()
        else:
            added_pks = new_pks

        try:
            # delete items that were in the existing database but are not in the backup
            model.objects.exclude(id__in=existing_pks).exclude(id__in=added_pks).all().delete()
        except:
            pass

        if not len(unsuccessful_save):
            event_form = {}
            event_form['message'] = 'Backup restore of one table finished'
            event_serializer = backup_event_serializer(data=event_form, partial=True)

            if event_serializer.is_valid():
                event_serializer.save()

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
                logger.warning(str(event_serializer.errors))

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

            i_file_list = [int_instance.users.path]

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

            i_file_list_encrypted = ['ext_bu_users.encrypted']        
            i_file_list = ['ext_bu_users.pickle']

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
            serializer = UserBackupSerializer(data=pickle.load(f), many=True)
        
            if not serializer.is_valid():
                errors = list(serializer.errors)
                for error in errors:
                    if len(error):
                        if 'name' not in error and 'email' not in error and 'username' not in error: # ignore unique error
                            raise Exception('Backup file integrity check failed! ' + str(error))   

        # remove Message before changing users as they are linked through ForeignKey
        # correct re-coupling cannot be guaranteed so better to remove it       
        Message.objects.all().delete()

        # as a next step, write backup files to database
        with open(i_file_list[0], 'rb') as f:

            data = pickle.load(f)
            model = User
            model_serializer = UserBackupSerializer
            pk_type = uuid.UUID
            backup_event_serializer = BackupEventLogSerializer

            self.restore(data,model,model_serializer,pk_type,backup_event_serializer)  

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