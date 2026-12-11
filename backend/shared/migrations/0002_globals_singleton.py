# Data migration (prompts/07 §4): the `Globals` singleton must exist.

from django.db import migrations


def create_globals_singleton(apps, schema_editor):
    """`Globals.objects.get_or_create(pk=1)` on the versioned model.

    Every read of this row in the project is `Globals.objects.get(pk=1)` wrapped in a
    `try:`/`except:` (six places at the time of writing), so on an install where the row
    was never inserted the failure is *silent*: the iCal feed and the timezone helpers
    fall back to defaults, and 2FA enforcement is decided by whichever handler happens
    to run. Nothing in the project creates the row — not `0001_initial`, not
    `createsuperuser`, not any fixture — so a fresh deployment has a database whose
    global settings do not exist, and `get-globals` answers **HTTP 200 with an empty
    body** (measured 2026-12-10).

    The model's own defaults are the safe ones (`enforce_2fa=True`), so creating the row
    fails closed: an install without an operator-set `Globals` enforces 2FA.

    `shared/utils.py::ensure_globals_row()` is the same `get_or_create` for runtime use
    (a management command, a test that wants the row); the migration deliberately uses
    `apps.get_model` instead of importing it, as Django's own guidance requires —
    migrations must work against the historical model state, and `shared/utils.py` also
    pulls in Pillow and the token generators.
    """
    Globals = apps.get_model("shared", "Globals")
    Globals.objects.get_or_create(pk=1)


class Migration(migrations.Migration):
    """Seed the `Globals(pk=1)` row.

    The reverse is a **no-op**: a rollback of this migration must not delete a row an
    operator may have configured in the meantime (it holds `ical_password`,
    `enforce_2fa` and the feed settings). Deleting it on reverse would turn an
    `unmigrate` into an outage of the scheduling feed.
    """

    dependencies = [
        ("shared", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(create_globals_singleton, migrations.RunPython.noop),
    ]
