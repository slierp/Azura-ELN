import json
import logging
from datetime import time, timedelta

from rest_framework import serializers
from .models import SampleType, ProcessCategory, ProcessRecipe, Tool, ToolQualification
from .models import BackupInternal, BackupExternal, BackupEventLog

logger = logging.getLogger("azura.resources")

# `previous_id` is **server-maintained** (prompt 10 §3): every write route renumbers its
# ordering group in the same transaction, so a client-supplied value is overwritten
# immediately. It is deliberately *not* declared `read_only`: the backup restore path
# (`shared/backup.py:645-676`) writes rows **through these same serializers**, and a
# read-only declaration would silently reset the ordering of a restored table to `0`.


class SampleTypeSerializer(serializers.ModelSerializer[SampleType]):
    class Meta:
        model = SampleType
        fields = "__all__"

    def validate_name(self, value):
        """Prompt 10 §2: `unique=True` on `name` is case-**sensitive** in PostgreSQL, so
        `Beta` and `beta` are two rows the frontend renders as one name;
        `UniqueConstraint(Lower('name'), name='unique_sampletype_name_ci')` in
        `resources/models.py` is what prevents that. DRF cannot turn an **expression**
        constraint into a field validator, so without this check the collision would reach
        the client as Django's HTML `Server Error (500)` page instead of the
        `{"detail": "{'name': [… already exists…]}"}` envelope a same-case duplicate
        already answers (pinned in `tests/test_resources_contract.py`). The check
        reproduces that envelope; the constraint stays the backstop for the race, and
        the row being edited is excluded so a partial edit does not collide with itself.
        """
        if value is None:
            return value

        clashing = SampleType.objects.filter(name__iexact=value)
        if self.instance is not None:
            clashing = clashing.exclude(id=self.instance.pk)

        if clashing.exists():
            raise serializers.ValidationError("A sample type with this name already exists, ignoring case!")
        return value


class ProcessCategorySerializer(serializers.ModelSerializer[ProcessCategory]):
    class Meta:
        model = ProcessCategory
        fields = "__all__"

    def validate_name(self, value):
        # The case-insensitive rule of `unique_processcategory_name_ci`
        # (`resources/models.py`), same envelope as `SampleTypeSerializer`.
        if value is None:
            return value

        clashing = ProcessCategory.objects.filter(name__iexact=value)
        if self.instance is not None:
            clashing = clashing.exclude(id=self.instance.pk)

        if clashing.exists():
            raise serializers.ValidationError("A category with this name already exists, ignoring case!")
        return value


class ProcessRecipeSerializer(serializers.ModelSerializer[ProcessRecipe]):
    class Meta:
        model = ProcessRecipe
        fields = "__all__"

    # Prompt 10 §4: the two durations are `DurationField`s, and DRF does **not** carry a
    # model field's `MinValueValidator` over to a duration field the way it does for
    # integers, so the negative guard has to live here. A negative step duration makes
    # the scheduler's `time_fixed + time_per_batch * no_batches` nonsense (it clamps the
    # sum to zero afterwards, which hides the bad row rather than reporting it).
    def validate_time_fixed(self, value):
        if value is not None and value < timedelta(0):
            raise serializers.ValidationError("time_fixed cannot be negative!")
        return value

    def validate_time_per_batch(self, value):
        if value is not None and value < timedelta(0):
            raise serializers.ValidationError("time_per_batch cannot be negative!")
        return value

    def validate_custom_settings(self, value):
        """One shape: **null** or a JSON **list**. Nothing in this backend reads the
        contents - the only readers are `create/edit-processrecipe` themselves,
        `runsheets/views.py:842` (which reads the `Step` copy of the row, not this column)
        and the Angular frontend, which is why the model comment says an empty list
        "does not work": the frontend sends `null` for "no settings".

        A JSON *string* that parses into a list is accepted and **decoded**, because
        that is the shape 8 of the 14 deployed `resources_processrecipe` rows already
        hold (measured in `prompts/developmentdb_backup.sql`, the double encoding of
        defect C21); refusing it outright would make those rows uneditable until the
        operator ran the repair in `resources/migrations/0002_...`. Anything that is
        neither null, a list, nor a string holding a list is refused.
        """
        if value is None or isinstance(value, list):
            return value

        if isinstance(value, str):
            try:
                decoded = json.loads(value)
            except ValueError:
                raise serializers.ValidationError("custom_settings must be a JSON array or null!") from None
            if isinstance(decoded, list):
                logger.warning("integrity event=custom_settings_decoded_on_write rows=1")
                return decoded
            raise serializers.ValidationError("custom_settings must be a JSON array or null!")

        raise serializers.ValidationError("custom_settings must be a JSON array or null!")


class ToolSerializer(serializers.ModelSerializer[Tool]):
    # format date output
    start_time = serializers.TimeField(format="%H:%M")
    end_time = serializers.TimeField(format="%H:%M")

    class Meta:
        model = Tool
        fields = "__all__"

    def validate_name(self, value):
        """The case-insensitive rule of `unique_tool_name_ci` (`resources/models.py`).

        `Tool` is one table discriminated by `object_type`, so the name is unique
        **across tools and operators alike**: `create-operator` cannot reuse the name of
        a tool. Prompt 10 §2 asked whether that is intended and the answer kept here is
        yes (the `id` of the row is what every other table and the frontend point at, and
        a `(name, object_type)` constraint would be a schema change the frontend was never
        asked for); the refusal wording says so, because the caller otherwise sees a
        collision with a row it does not consider the same kind of object.
        """
        if value is None:
            return value

        clashing = Tool.objects.filter(name__iexact=value)
        if self.instance is not None:
            clashing = clashing.exclude(id=self.instance.pk)

        if clashing.exists():
            raise serializers.ValidationError("A tool or operator with this name already exists, ignoring case!")
        return value

    def validate_week_days(self, value):
        """`None` = every weekday, `0` = **never** available - prompt 10 §4 chose the first
        reading and refuses the second, because a tool whose bit mask is all zeroes is
        silently unselectable forever (`scheduling/utils.py::process_resource_availability`
        zeroes its load on every day). Out-of-domain values are refused by the model's
        own `MinValueValidator(0)`/`MaxValueValidator(0b1111111)`, which DRF carries over
        to the generated field, so only the `0` case needs a message of its own.
        """
        if value == 0:
            raise serializers.ValidationError("week_days = 0 selects no day at all; leave it null for every day!")
        return value

    def validate(self, attrs):
        """The `start_time`/`end_time` pair (prompt 10 §4).

        `process_resource_availability` (`scheduling/utils.py:783`) treats
        `start_time == end_time` as "no restriction", and both columns default to
        `'00:00'`. So a body setting one side only - `09:00`/`00:00` - does not mean
        "ends at midnight", it means **no restriction at all**, i.e. the other side of
        what the caller asked for. The pair is therefore only ever written whole:

        * both `'00:00'`  -> no restriction (the default, legal);
        * one side `'00:00'`, the other not -> refused;
        * `start_time > end_time` -> refused: the scheduler's own sanity check for
          business hours (`scheduling/utils.py:239`) disables the window in exactly that
          case, so an overnight window has no meaning in this application.

        A `partial=True` edit carries only the keys the body sent, so the side it did not
        send is read from `self.instance`; for a create the model defaults (`models.py:49-50`)
        supply `'00:00'`.
        """
        midnight = time(0, 0)

        def side(name):
            if name in attrs:
                return attrs[name]
            if self.instance is not None:
                return getattr(self.instance, name, None)
            return midnight  # `Tool.start_time`/`end_time` default to '00:00'

        start, end = side("start_time"), side("end_time")

        if start is None or end is None:
            return attrs

        if (start == midnight) != (end == midnight):
            raise serializers.ValidationError(
                "start_time and end_time are set together: a 00:00 side disables the whole window!"
            )

        if start > end:
            raise serializers.ValidationError("start_time must not be later than end_time!")

        return attrs


class ToolQualificationSerializer(serializers.ModelSerializer[ToolQualification]):
    class Meta:
        model = ToolQualification
        read_only_fields = ["object_type"]
        fields = ["id", "object_type", "object_id", "category_id"]


class BackupInternalSerializer(serializers.ModelSerializer[BackupInternal]):
    last_update = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")

    class Meta:
        model = BackupInternal
        fields = "__all__"

    def validate_sampletypes(self, value):

        if value.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("File size is too large! Max 10 Mb!")

        return value

    def validate_categories(self, value):

        if value.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("File size is too large! Max 10 Mb!")

        return value

    def validate_recipes(self, value):

        if value.size > 1000 * 1024 * 1024:
            raise serializers.ValidationError("File size is too large! Max 1 Gb!")

        return value

    def validate_tools(self, value):

        if value.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("File size is too large! Max 10 Mb!")

        return value

    def validate_qualificationss(self, value):

        if value.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("File size is too large! Max 10 Mb!")

        return value


class BackupExternalSerializer(serializers.ModelSerializer[BackupExternal]):
    last_update = serializers.DateTimeField(required=False, format="%Y-%m-%dT%H:%M")

    class Meta:
        model = BackupExternal
        fields = "__all__"

    def validate_backup(self, value):

        if value.size > 100 * 1024 * 1024:
            raise serializers.ValidationError("File size is too large! Max 100 Mb!")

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
