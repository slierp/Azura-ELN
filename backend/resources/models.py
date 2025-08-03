from django.db import models
from datetime import timedelta
from django.db.models import Max
import uuid

class SampleType(models.Model): # backup restores original pk
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    name = models.CharField(max_length=16, unique=True)
    active = models.BooleanField(default=True)
    unit = models.CharField(blank=True,max_length=8)
    specification = models.CharField(blank=True,max_length=64)
    previous_id = models.PositiveSmallIntegerField(default=0)

class ProcessCategory(models.Model): # backup restores original pk
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    parent_id = models.ForeignKey('self', blank=True, null=True, on_delete=models.CASCADE)
    previous_id = models.PositiveSmallIntegerField(default=0)
    name = models.CharField(max_length=16, unique=True)
    active = models.BooleanField(default=True)
    operator = models.BooleanField(default=True)
    tool = models.BooleanField(default=True)
    groups = models.BooleanField(default=True)
    dependency = models.BooleanField(default=True)
    time = models.BooleanField(default=True)
    chain = models.BooleanField(default=True)
    restrict_access = models.BooleanField(default=False) # restrict user access for selected runsheet prefixes
    runsheet_access = models.PositiveIntegerField(default=0) # prefix ids that user should have access to

class ProcessRecipe(models.Model): # backup DOES NOT restore original pk
    category_id = models.ForeignKey(ProcessCategory, on_delete=models.CASCADE) # multiple objects linked to unique category
    previous_id = models.PositiveSmallIntegerField(default=0)
    name = models.CharField(max_length=16)
    active = models.BooleanField(default=True)
    time_fixed = models.DurationField(default=timedelta(minutes=0))
    time_per_batch = models.DurationField(default=timedelta(minutes=0))
    batch_size = models.PositiveSmallIntegerField(default=1)
    customization = models.BooleanField(default=False)
    custom_settings = models.JSONField(blank=True, null=True) # empty list does not work in angular
    same_day_needed = models.BooleanField(default=False)
    protocol = models.TextField(blank=True,max_length=8192)

class Tool(models.Model): # backup restores original pk
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    name = models.CharField(max_length=16, unique=True)
    previous_id = models.PositiveSmallIntegerField(default=0)
    active = models.BooleanField(default=True)
    specification = models.CharField(blank=True,max_length=64)
    availability_set = models.BooleanField(default=False)
    start_time = models.TimeField(default='00:00')
    end_time = models.TimeField(default='00:00')
    week_days = models.PositiveSmallIntegerField(blank=True, null=True)
    object_type = models.PositiveSmallIntegerField(default=0) # 0 = tool; 1 = operator;
    area = models.CharField(blank=True,max_length=16)

class ToolQualification(models.Model): # backup DOES NOT restore original pk
    category_id = models.ForeignKey(ProcessCategory, on_delete=models.CASCADE) # multiple objects linked to unique category
    object_id = models.ForeignKey(Tool, on_delete=models.CASCADE)

    @property
    def object_type(self):
        return self.object_id.object_type

class BackupInternal(models.Model): # always stays on server
    sampletypes = models.FileField(blank=True, null=True,upload_to='backups') 
    categories = models.FileField(blank=True, null=True,upload_to='backups') 
    recipes = models.FileField(blank=True, null=True,upload_to='backups') 
    tools = models.FileField(blank=True, null=True,upload_to='backups') 
    qualifications = models.FileField(blank=True, null=True,upload_to='backups') 
    last_update = models.DateTimeField(auto_now=True)

class BackupExternal(models.Model): # can be imported/exported; file protected by encryption
    backup = models.FileField(blank=True, null=True,upload_to='backups')
    last_update = models.DateTimeField(auto_now=True)

class BackupEventLog(models.Model):
    last_event = models.DateTimeField(auto_now=True)
    message = models.TextField(blank=True,max_length=1024)