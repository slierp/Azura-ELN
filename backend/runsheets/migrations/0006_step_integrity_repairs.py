"""Prompt 13 §3 (commit F) data migration: repair the batch sizes that predate the
new `MinValueValidator(1)`, then report - without rewriting - what the new write
checks refuse and the two populations they cannot reach.

`Step.batch_size` is nullable and `add-step` copies whatever the recipe holds
verbatim, so before prompt 10 validated the recipe side a recipe could carry
`batch_size = 0`, and the scheduler computes `amount / batch_size`: a 0 yields
`inf`, not `NaN`, so the `fillna(0)` guard never fires and the step's duration is
nonsense. The model validator stops new rows; `normalise_step_batch_size` repairs
the old ones. NULL is left alone on purpose - it is the schema's "no batching"
marker (`None` -> NaN -> the fillna(0) guard catches it) - and `report_step_values`
counts it next to the other out-of-domain populations: the four `*_needed`-without-
capability pairs (the scheduler collapses them silently; commit G's write guard now
refuses them at the door, so these counts measure the rows written before that guard),
`selection_method > 5` (the fall-through-to-all-groups value, F9) and steps whose
`(process_category, process_recipe)` name pair no longer resolves in `resources`.

Measured against the deployed dev data (`prompts/developmentdb_backup.sql`), which
is what this migration has to survive - 9 step rows over 2 sheets:

| Repair / report                                    | Rows found |
|---------------------------------------------------|------------|
| `batch_size < 1` (repaired to 1)                  | **0**      |
| `batch_size IS NULL` (reported)                   | **0**      |
| `selection_method > 5` (reported)                 | **0**      |
| `*_needed` True while its capability twin False   | **0** each |
| `(process_category, process_recipe)` unresolvable | **0**      |

So on the deployed data the repair is a no-op and the report is all zeroes - it
still runs, because the migration is the standing instrument every deployment this
reaches reports through, and because the `*_needed` pairs are the population commit
G's write guard now refuses (the counts here are the rows that predate it). The
functions live in
`runsheets/integrity.py` and are exercised directly by
`tests/test_runsheets_steps.py`.
"""

from django.db import migrations


def repair_and_report(apps, schema_editor):
    """The repair and the report; every count is logged by the two functions.

    `apps` is unused on purpose: `runsheets/integrity.py` works against the real
    models, the same way `resources/integrity.py` works against raw column names.
    """
    # Imported inside the operation on purpose: `runsheets/integrity.py` imports the
    # app's models, and a migration body must not do that at module import time.
    from runsheets.integrity import normalise_step_batch_size, report_step_values

    normalise_step_batch_size()
    report_step_values()


def no_reverse(apps, schema_editor):
    """The repair is not undone: putting a 0 batch size back is never wanted, and
    the report half writes nothing."""
    pass


class Migration(migrations.Migration):

    dependencies = [("runsheets", "0005_alter_step_batch_size")]

    operations = [migrations.RunPython(repair_and_report, no_reverse)]