"""
Seed step of `npm run e2e:up` (prompt 12 §C). Runs AFTER `manage.py loaddata
frontend/e2e/fixtures.json` against the throwaway database only.

What it does:

1. **Guards**: refuses any database outside the `azura_fe_e2e_*` prefix
   (same guard as e2e/lib/config.mjs - duplicated here on purpose so the
   script is safe to run by hand too).
2. **Re-stamps the time-relative rows**: every ToolItem/WaitItem keeps its
   intra-day UTC offsets and its day offset from the fixture's reference day,
   but lands on *today* - the static dumpdata timestamps would otherwise rot
   the "gantt shows >=2 item blocks today" check (the README admitted this).
3. **Inserts one DST-changeover item**: a ToolItem spanning the whole local
   day of Sun 25 Oct 2026 on Europe/Amsterdam (00:00 CEST -> 00:00 CET =
   25 real hours), so the prompt-11 gantt-geometry pass has changeover data
   no matter when the suite runs.
4. **Turns on TOOLB's availability** (08:00-18:00, all week days) so the
   write:scheduling suite can assert the blocking grid renders for a resource
   with `availability_set` on (none of the fixture rows had it).
5. **Turns 2FA enforcement off**: migration 0002 creates Globals(pk=1)
   fail-closed (`enforce_2fa=True`), which makes LoginView answer
   non-superuser logins with a 2FA handoff - HTTP 200 but NO session cookie
   (first live run: every plain-user API call 401'd). The suites assume the
   2FA-off deployment shape.
6. **Asserts the seed**: counts every model and fails immediately if a
   suite's precondition is missing - "the fixture did not load" must never
   surface as 30 selector failures.

Seeded names the assertions depend on (also in e2e/accounts.mjs):
TOOLA, TOOLB, OP1, OP2, vial, plate, prep, analysis, wash,
"E2E Alpha sheet" (1001), "E2E Beta sheet" (1002),
"FE probe run" (event log), "Ping from the fixture user" (message).
"""

import os
import sys
from datetime import datetime, time, timedelta, timezone

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings.e2e")
django.setup()

from django.conf import settings  # noqa: E402

from resources.models import (  # noqa: E402
    ProcessCategory,
    ProcessRecipe,
    SampleType,
    Tool,
    ToolQualification,
)
from runsheets.models import Group, Header, Step  # noqa: E402
from scheduling.models import (  # noqa: E402
    ScheduleCreationSettings,
    SchedulingEventLog,
    ToolItem,
    WaitItem,
)
from shared.models import Globals, Message, User  # noqa: E402

DB_PREFIX = "azura_fe_e2e_"

# Expected row counts AFTER this script ran (3 fixture toolitems + 1 DST item).
EXPECTED_COUNTS = {
    "shared.user": (User, 2),
    "shared.message": (Message, 2),
    "shared.globals": (Globals, 1),
    "resources.tool": (Tool, 4),
    "resources.toolqualification": (ToolQualification, 4),
    "resources.sampletype": (SampleType, 2),
    "resources.processcategory": (ProcessCategory, 3),
    "resources.processrecipe": (ProcessRecipe, 2),
    "runsheets.header": (Header, 2),
    "runsheets.group": (Group, 3),
    "runsheets.step": (Step, 3),
    "scheduling.toolitem": (ToolItem, 4),
    "scheduling.waititem": (WaitItem, 1),
    "scheduling.schedulingeventlog": (SchedulingEventLog, 2),
    "scheduling.schedulecreationsettings": (ScheduleCreationSettings, 1),
}


def main() -> None:
    db_name = settings.DATABASES["default"]["NAME"]
    if not db_name.startswith(DB_PREFIX):
        sys.exit(
            f"seed refusing to run: database '{db_name}' does not start with "
            f"'{DB_PREFIX}' - only throwaway e2e databases may be seeded"
        )
    print(f"[seed] database: {db_name} on {settings.DATABASES['default']['HOST']}")

    # --- accounts (the suites log in with exactly these) --------------------------
    admin = User.objects.filter(email="fe-probe@azura.local").first()
    plain = User.objects.filter(email="fe-user@azura.local").first()
    if admin is None or plain is None:
        sys.exit("[seed] fixture accounts missing - did `manage.py loaddata` run first?")
    if not (admin.is_superuser and admin.is_staff):
        sys.exit("[seed] fe-probe@azura.local is not staff+superuser - fixture corrupted")
    print(f"[seed] accounts: {admin.email} (admin) / {plain.email} (plain user)")

    # --- re-stamp the time-relative rows onto today --------------------------------
    tool_items = list(ToolItem.objects.all())
    wait_items = list(WaitItem.objects.all())
    items = [i for i in tool_items + wait_items if i.start is not None]
    if not items:
        sys.exit("[seed] no ToolItem/WaitItem rows - did `manage.py loaddata` run first?")
    utc = timezone.utc
    base_day = min(i.start for i in items).astimezone(utc).date()
    today = datetime.now(utc).date()
    shift = timedelta(days=(today - base_day).days)
    for item in items:
        item.start = item.start + shift
        item.stop = item.stop + shift
    # Two tables - bulk_update per model, never one mixed list.
    ToolItem.objects.bulk_update(tool_items, ["start", "stop"])
    WaitItem.objects.bulk_update(wait_items, ["start", "stop"])
    print(f"[seed] re-stamped {len(items)} items: fixture day {base_day} -> today {today}")

    # --- one item spanning the Oct-2026 DST changeover (Europe/Amsterdam) ----------
    # 25 Oct 2026 00:00 local = 24 Oct 22:00 UTC (CEST); 26 Oct 00:00 local
    # = 25 Oct 23:00 UTC (CET) -> a 25-real-hour span across the changeover.
    tool_a = Tool.objects.get(name="TOOLA")
    first_step = Step.objects.order_by("id").first()
    dst_start = datetime(2026, 10, 24, 22, 0, tzinfo=utc)
    dst_stop = datetime(2026, 10, 25, 23, 0, tzinfo=utc)
    _, created = ToolItem.objects.get_or_create(
        start=dst_start,
        stop=dst_stop,
        defaults={"step_id": first_step, "user_id": admin.pk, "object_id": tool_a, "block": False},
    )
    print(f"[seed] DST changeover item: {dst_start} -> {dst_stop} UTC ({'created' if created else 'already present'})")

    # --- TOOLB availability on (blocking-grid suite precondition) ------------------
    tool_b = Tool.objects.get(name="TOOLB")
    tool_b.availability_set = True
    tool_b.start_time = time(8, 0)
    tool_b.end_time = time(18, 0)
    tool_b.week_days = 0b1111111  # every day (bit 0 = Monday)
    tool_b.save(update_fields=["availability_set", "start_time", "end_time", "week_days"])
    print("[seed] TOOLB availability_set=True 08:00-18:00 all week days")

    # --- 2FA enforcement off (the plain fixture user must log in with password) ---
    # Migration 0002 creates Globals(pk=1) with the fail-closed default
    # (enforce_2fa=True): LoginView then answers every non-superuser login with
    # the 2FA handoff - HTTP 200 but no session cookies - and every plain-user
    # API call 401s (first live run, suite privileges). Update in place: the row
    # always exists after migrate.
    Globals.objects.filter(pk=1).update(enforce_2fa=False)
    print("[seed] Globals(enforce_2fa=False) - plain login receives a session")

    # --- assert the seed ------------------------------------------------------------
    failures = []
    print("[seed] row counts:")
    for label, (model, expected) in EXPECTED_COUNTS.items():
        actual = model.objects.count()
        mark = "ok " if actual == expected else "BAD"
        print(f"[seed]   {mark} {label}: {actual} (expected {expected})")
        if actual != expected:
            failures.append(f"{label}: {actual} != {expected}")

    if failures:
        sys.exit("[seed] seed assertion failures:\n  " + "\n  ".join(failures))
    print("[seed] seed complete - all preconditions present")


if __name__ == "__main__":
    main()