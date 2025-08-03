from rest_framework import serializers
from .models import ScheduleCreationSettings, WaitItem, ToolItem, RecurringAutomaticUpdate, SchedulingEventLog, SchedulingPriorityItem

class ScheduleCreationSerializer(serializers.ModelSerializer[ScheduleCreationSettings]):
    # serializer with formatted date input and output
    start_time = serializers.TimeField(format="%H:%M")
    end_time = serializers.TimeField(format="%H:%M")
    last_update = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")
    schedule_start = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")

    class Meta:
        model = ScheduleCreationSettings
        fields = ['id','start_time','end_time','week_days','schedule_duration','last_update',
                  'schedule_start_now','schedule_start','strict_prioritization','business_block','replace_existing']

class WaitItemSerializer(serializers.ModelSerializer[WaitItem]):
    start = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")
    stop = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")

    class Meta:
        model = WaitItem
        read_only_fields = ['name','prefix','code','object_type','header_id','previous_id']
        fields = ['step_id','prefix','code','name','start','stop','id','user_id','user_booking','object_type','header_id','previous_id']

class WaitItemSchedulingSerializer(serializers.ModelSerializer[WaitItem]):

    class Meta:
        model = WaitItem
        read_only_fields = ['name','prefix','code','object_type','header_id','previous_id']
        fields = ['step_id','prefix','code','name','start','stop','id','user_id','user_booking','object_type','header_id','previous_id']

class ToolItemSerializer(serializers.ModelSerializer[ToolItem]):
    start = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")
    stop = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")

    class Meta:
        model = ToolItem
        read_only_fields = ['name','prefix','code','object_type','header_id','previous_id']
        fields = ['step_id','prefix','code','name','start','stop','id','user_id','user_booking','object_id',
                  'object_type','block','header_id','previous_id']

class ToolItemSchedulingSerializer(serializers.ModelSerializer[ToolItem]):

    class Meta:
        model = ToolItem
        read_only_fields = ['name','prefix','code','object_type','header_id','previous_id']
        fields = ['step_id','prefix','code','name','start','stop','id','user_id','user_booking','object_id',
                  'object_type','block','header_id','previous_id']

class RecurringUpdateSerializer(serializers.ModelSerializer[RecurringAutomaticUpdate]):
    update_time = serializers.TimeField(format="%H:%M")

    class Meta:
        model = RecurringAutomaticUpdate
        fields = ['update_time','week_days','include_ongoing','clear_all','clear_old','enable']

class SchedulingEventLogSerializer(serializers.ModelSerializer[SchedulingEventLog]):
    last_event = serializers.DateTimeField(required=False,format="%Y-%m-%dT%H:%M")
    schedule_start = serializers.DateTimeField(required=False,format="%Y-%m-%dT%H:%M")
    start_time = serializers.TimeField(required=False,format="%H:%M")
    end_time = serializers.TimeField(required=False,format="%H:%M")
    
    class Meta:
        model = SchedulingEventLog
        fields = '__all__'

    def create(self, validated_data):

        # limit number of logged events
        query = SchedulingEventLog.objects.count()

        if query > 150:
            last_events  = SchedulingEventLog.objects.order_by('-last_event')[:100].values_list('id',flat=True)
            SchedulingEventLog.objects.exclude(id__in=list(last_events)).delete()

        instance = self.Meta.model(**validated_data)
        instance.save()

        return instance

class SchedulingPriorityItemSerializer(serializers.ModelSerializer[SchedulingPriorityItem]):

    class Meta:
        model = SchedulingPriorityItem
        fields = '__all__'