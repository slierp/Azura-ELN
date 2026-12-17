from django.db import models
from datetime import timedelta
from django.core.validators import MinValueValidator

# enable filtering on charfield length
from django.db.models.functions import Length

models.CharField.register_lookup(Length, "length")
import uuid


class AbstractHeader(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.PositiveIntegerField(unique=True)
    prefix = models.CharField(max_length=1, default="A")
    title = models.CharField(max_length=32)
    budget_code = models.CharField(blank=True, max_length=32)
    description = models.TextField(blank=True, max_length=1024)
    involved = models.CharField(blank=True, max_length=32)
    created = models.DateTimeField(blank=True)  # auto_now_add=True)
    last_update = models.DateTimeField(blank=True)  # auto_now=True)
    earliest_date = models.DateTimeField(blank=True)  # auto_now_add=True)
    completion_date = models.DateTimeField(blank=True)  # auto_now_add=True)
    priority = models.PositiveSmallIntegerField(default=1)
    state = models.PositiveSmallIntegerField(default=0)
    name = models.CharField(max_length=4, default="None")
    activation_date = models.DateTimeField(blank=True)  # auto_now_add=True)
    filenames = models.JSONField(blank=True, null=True)  # for file links
    # do not forget to add to serializer if you add something here

    class Meta:  # needed to be able to change inherited fields
        abstract = True


class Header(AbstractHeader):
    pass


class AbstractGroup(models.Model):  # order in database is order in groups
    header_id = models.ForeignKey(Header, on_delete=models.CASCADE)  # multiple objects linked to unique header
    label = models.CharField(max_length=3)
    description = models.CharField(blank=True, max_length=16)
    sample_type = models.CharField(blank=True, max_length=8)
    size = models.PositiveSmallIntegerField(default=1)
    prefix = models.CharField(max_length=1, default="A")  # for access restriction
    # do not forget to add to serializer if you add something here

    class Meta:  # needed to be able to change inherited fields
        abstract = True


class Group(AbstractGroup):
    class Meta:
        # Prompt 12 s4.2: "order in database is order in groups" was a comment, and the
        # ordering the responses promise came from three `.order_by('id')` call sites.
        # `Group.id` is not cosmetic: it is the bit position of `Step.selected_groups`
        # (`runsheets/group_selection.py`, `scheduling/utils.py:925-936`), so any query that
        # forgot the `order_by` returned a sheet whose group table did not match its own
        # bitmask. Declaring it on the model makes the rule hold for queries nobody wrote
        # yet; the explicit `order_by('id')` calls stay, because being explicit at the
        # call site is what makes the contract reviewable. No new column, no data change.
        ordering = ("id",)


class AbstractStep(models.Model):
    header_id = models.ForeignKey(Header, on_delete=models.CASCADE)  # multiple objects linked to unique header
    previous_id = models.PositiveSmallIntegerField(
        blank=True, default=0
    )  # position in the sheet; prompt 13 §2: NOT NULL with default 0 - a row can no longer exist without a position (was nullable, which the racy add-step and every reader had to work around)
    process_category = name = models.CharField(blank=True, max_length=16)
    process_recipe = models.CharField(blank=True, max_length=16)
    tool = models.BooleanField(default=False)  # enable/disable tool function
    tool_needed = models.BooleanField(default=False)  # enable/disable by user
    operator = models.BooleanField(default=False)  # enable/disable operator function
    operator_needed = models.BooleanField(default=False)  # enable/disable by user
    groups = models.BooleanField(default=False)
    selection_method = models.PositiveSmallIntegerField(default=0)
    selected_groups = models.PositiveBigIntegerField(default=0)  # 64 bits
    start = models.DateTimeField(blank=True)
    stop = models.DateTimeField(blank=True)
    operator_start = models.CharField(blank=True, max_length=4)
    operator_stop = models.CharField(blank=True, max_length=4)
    notes = models.JSONField(blank=True, null=True)
    time_fixed = models.DurationField(default=timedelta(minutes=0))
    time_per_batch = models.DurationField(default=timedelta(minutes=0))
    time = models.BooleanField(default=False)  # enable time delta function
    time_delta = models.DurationField(default=timedelta(minutes=0))
    time_delta_sign = models.BooleanField(default=True)  # True = add/False = subtract
    batch_size = models.PositiveSmallIntegerField(
        blank=True, null=True, validators=[MinValueValidator(1)]
    )  # prompt 13 §3 (commit F): the scheduler computes amount / batch_size - 0 gives inf, which the fillna(0) guard does not catch, while NULL is the "no batching" marker. Mirror of resources' C9 fix (resources/models.py:63); migration 0006_step_integrity_repairs repairs existing 0s and reports NULLs.
    customization = models.BooleanField(default=False)
    customization_needed = models.BooleanField(default=False)
    custom_settings = models.JSONField(blank=True, null=True)  # empty list does not work in angular
    same_day_needed = models.BooleanField(default=False)
    dependency = models.BooleanField(default=False)  # enable/disable operator function
    dependency_needed = models.BooleanField(default=False)  # enable/disable by user
    chain = models.BooleanField(default=False)  # enable/disable chain function
    chain_needed = models.BooleanField(default=False)  # enable/disable by user
    stop_groups = models.JSONField(blank=True, null=True)  # groups information that is stored when step is stopped
    prefix = models.CharField(max_length=1, default="A")  # for access restriction
    protocol = models.TextField(blank=True, max_length=8192)
    # do not forget to add to serializer if you add something here

    class Meta:  # needed to be able to change inherited fields
        abstract = True


class Step(AbstractStep):
    class Meta:  # prompt 13 §2: `previous_id` is the step's position in the sheet, and the
        # whole app reads sheets as `order_by('previous_id')` - the scheduler walks
        # them in that order, `get-runsheet-data` answers in it. So one sheet must
        # hold exactly the ordinals 0..n-1, once each. The constraint is the last
        # line of defence behind `runsheets/integrity.py` (header-row lock plus
        # batched renumbering); migrations 0003/0004 repair existing sheets first
        # and build the constraint on repaired data.
        constraints = [
            models.UniqueConstraint(fields=["header_id", "previous_id"], name="unique_step_ordinal_per_sheet"),
        ]


class BackupInternal(models.Model):  # always stays on server
    headers = models.FileField(blank=True, null=True, upload_to="backups")
    groups = models.FileField(blank=True, null=True, upload_to="backups")
    steps = models.FileField(blank=True, null=True, upload_to="backups")
    last_update = models.DateTimeField(auto_now=True)


class BackupExternal(models.Model):  # can be imported/exported; file protected by encryption
    backup = models.FileField(blank=True, null=True, upload_to="backups")
    last_update = models.DateTimeField(auto_now=True)


class BackupEventLog(models.Model):
    last_event = models.DateTimeField(auto_now=True)
    message = models.TextField(blank=True, max_length=1024)
