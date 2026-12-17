from rest_framework import serializers
from .models import Header, Group, Step, BackupInternal, BackupExternal, BackupEventLog


class HeaderSerializer(serializers.ModelSerializer[Header]):
    # serializer with formatted date input and output
    earliest_date = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")
    completion_date = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")
    created = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")
    last_update = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")
    activation_date = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")

    class Meta:
        model = Header
        read_only_fields = ["prefix", "code", "name", "created"]
        fields = [
            "prefix",
            "title",
            "id",
            "code",
            "name",
            "created",
            "activation_date",
            "last_update",
            "earliest_date",
            "completion_date",
            "budget_code",
            "involved",
            "state",
            "priority",
            "description",
            "filenames",
        ]


class HeaderCreationSerializer(serializers.ModelSerializer[Header]):
    # serializer without formatted dates or read-only restrictions
    class Meta:
        model = Header
        fields = "__all__"


class HeaderListSerializer(serializers.ModelSerializer[Header]):
    last_update = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")

    class Meta:
        model = Header
        read_only_fields = ["prefix", "title", "code", "name", "state", "last_update"]
        fields = ["prefix", "title", "code", "name", "state", "last_update"]


class GroupSerializer(serializers.ModelSerializer[Group]):
    class Meta:
        model = Group
        fields = ["id", "label", "header_id", "description", "sample_type", "size", "prefix"]


class GroupBackupSerializer(serializers.ModelSerializer[Group]):
    # serializer with no restrictions
    class Meta:
        model = Group
        fields = "__all__"


class StepSerializer(serializers.ModelSerializer[Step]):
    # format date output
    start = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")
    stop = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")

    class Meta:
        model = Step
        fields = "__all__"


class StepBackupSerializer(serializers.ModelSerializer[Step]):
    # serializer with date formatting
    class Meta:
        model = Step
        fields = "__all__"


class UtilizationRequestSerializer(serializers.Serializer):
    """The body of `get-utilization-data` (prompt 14 §4).

    Twelve keys, all read directly by `runsheets/utilization.py`. Before this serializer
    every one of them was indexed without a guard: a missing flag was a `KeyError` and
    `month=13` a `ValueError`, both raised **outside** the view's `try:` block, so the
    answer was Django's HTML 500 - and only on a month that had rows, because the worker
    returns before it reads the flags on an empty one. That inconsistency is the reason
    this exists.

    `month`/`year` are *not* `required` here: the view checks their presence first and
    answers its pinned **404** `Insufficient input information!`, which is contract
    (`tests/test_runsheets_contract.py::MISSING_KEY_TABLE`). When they are present they
    are validated: a year outside `datetime`'s range or a month outside 1..12 would
    otherwise raise inside `month_window`.

    The ten flags are booleans and **all** required - a silently defaulted flag would drop
    a column from the report without telling anyone, which is the same class of silent
    loss as the sample-amount bug this prompt fixes. `include_all` decides whether the
    flags are consulted at all, but it is read either way, so it is required too.
    """

    year = serializers.IntegerField(min_value=1, max_value=9999, required=False)
    month = serializers.IntegerField(min_value=1, max_value=12, required=False)

    include_all = serializers.BooleanField()
    category = serializers.BooleanField()
    recipe = serializers.BooleanField()
    code = serializers.BooleanField()
    author = serializers.BooleanField()
    title = serializers.BooleanField()
    amount = serializers.BooleanField()
    duration = serializers.BooleanField()
    tool = serializers.BooleanField()
    operator = serializers.BooleanField()


class BackupInternalSerializer(serializers.ModelSerializer[BackupInternal]):
    last_update = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")

    class Meta:
        model = BackupInternal
        read_only_fields = ["last_update"]
        fields = "__all__"

    def validate_headers(self, value):

        if value.size > 1000 * 1024 * 1024:
            raise serializers.ValidationError("File size is too large! Max 1 Gb!")

        return value

    def validate_groups(self, value):

        if value.size > 1000 * 1024 * 1024:
            raise serializers.ValidationError("File size is too large! Max 1 Gb!")

        return value

    def validate_steps(self, value):

        if value.size > 1000 * 1024 * 1024:
            raise serializers.ValidationError("File size is too large! Max 1 Gb!")

        return value


class BackupExternalSerializer(serializers.ModelSerializer[BackupExternal]):
    last_update = serializers.DateTimeField(required=False, format="%Y-%m-%dT%H:%M")

    class Meta:
        model = BackupExternal
        read_only_fields = ["last_update"]
        fields = "__all__"

    def validate_backup(self, value):

        if value.size > 5000 * 1024 * 1024:
            raise serializers.ValidationError("File size is too large! Max 5 Gb!")

        return value


class BackupEventLogSerializer(serializers.ModelSerializer[BackupEventLog]):
    last_event = serializers.DateTimeField(required=False, format="%Y-%m-%dT%H:%M")

    class Meta:
        model = BackupEventLog
        fields = "__all__"

    def create(self, validated_data):

        # limit number of logged events
        query = BackupEventLog.objects.count()

        if query > 50:
            last_events = BackupEventLog.objects.order_by("-last_event")[:40].values_list("id", flat=True)
            BackupEventLog.objects.exclude(id__in=list(last_events)).delete()

        instance = self.Meta.model(**validated_data)
        instance.save()

        return instance
