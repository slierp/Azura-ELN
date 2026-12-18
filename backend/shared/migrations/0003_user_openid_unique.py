# H2 (prompts/23 §3): `User.openid` becomes unique — and existing duplicates are
# repaired BEFORE the constraint lands, because `unique=True` on an existing table
# fails outright while duplicates are present, and a failed migration during a deploy
# is an outage.
#
# `openid` is the value the auto-login cookie carries and the only handle
# `AutoLoginView` has on a user, so re-assigning it here **logs those users out of
# auto-login** — every cookie that carried the old value stops matching at
# `User.objects.filter(openid=...).first()`. That is the correct outcome (two rows
# holding one openid means `.first()` picks arbitrarily today), but an operator
# reading the deploy log deserves to know: every reassignment is logged below as
# `auth event=openid_duplicate_reassigned`.

import logging
import uuid

from django.db import migrations, models
from django.db.models import Count

logger = logging.getLogger("azura")


def reassign_duplicate_openids(apps, schema_editor):
    """Give every duplicate `openid` a fresh value, keeping the lowest-pk row.

    The keeper rule is the prompt's: of the rows sharing an `openid`, the one with
    the smallest primary key keeps the value; every other row is re-assigned a fresh
    `uuid.uuid4()` **and** has `openid_2fa` reset to `False`, exactly like the runtime
    rotation in `shared/views.py::rotate_openid` — the 2FA flag was earned by the
    credential being destroyed and must not survive its owner's change.

    `NULL` handling, proven rather than assumed: the column is NOT NULL. The model
    (`shared/models.py`) declares no `null=True`, `shared/migrations/0001_initial.py`
    created it without one, and `tests/test_migrations_baseline.py` pins both the model
    flag and the live column's nullability. So no NULL duplicates can exist, and even
    if one ever did, PostgreSQL's unique index treats NULLs as distinct — `unique=True`
    is safe from that angle either way.

    The queryset `.update()` writes the column directly, which sidesteps the field's
    `editable=False` (that flag governs forms and serializers, never the ORM) and
    avoids a read-modify-write that a concurrent login could resurrect.
    """
    User = apps.get_model("shared", "User")

    duplicated_openids = (
        User.objects.values("openid")
        .annotate(how_many=Count("id"))
        .filter(how_many__gt=1)
        .order_by("openid")
        .values_list("openid", flat=True)
    )

    for openid in duplicated_openids:
        rows = list(User.objects.filter(openid=openid).order_by("pk"))
        # rows[0] is the keeper (smallest primary key); it is never touched.
        for row in rows[1:]:
            User.objects.filter(pk=row.pk).update(openid=uuid.uuid4(), openid_2fa=False)
            # The openid value itself is credential material (it travels in the
            # auto-login cookie); the 4-character name is what the rest of this
            # project logs, so the name is what this logs.
            logger.info("auth event=openid_duplicate_reassigned user=%s migration=shared.0003", row.name)


class Migration(migrations.Migration):
    """Make `User.openid` unique, after repairing existing duplicates.

    Forward: `RunPython` re-assigns (and logs) every duplicate, then `AlterField`
    adds the unique constraint — which in PostgreSQL is a unique index, so the
    auto-login lookup stops being a sequential scan of `shared_user`.

    Backward: the data step is a **no-op** — you cannot un-rotate a value you did not
    record, and restoring the old duplicates would re-create the ambiguity the forward
    pass removed. The `AlterField` reverses on its own (the constraint is dropped).
    """

    dependencies = [
        ("shared", "0002_globals_singleton"),
    ]

    operations = [
        migrations.RunPython(reassign_duplicate_openids, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="user",
            name="openid",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
    ]
