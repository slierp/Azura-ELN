from django.db import transaction
from rest_framework import serializers
from .models import (
    ScheduleCreationSettings,
    WaitItem,
    ToolItem,
    RecurringAutomaticUpdate,
    SchedulingEventLog,
    SchedulingPriorityItem,
)


class ScheduleCreationSerializer(serializers.ModelSerializer[ScheduleCreationSettings]):
    # serializer with formatted date input and output
    start_time = serializers.TimeField(format="%H:%M")
    end_time = serializers.TimeField(format="%H:%M")
    last_update = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")
    # Prompt 17 §5: explicitly declared, so it stays writable on both paths.
    # The model's old `auto_now_add` overwrote a supplied value on the create
    # path (Django `pre_save`); see the field comment in models.py.
    schedule_start = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")
    # Prompt 17 §5: the worker trusts this row completely, so the two fields
    # it cannot survive are validated here - this serializer is the only write
    # path (`create-schedule`). Both refusals answer the view's pinned
    # `APIException(str(serializer.errors))` shape:
    # * `week_days` - 0 selects no day: the worker's `week_day_flags` come out
    #   all-False, every interval is disabled, and the run silently writes an
    #   empty schedule (the old items deleted, nothing inserted). Values above
    #   127 carry bits past Sunday, which the `bin()` reversal in
    #   `read_schedule_settings` and `scheduling/mule.py` cannot map to a
    #   weekday (measured: IndexError in the mule, fatal to its run loop).
    #   31 = Mon-Fri is the model default, 127 = all seven days.
    # * `schedule_duration` - days of 15-minute intervals `create_intervals`
    #   produces; every resource load array is intervals x resources, so memory
    #   grows linearly with it. Measured (docs/schedule-jobs.md §5): 365 days =
    #   35 040 intervals = ~185 MB RSS on the probe harness before any
    #   production rows. 366 = one year is the documented ceiling; the column
    #   itself (PositiveSmallIntegerField) would accept 65535.
    week_days = serializers.IntegerField(min_value=1, max_value=127)
    schedule_duration = serializers.IntegerField(min_value=1, max_value=366)

    class Meta:
        model = ScheduleCreationSettings
        fields = [
            "id",
            "start_time",
            "end_time",
            "week_days",
            "schedule_duration",
            "last_update",
            "schedule_start_now",
            "schedule_start",
            "strict_prioritization",
            "business_block",
            "replace_existing",
        ]


class WaitItemSerializer(serializers.ModelSerializer[WaitItem]):
    start = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")
    stop = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")

    class Meta:
        model = WaitItem
        read_only_fields = ["name", "prefix", "code", "object_type", "header_id", "previous_id"]
        fields = [
            "step_id",
            "prefix",
            "code",
            "name",
            "start",
            "stop",
            "id",
            "user_id",
            "user_booking",
            "object_type",
            "header_id",
            "previous_id",
        ]


class WaitItemSchedulingSerializer(serializers.ModelSerializer[WaitItem]):
    class Meta:
        model = WaitItem
        read_only_fields = ["name", "prefix", "code", "object_type", "header_id", "previous_id"]
        fields = [
            "step_id",
            "prefix",
            "code",
            "name",
            "start",
            "stop",
            "id",
            "user_id",
            "user_booking",
            "object_type",
            "header_id",
            "previous_id",
        ]


class ToolItemSerializer(serializers.ModelSerializer[ToolItem]):
    start = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")
    stop = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")

    class Meta:
        model = ToolItem
        read_only_fields = ["name", "prefix", "code", "object_type", "header_id", "previous_id"]
        fields = [
            "step_id",
            "prefix",
            "code",
            "name",
            "start",
            "stop",
            "id",
            "user_id",
            "user_booking",
            "object_id",
            "object_type",
            "block",
            "header_id",
            "previous_id",
        ]


class ToolItemSchedulingSerializer(serializers.ModelSerializer[ToolItem]):
    class Meta:
        model = ToolItem
        read_only_fields = ["name", "prefix", "code", "object_type", "header_id", "previous_id"]
        fields = [
            "step_id",
            "prefix",
            "code",
            "name",
            "start",
            "stop",
            "id",
            "user_id",
            "user_booking",
            "object_id",
            "object_type",
            "block",
            "header_id",
            "previous_id",
        ]


class RecurringUpdateSerializer(serializers.ModelSerializer[RecurringAutomaticUpdate]):
    update_time = serializers.TimeField(format="%H:%M")

    class Meta:
        model = RecurringAutomaticUpdate
        fields = ["update_time", "week_days", "include_ongoing", "clear_all", "clear_old", "enable"]


class SchedulingEventLogSerializer(serializers.ModelSerializer[SchedulingEventLog]):
    last_event = serializers.DateTimeField(required=False, format="%Y-%m-%dT%H:%M")
    schedule_start = serializers.DateTimeField(required=False, format="%Y-%m-%dT%H:%M")
    start_time = serializers.TimeField(required=False, format="%H:%M")
    end_time = serializers.TimeField(required=False, format="%H:%M")

    class Meta:
        model = SchedulingEventLog
        fields = "__all__"

    def create(self, validated_data):

        # Prompt 17 §7: limit the log to 150 rows. The count -> delete -> insert
        # below is three statements; two concurrent writers (a run finishing
        # while a stop signal logs, or the mule's cull racing a run's error
        # write) could interleave them - both could pass the count check, or
        # the trim could delete a row the other writer just committed. One
        # transaction makes the trim atomic; the insert itself was already a
        # single statement. (`clear-event-log-data` is a single DELETE and
        # cannot interleave inside this block either way - the race analysis
        # is in docs/schedule-jobs.md §7.)
        with transaction.atomic():
            query = SchedulingEventLog.objects.count()

            if query > 150:
                last_events = SchedulingEventLog.objects.order_by("-last_event")[:100].values_list("id", flat=True)
                SchedulingEventLog.objects.exclude(id__in=list(last_events)).delete()

            instance = self.Meta.model(**validated_data)
            instance.save()

        return instance


class SchedulingPriorityItemSerializer(serializers.ModelSerializer[SchedulingPriorityItem]):
    class Meta:
        model = SchedulingPriorityItem
        fields = "__all__"
