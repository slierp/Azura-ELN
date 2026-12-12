"""Prompt 10 §2/§4 data repairs, run **before** `0003_...` adds the constraints.

The repairs are needed for two reasons: the new uniqueness constraints cannot be built
on data that already violates them, and two of the bad shapes corrupt the scheduler
(defect class of C9/C31, described in `prompts/10-sub-resources-crud.md` §2/§4). Every
statement lives in `resources/integrity.py` as **raw SQL against the column names**
(`category_id_id`, `object_id_id`, `parent_id_id`), so
the migration is independent of the model state, and the same functions are exercised
directly by `tests/test_resources_crud.py`.

Measured against the deployed dev data (`prompts/developmentdb_backup.sql`), which is
what this migration has to survive:

| Repair | Rows found |
|---|---|
| `ToolQualification` duplicate `(category_id, object_id)` pairs | **0** — the deployed dump holds 22 rows over 22 distinct pairs, re-verified on `azura_prodcopy` after `0003_...` built `unique_qualification_pair` on top of them. Duplicates are reachable only through the racy read-then-write check of `add-qualification`, which is why the dedupe and the constraint ship anyway (`tests/test_resources_crud.py::test_the_repair_of_duplicate_qualifications_keeps_the_lowest_id`) |
| `resources_processrecipe.batch_size < 1` | 0 |
| `custom_settings` stored as a JSON **string** holding a JSON array | 8 of 14 |
| case-insensitive `name` collisions in the three unique columns | 0 |
| `Tool.week_days = 0` / above `0b1111111` / half-set time pair | reported, **not** rewritten |

`week_days`, the time pair and any `Tool` availability oddity are deliberately
**reported only**: flipping a permanently-unavailable tool into an every-day tool
(or the other way round) changes which equipment production schedules, and that is
an operator decision per row, not a migration's guess.
"""

from django.db import migrations


def repair_rows(apps, schema_editor):
    """The repairs themselves; each returns its row count and logs it.

    `apps` is unused on purpose: every helper below is raw SQL against the *column*
    names (`category_id_id`, `object_id_id`, `parent_id_id`), so the operation does not
    depend on the model state the migration framework hands it.
    """
    # Imported inside the operation on purpose: `resources/integrity.py` imports the
    # app's models, and a migration body must not do that at module import time.
    from resources.integrity import (case_colliding_names,
                                     decode_double_encoded_custom_settings,
                                     dedupe_qualification_pairs,
                                     normalise_recipe_batch_size,
                                     report_tool_availability_values)

    dedupe_qualification_pairs()
    normalise_recipe_batch_size()
    decode_double_encoded_custom_settings()

    # A collision has to be resolved by hand - a name is what every other row and the
    # frontend point at - so the migration names the offending rows and stops, instead
    # of letting the index build in `0003_...` die with an opaque `IntegrityError`.
    collisions = case_colliding_names()
    if collisions:
        details = "; ".join(f"{table}: {names!r} collide as {lowered!r} in {count} rows"
                            for table, lowered, count, names in collisions)
        raise RuntimeError(
            "resources: case-insensitive name collisions must be resolved before the "
            f"unique constraints can be created - {details}")

    report_tool_availability_values()


def no_reverse(apps, schema_editor):
    """The repairs are not undone: normalising a row back to a corrupt value is never wanted."""
    pass


class Migration(migrations.Migration):

    dependencies = [("resources", "0001_initial")]

    operations = [migrations.RunPython(repair_rows, no_reverse)]
