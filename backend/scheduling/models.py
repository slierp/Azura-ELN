from django.db import models
from runsheets.models import Header, Step
from resources.models import Tool

# foreign key to outside classes allowed because schedule data can and will be deleted
# before backup restore operation

class ScheduleCreationSettings(models.Model):
    # only use id=1
    start_time = models.TimeField(default='00:00') # start of business hours
    end_time = models.TimeField(default='00:00') # end of business hours
    week_days = models.PositiveSmallIntegerField(default=31)
    schedule_duration = models.PositiveSmallIntegerField(default=1)
    last_update = models.DateTimeField(auto_now=True)
    schedule_start_now = models.BooleanField(default=True)
    schedule_start = models.DateTimeField(auto_now_add=True)
    strict_prioritization = models.BooleanField(default=False)
    business_block = models.BooleanField(default=True) # lock all resources outside business hours
    replace_existing = models.BooleanField(default=True) # enable to replace any existing schedule item; disable to add only new ones
    # do not forget to add to serializer if you add something here

class RecurringAutomaticUpdate(models.Model):
    update_time = models.TimeField(default='00:00')
    week_days = models.PositiveSmallIntegerField(default=0)
    include_ongoing = models.BooleanField(default=False)
    clear_all = models.BooleanField(default=False)
    clear_old = models.PositiveSmallIntegerField(default=1)
    enable = models.BooleanField(default=False)
    last_update = models.DateTimeField(auto_now=True) # for tracking last recurring automatic update

class SchedulingEventLog(models.Model):
    last_event = models.DateTimeField(auto_now=True)
    run_time = models.TimeField(default='00:00')
    runsheets = models.JSONField(blank=True,null=True)

    # used ScheduleCreation settings
    start_time = models.TimeField(default='00:00') # start of business hours
    end_time = models.TimeField(default='00:00') # end of business hours
    week_days = models.PositiveSmallIntegerField(default=0)
    schedule_duration = models.PositiveSmallIntegerField(default=1)
    schedule_start_now = models.BooleanField(default=True)
    schedule_start = models.DateTimeField(blank=True)
    strict_prioritization = models.BooleanField(default=False)
    business_block = models.BooleanField(default=True) # lock all resources outside business hours

    # for error messages
    message = models.TextField(blank=True,max_length=1024)

class SchedulingPriorityItem(models.Model):
    header_id = models.ForeignKey(Header,on_delete=models.CASCADE) # multiple objects linked to unique header
    order = models.PositiveSmallIntegerField(default=0) # 0 is highest priority

class AbstractItem(models.Model):
    step_id = models.ForeignKey(Step,on_delete=models.CASCADE)
    user_id = models.UUIDField(blank=True,null=True) # some items will have an owner, some will not
    start = models.DateTimeField(blank=True,null=True)
    stop = models.DateTimeField(blank=True,null=True)
    user_booking = models.BooleanField(default=False)

    class Meta: # needed to be able to change inherited fields
        abstract = True

    @property
    def name(self):
        return self.step_id.header_id.name

    @property
    def prefix(self):
        return self.step_id.header_id.prefix

    @property
    def code(self):
        return self.step_id.header_id.code

    @property
    def header_id(self):
        return self.step_id.header_id.id

    @property
    def previous_id(self):
        return self.step_id.previous_id

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)  # Call the "real" save method

        try:
            ScheduleCreationSettings.objects.get(pk=1).save(update_fields = ['last_update'])
        except:
            pass

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)  # Call the "real" delete method

        try:
            ScheduleCreationSettings.objects.get(pk=1).save(update_fields = ['last_update'])
        except:
            pass

class ToolItem(AbstractItem):
    object_id = models.ForeignKey(Tool,on_delete=models.CASCADE)
    block = models.BooleanField(default=False)

    @property
    def object_type(self):
        return self.object_id.object_type
    
    @property
    def tool_name(self):
        return self.object_id.name    
    
    @property
    def area(self):
        return self.object_id.area      

class WaitItem(AbstractItem):
    object_type = models.PositiveSmallIntegerField(default=2) # wait
