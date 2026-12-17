# Prompt 17 (Phase 6c): job-lifecycle integrity for `scheduling`.
#
# Three model changes, in dependency order:
#
# 1. `SchedulingPriorityItem` gains unique constraints on `header_id` and
#    `order` (prompt 17 §4). The list is consumed as a sequence ordered by
#    `order`, so duplicates make the schedule ambiguous. The constraints
#    cannot go onto a table that may already hold duplicates - the RunPython
#    below deduplicates first:
#      * duplicate `header_id`: keep the highest-priority row (lowest
#        `order`), tie-break lowest `id`;
#      * duplicate `order`: keep the lowest `id` (the row written first).
#    Both rules match what the consumer does with the list (first occurrence
#    in `order_by('order')` wins); nothing here is a guess about production
#    data - the endpoint writes 0..n-1 with distinct headers, so any duplicate
#    rows are hand-edited or raced writes, and either rule collapses them to
#    the sequence the endpoint would have produced.
#
# 2. `RecurringAutomaticUpdate.last_run` (prompt 17 §6): the "actually ran"
#    stamp, separate from the `auto_now` edit stamp. Nullable: a row that has
#    never run reads `last_run or last_update` until the first run.
#
# 3. `ScheduleCreationSettings.schedule_start` loses `auto_now_add` and gains
#    `default=timezone.now` (prompt 17 §5). Both are Python-side; the column
#    itself is unchanged (Django puts no DB default on DateTimeFields), so
#    this AlterField emits no SQL - it exists so the migration state matches
#    the model and `makemigrations --check` stays quiet. The behaviour change
#    (a supplied value now survives the create path) is in `models.py`.

import django.utils.timezone
from django.db import migrations, models


def deduplicate_priority_items(apps, schema_editor):
    """Collapse duplicate rows before the unique constraints are added."""
    SchedulingPriorityItem = apps.get_model('scheduling', 'SchedulingPriorityItem')

    # duplicate header_id: keep the lowest (order, id) per header
    stale_ids = []
    seen_headers = set()
    for row in SchedulingPriorityItem.objects.order_by('header_id', 'order', 'id'):
        if row.header_id_id in seen_headers:
            stale_ids.append(row.pk)
        else:
            seen_headers.add(row.header_id_id)

    # duplicate order: keep the lowest id per order
    seen_orders = set()
    for row in SchedulingPriorityItem.objects.order_by('order', 'id'):
        if row.order in seen_orders:
            stale_ids.append(row.pk)
        else:
            seen_orders.add(row.order)

    if stale_ids:
        SchedulingPriorityItem.objects.filter(pk__in=set(stale_ids)).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('scheduling', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(deduplicate_priority_items, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='schedulingpriorityitem',
            constraint=models.UniqueConstraint(fields=['header_id'], name='scheduling_priority_unique_header'),
        ),
        migrations.AddConstraint(
            model_name='schedulingpriorityitem',
            constraint=models.UniqueConstraint(fields=['order'], name='scheduling_priority_unique_order'),
        ),
        migrations.AddField(
            model_name='recurringautomaticupdate',
            name='last_run',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name='schedulecreationsettings',
            name='schedule_start',
            field=models.DateTimeField(default=django.utils.timezone.now),
        ),
    ]
