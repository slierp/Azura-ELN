"""Prompt 13 §2 data repair, run **before** `0004_...` makes `previous_id` NOT NULL and
builds the uniqueness constraint on top of it.

`Step.previous_id` used to be nullable with no default, and add-step computed the new
ordinal from an unlocked read (`...order_by('previous_id').last()`), so two concurrent
adds could write the same ordinal, and a request that died between the read and the
write could leave NULLs or gaps. The scheduler walks sheets in `previous_id` order and
`get-runsheet-data` answers in it, so a duplicate or a gap silently reorders or hides
steps - and the constraint in `0004_...` cannot be built on data that violates it.

Measured against the deployed dev data (`prompts/developmentdb_backup.sql`), which is
what this migration has to survive:

| Repair | Rows found |
|---|---|
| `previous_id IS NULL` | **0** |
| sheets whose ordinals are not exactly 0..n-1 (duplicate or gap) | **0** |

So on the deployed data the repair is a no-op - it still runs, because the racy
add-step was reachable in production and the repair is what makes the constraint
buildable. The repair itself lives in `runsheets/integrity.py` and is exercised
directly by `tests/test_runsheets_steps.py`; its docstring records the one coupling it
does not fix (backup restore of a pre-D archive now fails loudly on the constraint).
"""

from django.db import migrations


def repair_rows(apps, schema_editor):
    """The repair itself; every count is logged by `renumber_broken_sheets`.

    `apps` is unused on purpose: `runsheets/integrity.py` works against the real
    models, the same way `resources/integrity.py` works against raw column names.
    """
    # Imported inside the operation on purpose: `runsheets/integrity.py` imports the
    # app's models, and a migration body must not do that at module import time.
    from runsheets.integrity import renumber_broken_sheets

    renumber_broken_sheets()


def no_reverse(apps, schema_editor):
    """The repair is not undone: re-breaking a sheet's ordinals is never wanted."""
    pass


class Migration(migrations.Migration):

    dependencies = [("runsheets", "0002_alter_group_options")]

    operations = [migrations.RunPython(repair_rows, no_reverse)]