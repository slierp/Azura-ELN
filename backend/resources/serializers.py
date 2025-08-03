from rest_framework import serializers
from .models import SampleType, ProcessCategory, ProcessRecipe, Tool, ToolQualification
from .models import BackupInternal, BackupExternal, BackupEventLog

class SampleTypeSerializer(serializers.ModelSerializer[SampleType]):

    class Meta:
        model = SampleType
        fields = '__all__'

class ProcessCategorySerializer(serializers.ModelSerializer[ProcessCategory]):

    class Meta:
        model = ProcessCategory
        fields = '__all__'

class ProcessRecipeSerializer(serializers.ModelSerializer[ProcessRecipe]):

    class Meta:
        model = ProcessRecipe
        fields = '__all__'

class ToolSerializer(serializers.ModelSerializer[Tool]):
    # format date output
    start_time = serializers.TimeField(format="%H:%M")
    end_time = serializers.TimeField(format="%H:%M")

    class Meta:
        model = Tool
        fields = '__all__'

class ToolQualificationSerializer(serializers.ModelSerializer[ToolQualification]):

    class Meta:
        model = ToolQualification
        read_only_fields = ['object_type']
        fields = ['id','object_type','object_id','category_id']

class BackupInternalSerializer(serializers.ModelSerializer[BackupInternal]):
  last_update = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")   

  class Meta:
        model = BackupInternal
        fields = '__all__'

  def validate_sampletypes(self,value):

    if value.size > 10 * 1024 * 1024:
        raise serializers.ValidationError("File size is too large! Max 10 Mb!")

    return value

  def validate_categories(self,value):

    if value.size > 10 * 1024 * 1024:
        raise serializers.ValidationError("File size is too large! Max 10 Mb!")

    return value

  def validate_recipes(self,value):

    if value.size > 1000 * 1024 * 1024:
        raise serializers.ValidationError("File size is too large! Max 1 Gb!")

    return value

  def validate_tools(self,value):

    if value.size > 10 * 1024 * 1024:
        raise serializers.ValidationError("File size is too large! Max 10 Mb!")

    return value

  def validate_qualificationss(self,value):

    if value.size > 10 * 1024 * 1024:
        raise serializers.ValidationError("File size is too large! Max 10 Mb!")

    return value

class BackupExternalSerializer(serializers.ModelSerializer[BackupExternal]):
  last_update = serializers.DateTimeField(required=False,format="%Y-%m-%dT%H:%M")   

  class Meta:
        model = BackupExternal
        fields = '__all__'

  def validate_backup(self,value):

    if value.size > 100 * 1024 * 1024:
        raise serializers.ValidationError("File size is too large! Max 100 Mb!")

    return value

class BackupEventLogSerializer(serializers.ModelSerializer[BackupEventLog]):
    last_event = serializers.DateTimeField(required=False,format="%Y-%m-%dT%H:%M")
    
    class Meta:
        model = BackupEventLog
        fields = '__all__'

    def create(self, validated_data):

        # limit number of logged events
        query = BackupEventLog.objects.count()

        if query > 50:
            last_events  = BackupEventLog.objects.order_by('-last_event')[:40].values_list('id',flat=True)
            BackupEventLog.objects.exclude(id__in=list(last_events)).delete()

        instance = self.Meta.model(**validated_data)
        instance.save()

        return instance