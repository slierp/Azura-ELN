from django.db import models
from django.utils import timezone
from runsheets.models import Header, Step
from resources.models import Tool

# foreign key to outside classes allowed because schedule data can and will be deleted
# before backup restore operation


class ScheduleCreationSettings(models.Model):
    # only use id=1
    start_time = models.TimeField(default="00:00")  # start of business hours
    end_time = models.TimeField(default="00:00")  # end of business hours
    week_days = models.PositiveSmallIntegerField(default=31)
    schedule_duration = models.PositiveSmallIntegerField(default=1)
    last_update = models.DateTimeField(auto_now=True)
    schedule_start_now = models.BooleanField(default=True)
    # Prompt 17 §5: `auto_now_add` sat here, which made the field un-writable on
    # the create path - Django's `pre_save` overwrites it with `now()` on every
    # insert, whatever the caller supplied. The worker's `schedule_start_now=False`
    # branch reads `instance.schedule_start` (`read_schedule_settings`,
    # utils.py:218/258), so a user who unchecked "start now" and chose a start
    # date never got it stored: the feature silently scheduled from the creation
    # timestamp instead. `default=timezone.now` keeps the create-without-value
    # behaviour identical (now) and lets a supplied value survive; the update
    # path always honoured the value, because `auto_now_add` only touches inserts.
    schedule_start = models.DateTimeField(default=timezone.now)
    strict_prioritization = models.BooleanField(default=False)
    business_block = models.BooleanField(default=True)  # lock all resources outside business hours
    replace_existing = models.BooleanField(
        default=True
    )  # enable to replace any existing schedule item; disable to add only new ones
    # do not forget to add to serializer if you add something here


class RecurringAutomaticUpdate(models.Model):
    update_time = models.TimeField(default="00:00")
    week_days = models.PositiveSmallIntegerField(default=0)
    include_ongoing = models.BooleanField(default=False)
    clear_all = models.BooleanField(default=False)
    clear_old = models.PositiveSmallIntegerField(default=1)
    enable = models.BooleanField(default=False)
    last_update = models.DateTimeField(auto_now=True)  # for tracking last recurring automatic update
    # Prompt 17 §6: the comment above is not quite true - `last_update` is
    # `auto_now`, so a manual save of the row (an admin editing these settings)
    # bumps it too, and the column cannot tell "ran" from "edited". `last_run`
    # is stamped only by the mule (`scheduling/mule.py`) when it actually starts
    # an update. The missed-update check reads `last_run or last_update`, so a
    # row that has never run keeps today's semantics until the first run stamps
    # it. `last_update` stays as it is: the edit stamp the column always was.
    last_run = models.DateTimeField(null=True, blank=True)


class SchedulingEventLog(models.Model):
    last_event = models.DateTimeField(auto_now=True)
    run_time = models.TimeField(default="00:00")
    runsheets = models.JSONField(blank=True, null=True)

    # used ScheduleCreation settings
    start_time = models.TimeField(default="00:00")  # start of business hours
    end_time = models.TimeField(default="00:00")  # end of business hours
    week_days = models.PositiveSmallIntegerField(default=0)
    schedule_duration = models.PositiveSmallIntegerField(default=1)
    schedule_start_now = models.BooleanField(default=True)
    schedule_start = models.DateTimeField(blank=True)
    strict_prioritization = models.BooleanField(default=False)
    business_block = models.BooleanField(default=True)  # lock all resources outside business hours

    # for error messages
    message = models.TextField(blank=True, max_length=1024)


class SchedulingPriorityItem(models.Model):
    header_id = models.ForeignKey(
        Header, on_delete=models.CASCADE
    )  # one row per sheet; the FK cascade removing a row with its sheet is intended (prompt 17 §4.2)
    order = models.PositiveSmallIntegerField(default=0)  # 0 is highest priority

    class Meta:
        # Prompt 17 §4: the list is consumed as a sequence -
        # `get-schedule-creation-settings` orders by `order`, and the worker
        # schedules `selected_ids` in exactly that order (`read_schedule_settings`
        # keeps the list as given; prompt 16 verified the stored order is the
        # applied order, §4.4). Duplicates broke that: two rows for one sheet
        # scheduled it twice in one run, and two rows sharing an `order` left
        # the sequence ambiguous (Postgres returns equal-order rows in plan
        # order, which is not deterministic across runs). The endpoint already
        # refuses duplicates inside one body; these constraints make the table
        # agree with the consumption. Migration 0002 deduplicates first.
        constraints = [
            models.UniqueConstraint(fields=["header_id"], name="scheduling_priority_unique_header"),
            models.UniqueConstraint(fields=["order"], name="scheduling_priority_unique_order"),
        ]


class AbstractItem(models.Model):
    step_id = models.ForeignKey(Step, on_delete=models.CASCADE)
    user_id = models.UUIDField(blank=True, null=True)  # some items will have an owner, some will not
    start = models.DateTimeField(blank=True, null=True)
    stop = models.DateTimeField(blank=True, null=True)
    user_booking = models.BooleanField(default=False)

    class Meta:  # needed to be able to change inherited fields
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

    # Prompt 18 §2.7: the `ScheduleCreationSettings.last_update` bump that
    # used to ride along inside `save()` / `delete()` - one extra SELECT+UPDATE
    # per row write (defect C26's last share; prompt 16 closed the scheduler's
    # bulk-write share) - is now `bump_schedule_last_update()` below, called
    # once after each item endpoint's write. The model methods are gone: the
    # stamp belongs to the request, not to the row event (see the helper's
    # comment for why not `post_save`/`post_delete` signals).


class ToolItem(AbstractItem):
    object_id = models.ForeignKey(Tool, on_delete=models.CASCADE)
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
    object_type = models.PositiveSmallIntegerField(default=2)  # wait


# --------------------------------------------------------------------------------------
# Prompt 18 §2.7 (defect C26's last share): the `ScheduleCreationSettings.last_update`
# bump. It used to ride along inside `AbstractItem.save()` / `.delete()` - an extra
# SELECT+UPDATE per row write. Prompt 16 already moved the scheduler's bulk write-back
# off that path (`bulk_create` + one explicit statement, utils.py "Prompt 16 §9");
# this closes the model-method half.
#
# Why not `post_save`/`post_delete` signals - the first option the prompt offers:
# signals fire **per instance**, and connecting them disables Django's fast-delete for
# these models (`deletion.py::can_fast_delete` refuses a model with signal listeners,
# deletion.py:231). A cascade (Header/Step delete) or a queryset delete
# (`clear-schedule`, the updater's deletes) would then instantiate every item row and
# bump once per row - reintroducing exactly the per-row cost C26 measured, and changing
# today's behaviour (neither path bumps today). "Once per request" is what the three
# item endpoints need, and what the prompt's second option - one statement after the
# view's write - gives exactly, with no listener side effects. Pinned in
# tests/test_scheduling_items.py (bump after add/edit/delete; no bump after a queryset
# delete or a cascade).
# --------------------------------------------------------------------------------------


def bump_schedule_last_update():
    """Stamp the settings row's `last_update` - one statement, best-effort.

    A missing settings row is not an error here (the worker raises its own
    SchedulerInitializationError for that); `filter().update()` cannot even raise
    DoesNotExist, and a database failure propagates, as prompt 17's narrowing kept it.
    `last_update` is the stamp the UI polls: it changes exactly when an item endpoint
    writes or deletes an item.
    """
    ScheduleCreationSettings.objects.filter(pk=1).update(last_update=timezone.now())
