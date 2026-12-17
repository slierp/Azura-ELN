"""Prompt 13 §2 schema: `previous_id` becomes NOT NULL with default 0, and a sheet gets
at most one step per ordinal.

`0003_integrity_repairs` guarantees the data satisfies the constraint; this is what
makes the guarantee stick for every writer that comes after. The `AlterField` matches
`runsheets/models.py` exactly - `manage.py makemigrations runsheets --check` is clean
against it.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("runsheets", "0003_integrity_repairs"),
    ]

    operations = [
        migrations.AlterField(
            model_name='step',
            name='previous_id',
            field=models.PositiveSmallIntegerField(blank=True, default=0),
        ),
        migrations.AddConstraint(
            model_name='step',
            constraint=models.UniqueConstraint(
                fields=('header_id', 'previous_id'),
                name='unique_step_ordinal_per_sheet'),
        ),
    ]
