from django.db import models
from datetime import timedelta
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db.models import Max, UniqueConstraint
from django.db.models.functions import Lower
import uuid

# `previous_id` is maintained by `resources/integrity.py` (prompt 10 §3): contiguous
# `0..n-1` inside each model's ordering group, i.e. the whole table for
# `SampleType`/`ProcessCategory` and one group per `object_type`/`category_id` for
# `Tool`/`ProcessRecipe` - the grouping the `views.py` responses already follow.

class SampleType(models.Model): # backup restores original pk
    id = models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    name = models.CharField(max_length=16, unique=True)
    active = models.BooleanField(default=True)
    unit = models.CharField(blank=True,max_length=8)
    specification = models.CharField(blank=True,max_length=64)
    previous_id = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [
            # Prompt 10 §2: `unique=True` is case-sensitive in PostgreSQL, so `Beta` and
            # `beta` are two sample types that the frontend renders as one name. Same
            # decision `shared/models.py` already makes for `User`. The old
            # case-sensitive index stays (dropping it would be a second, riskier schema
            # change); this one is what prevents the collision.
            UniqueConstraint(Lower('name'), name='unique_sampletype_name_ci'),
        ]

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

    class Meta:
        constraints = [
            UniqueConstraint(Lower('name'), name='unique_processcategory_name_ci'),
        ]

    # Prompt 10 §1: `parent_id` is `on_delete=CASCADE` and the self-FK carries no shape
    # rule of its own, so `edit-processcategories` can make a category its own ancestor -
    # which is what the read-time watchdog of prompt 09 §3 had to defend against.
    # `resources/integrity.py::is_own_ancestor` refuses such a write on the way in.

class ProcessRecipe(models.Model): # backup DOES NOT restore original pk
    category_id = models.ForeignKey(ProcessCategory, on_delete=models.CASCADE) # multiple objects linked to unique category
    previous_id = models.PositiveSmallIntegerField(default=0)
    name = models.CharField(max_length=16)
    active = models.BooleanField(default=True)
    time_fixed = models.DurationField(default=timedelta(minutes=0), validators=[MinValueValidator(timedelta(0))])
    time_per_batch = models.DurationField(default=timedelta(minutes=0), validators=[MinValueValidator(timedelta(0))])
    batch_size = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1)])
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
    # Prompt 10 §4: `week_days` is a bit mask over the scheduler's 7-day grid (`bit 0 = Monday`,
    # `scheduling/utils.py:1647` reverses `bin()`). **NULL means "no weekday restriction"** -
    # the reading prompt 10 chose and the scheduler now implements - and `0` would mean
    # "no day selected", i.e. the resource is never available; the serializer refuses that
    # value so the two opposite meanings cannot be reached by accident. Out-of-domain
    # values (`> 0b1111111`) selected no day either, and are refused by the model.
    week_days = models.PositiveSmallIntegerField(blank=True, null=True,
                                                 validators=[MinValueValidator(0),
                                                             MaxValueValidator(0b1111111)])
    object_type = models.PositiveSmallIntegerField(default=0) # 0 = tool; 1 = operator;
    area = models.CharField(blank=True,max_length=16)

    class Meta:
        constraints = [
            UniqueConstraint(Lower('name'), name='unique_tool_name_ci'),
        ]

class ToolQualification(models.Model): # backup DOES NOT restore original pk
    category_id = models.ForeignKey(ProcessCategory, on_delete=models.CASCADE) # multiple objects linked to unique category
    object_id = models.ForeignKey(Tool, on_delete=models.CASCADE)

    class Meta:
        constraints = [
            # Prompt 10 §2: this pair had **no** constraint at all. `add-qualification`
            # checked it with a read-then-write test (`views.py:641-644`) that races, so
            # duplicate rows are reachable, and `scheduling/utils.py::get_qualified_resources`
            # then returned the same resource once per duplicate. Migration `0002_...`
            # deduplicates first (see `integrity.py::dedupe_qualification_pairs`).
            UniqueConstraint(fields=['category_id', 'object_id'], name='unique_qualification_pair'),
        ]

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