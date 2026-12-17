"""Job-lifecycle regression net for `scheduling` (prompts/17-sub-scheduling-jobs.md §8).

Where `tests/test_scheduling_contract.py` pins the HTTP surface and
`tests/test_scheduling_worker.py` pins the algorithm's output, this file pins the
*jobs*: the scheduler lock's refusal and release semantics, the atomicity of the
write-back and of every multi-write view path, the priority list's uniqueness and
prefix restriction, the settings validation bounds, and the recurring-update
trigger (including the `include_ongoing` guard and the mule's `week_days` gates)
and, in §6's last two groups, the mule's missed-update catch-up: which day may
be caught up at all, and when the planned moment counts as missed.

Every test that runs a worker or an update carries
`@pytest.mark.django_db(transaction=True)`: `_run_scheduling`/`run_update` call
`django.db.connections.close_all()`, and only committed rows survive that on the
scheduler's fresh connections. The advisory lock of `scheduling/locks.py` is taken
on a dedicated psycopg connection outside Django's lifecycle, so it works under
both marks; tests that only need the probe use the plain mark.

The names referenced from `docs/schedule-jobs.md` must keep existing:
`test_lock_releases_when_holder_dies`,
`test_failed_write_back_keeps_previous_schedule`,
`test_user_booking_survives_reschedule`,
`test_schedule_start_writable_on_create`,
`test_recurring_update_fires_and_changes_schedule`,
`test_recurring_update_respects_include_ongoing`.
"""

import json
from datetime import datetime, timedelta, UTC
from types import SimpleNamespace

import pytest
from django.test import Client

API = "/api/"

UTC = UTC

# The frozen start of `scheduling_fixture`: Thursday 2026-01-15 08:00 UTC.
FROZEN_START_UTC = datetime(2026, 1, 15, 8, 0, tzinfo=UTC)


# --------------------------------------------------------------------------------------
# helpers - the same shapes `tests/test_scheduling_worker.py` uses.
# --------------------------------------------------------------------------------------


def run_worker(selected_ids):
    from scheduling.utils import WorkerProcess

    worker = WorkerProcess({"selected_ids": list(selected_ids)})
    worker.run_scheduling()
    return worker


def item_rows():
    """Every stored schedule item as a comparable tuple, in sheet/step order."""
    from scheduling.models import ToolItem, WaitItem

    rows = []
    for item in ToolItem.objects.order_by("step_id__header_id__code", "step_id__previous_id"):
        rows.append(
            (
                "ToolItem",
                item.step_id.header_id.code,
                item.step_id.previous_id,
                item.object_id.name,
                item.start.isoformat(),
                item.stop.isoformat(),
                item.user_booking,
                item.user_id,
            )
        )
    for item in WaitItem.objects.order_by("step_id__header_id__code", "step_id__previous_id"):
        rows.append(
            (
                "WaitItem",
                item.step_id.header_id.code,
                item.step_id.previous_id,
                "-",
                item.start.isoformat(),
                item.stop.isoformat(),
                item.user_booking,
                item.user_id,
            )
        )
    return rows


def sheet_rows(header):
    """One sheet's scheduled items as comparable (previous_id, start, stop) tuples."""
    from scheduling.models import ToolItem, WaitItem

    rows = []
    for item in ToolItem.objects.filter(step_id__header_id=header, user_booking=False).order_by("step_id__previous_id"):
        rows.append((item.step_id.previous_id, item.start, item.stop))
    for item in WaitItem.objects.filter(step_id__header_id=header, user_booking=False).order_by("step_id__previous_id"):
        rows.append((item.step_id.previous_id, item.start, item.stop))
    return rows


# --------------------------------------------------------------------------------------
# §3 - mutual exclusion: the lock refuses a second run and releases itself on a crash.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_create_schedule_refused_while_lock_held(resource_users, session_headers):
    """A run in progress anywhere in the deployment refuses `create-schedule`
    with the pinned APIException shape - the probe sees what `is_alive()` cannot."""
    from scheduling.locks import release_scheduler_lock, try_acquire_scheduler_lock

    connection = try_acquire_scheduler_lock()
    assert connection is not None, "the scheduler lock should be free for this test"
    try:
        client = Client(headers=session_headers(resource_users["controller"]), raise_request_exception=False)
        response = client.put(API + "create-schedule", data=json.dumps({}), content_type="application/json")
        assert response.status_code == 500
        assert response.content.decode() == '{"detail":"Work on schedule is already ongoing!"}'
    finally:
        release_scheduler_lock(connection)


@pytest.mark.django_db
def test_clear_schedule_refused_while_lock_held(resource_users, session_headers):
    """`clear-schedule` mid-run could delete rows the run is about to write -
    the lock probe refuses it instead (prompt 17 §3)."""
    from scheduling.locks import release_scheduler_lock, try_acquire_scheduler_lock
    from scheduling.models import ToolItem, WaitItem

    connection = try_acquire_scheduler_lock()
    assert connection is not None
    try:
        client = Client(headers=session_headers(resource_users["controller"]), raise_request_exception=False)
        response = client.put(
            API + "clear-schedule", data=json.dumps({"clear_switch": 0}), content_type="application/json"
        )
        assert response.status_code == 500
        assert response.content.decode() == '{"detail":"Work on schedule is ongoing!"}'
        assert ToolItem.objects.count() == 0 and WaitItem.objects.count() == 0
    finally:
        release_scheduler_lock(connection)


@pytest.mark.django_db
def test_update_process_skips_when_lock_held(scheduling_fixture):
    """`UpdateProcess.run()` holds the lock for the whole update; a second run
    anywhere fails fast, logs `SKIPPED_RUN_MESSAGE`, and does no work."""
    from scheduling.locks import SKIPPED_RUN_MESSAGE, release_scheduler_lock, try_acquire_scheduler_lock
    from scheduling.models import SchedulingEventLog, ToolItem, WaitItem
    from scheduling.services import UpdateProcess

    connection = try_acquire_scheduler_lock()
    assert connection is not None
    try:
        updater = UpdateProcess()
        updater.__init__({"update_now": True, "include_ongoing": False, "clear_all": False, "clear_old": 0})
        updater.run()  # in-process; the lock is held by this test

        assert SchedulingEventLog.objects.filter(message=SKIPPED_RUN_MESSAGE).exists()
        assert ToolItem.objects.count() == 0 and WaitItem.objects.count() == 0
    finally:
        release_scheduler_lock(connection)


@pytest.mark.django_db
def test_lock_releases_when_holder_dies():
    """A scheduler process that dies (OOM, `--harakiri`, segfault) cannot block
    future runs: the session-level advisory lock releases with its connection -
    no TTL, no heartbeat, no stale lock row to clear."""
    from scheduling.locks import release_scheduler_lock, scheduler_run_in_progress, try_acquire_scheduler_lock

    connection = try_acquire_scheduler_lock()
    assert connection is not None
    assert scheduler_run_in_progress() is True

    connection.close()  # the crash: the backend drops the session lock

    assert scheduler_run_in_progress() is False
    second = try_acquire_scheduler_lock()
    assert second is not None, "the lock must be acquirable after a crash"
    release_scheduler_lock(second)


# --------------------------------------------------------------------------------------
# §3 - the stop signal: nothing-running preserved; mid-run terminates consistently.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_stop_signal_with_nothing_running(resource_users, session_headers):
    """Today's behaviour is preserved: no children alive -> plain 200, and no
    event-log row (shutdown is never called)."""
    from scheduling.models import SchedulingEventLog

    client = Client(headers=session_headers(resource_users["controller"]), raise_request_exception=False)
    response = client.get(API + "stop-signal-scheduling")

    assert response.status_code == 200
    assert not SchedulingEventLog.objects.filter(message="Scheduler stop signal received").exists()


@pytest.mark.django_db(transaction=True)
def test_stop_signal_mid_run_leaves_consistent_schedule_and_logs(scheduling_fixture):
    """The stop signal sets the exit event; a run that cannot produce intervals
    terminates by *not writing* - the previous schedule stays byte-intact (the
    write-back never happens), and both the stop signal and the failure are in
    the event log. Consistency story: all-or-nothing per run, never partial rows
    (docs/schedule-jobs.md §3)."""
    from scheduling.models import SchedulingEventLog
    from scheduling.utils import WorkerProcess

    fx = scheduling_fixture
    run_worker(fx["selected_ids"])
    before = item_rows()
    assert before, "the first run must have written the pinned schedule"

    worker = WorkerProcess({"selected_ids": list(fx["selected_ids"])})
    worker.shutdown()  # logs 'Scheduler stop signal received' and sets the exit event
    worker.run()  # exit already set: create_intervals raises NoTimeIntervalsError

    messages = list(SchedulingEventLog.objects.order_by("id").values_list("message", flat=True))
    assert "Scheduler stop signal received" in messages
    assert any(message.startswith("Error:") for message in messages)
    assert item_rows() == before, "a stopped run must not touch the existing schedule"


# --------------------------------------------------------------------------------------
# §2 - atomicity: a failed run keeps the previous schedule; user bookings survive.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_failed_write_back_keeps_previous_schedule(scheduling_fixture, monkeypatch):
    """The write-back deletes the replaced set and inserts the new set in one
    transaction: a failure between the two rolls the deletes back, so a failed
    run cannot destroy the previous schedule (prompt 17 §2.1)."""
    from scheduling.models import ToolItem
    from scheduling.utils import WorkerProcess

    fx = scheduling_fixture
    run_worker(fx["selected_ids"])
    before = item_rows()

    def explode(objs, **kwargs):
        raise RuntimeError("boom during write-back")

    monkeypatch.setattr(ToolItem.objects, "bulk_create", explode)

    worker = WorkerProcess({"selected_ids": list(fx["selected_ids"])})
    with pytest.raises(RuntimeError, match="boom during write-back"):
        worker.run_scheduling()

    assert item_rows() == before, "the atomic write-back must roll the deletes back"


@pytest.mark.django_db(transaction=True)
def test_user_booking_survives_reschedule(scheduling_fixture):
    """A `user_booking=True` item inside a re-scheduled sheet survives the run
    untouched: every delete in the write-back filters `user_booking=False`
    (prompt 17 §2.2 - the `exclude(A, B)` defect was fixed in prompt 16)."""
    from scheduling.models import ToolItem

    fx = scheduling_fixture
    run_worker(fx["selected_ids"])

    booking = ToolItem.objects.create(
        step_id=fx["steps"]["s1_0"],
        object_id=fx["tools"]["beta"],
        user_booking=True,
        start=FROZEN_START_UTC + timedelta(hours=5),
        stop=FROZEN_START_UTC + timedelta(hours=6),
    )

    run_worker(fx["selected_ids"])  # reschedule the same sheets

    booking.refresh_from_db()  # still there, byte-identical
    assert booking.user_booking is True
    assert booking.start == FROZEN_START_UTC + timedelta(hours=5)
    # and the scheduled items were regenerated around it
    assert ToolItem.objects.filter(user_booking=False).count() == 3
    assert (
        item_rows().count(
            (
                "ToolItem",
                101,
                0,
                "sched-tool-beta",
                "2026-01-15T08:00:00+00:00",
                "2026-01-15T08:30:00+00:00",
                False,
                None,
            )
        )
        == 1
    )


# --------------------------------------------------------------------------------------
# §4 - priority list: uniqueness constraints and the prefix disclosure fix.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_priority_list_unique_constraints(scheduling_fixture):
    """One row per sheet, one row per order: migration 0002 added both
    UniqueConstraints after deduplicating (prompt 17 §4.1)."""
    from django.db import IntegrityError, transaction

    from scheduling.models import SchedulingPriorityItem

    fx = scheduling_fixture
    header_one, header_two = fx["headers"]["one"], fx["headers"]["two"]

    SchedulingPriorityItem.objects.create(header_id=header_one, order=0)

    with pytest.raises(IntegrityError), transaction.atomic():
        SchedulingPriorityItem.objects.create(header_id=header_one, order=1)  # dup header

    SchedulingPriorityItem.objects.create(header_id=header_two, order=1)

    with pytest.raises(IntegrityError), transaction.atomic():
        SchedulingPriorityItem.objects.create(header_id=header_two, order=1)  # dup order


@pytest.mark.django_db
def test_restricted_user_cannot_read_or_prioritise_hidden_runsheet(resource_users, session_headers, scheduling_fixture):
    """The prompt 17 §4.3 disclosure, pinned fixed: a restricted session
    (`res=True, acc=0b001` -> prefix 'A') sees only its prefix in
    `get-schedule-creation-settings`, and `edit-priority-list` refuses an id
    outside it with prompt 12's refusal vocabulary."""
    from scheduling.models import SchedulingPriorityItem

    fx = scheduling_fixture
    header_one, header_two = fx["headers"]["one"], fx["headers"]["two"]
    SchedulingPriorityItem.objects.create(header_id=header_one, order=0)
    SchedulingPriorityItem.objects.create(header_id=header_two, order=1)

    client = Client(headers=session_headers(resource_users["user_a"], stf=True), raise_request_exception=False)

    response = client.get(API + "get-schedule-creation-settings")
    assert response.status_code == 200
    body = response.json()
    codes = [header["code"] for header in body["headers"]]
    assert 101 in codes and 102 not in codes
    assert str(header_one.id) in body["priority_list"]
    assert str(header_two.id) not in body["priority_list"]

    refused = client.put(
        API + "edit-priority-list",
        data=json.dumps({"selected_ids": [str(header_two.id)]}),
        content_type="application/json",
    )
    # prompt 12's refusal vocabulary: the prefix guard raises
    # `AuthenticationFailed`, which DRF answers with 403 - the shape the
    # runsheets contract suite pins for the identical message
    # (tests/test_runsheets_contract.py PREFIX_BODY).
    assert refused.status_code == 403
    assert refused.json()["detail"] == "Access denied because of experiment sheet prefix!"

    allowed = client.put(
        API + "edit-priority-list",
        data=json.dumps({"selected_ids": [str(header_one.id)]}),
        content_type="application/json",
    )
    assert allowed.status_code == 200


# --------------------------------------------------------------------------------------
# §5 - settings validation: the serializer bounds, the endpoint refusal, and the
# `schedule_start` feature that `auto_now_add` broke.
# --------------------------------------------------------------------------------------


def test_settings_serializer_bounds():
    """`week_days` 1..127 and `schedule_duration` 1..366 accepted; 0 and the
    values above the ceiling refused with the serializer's own errors (prompt 17
    §5). The 366 ceiling is one day above the measured blow-up point: 365 days =
    35 040 intervals = ~185 MB RSS per run."""
    from scheduling.serializers import ScheduleCreationSerializer

    base = {"start_time": "09:00", "end_time": "17:00"}

    def valid(data):
        return ScheduleCreationSerializer(data=data, partial=True).is_valid()

    assert valid({**base, "week_days": 1})
    assert valid({**base, "week_days": 31})
    assert valid({**base, "week_days": 127})
    assert not valid({**base, "week_days": 0})
    assert not valid({**base, "week_days": 128})

    assert valid({**base, "schedule_duration": 1})
    assert valid({**base, "schedule_duration": 366})
    assert not valid({**base, "schedule_duration": 0})
    assert not valid({**base, "schedule_duration": 367})


@pytest.mark.django_db
def test_create_schedule_endpoint_rejects_week_days_zero(resource_users, session_headers, scheduling_fixture):
    """The endpoint answers the pinned `APIException(str(serializer.errors))`
    shape - 500 with the field name in the body - and starts no worker."""
    client = Client(headers=session_headers(resource_users["controller"]), raise_request_exception=False)
    response = client.put(
        API + "create-schedule",
        data=json.dumps({"start_time": "09:00", "end_time": "17:00", "week_days": 0}),
        content_type="application/json",
    )

    assert response.status_code == 500
    assert "week_days" in response.content.decode()


@pytest.mark.django_db
def test_schedule_start_writable_on_create(scheduling_fixture):
    """`schedule_start` was `auto_now_add`, so the create path overwrote any
    supplied value and "start now = unchecked" never worked (prompt 17 §5).
    With `default=timezone.now` the supplied value survives the create."""
    from scheduling.models import ScheduleCreationSettings
    from scheduling.serializers import ScheduleCreationSerializer

    ScheduleCreationSettings.objects.filter(pk=1).delete()
    chosen = datetime(2026, 3, 1, 6, 30, tzinfo=UTC)

    serializer = ScheduleCreationSerializer(
        data={
            "start_time": "09:00",
            "end_time": "17:00",
            "week_days": 31,
            "schedule_duration": 1,
            "schedule_start_now": False,
            "schedule_start": "2026-03-01T06:30",
            # the serializer declares `last_update` as a required writable field
            # (the model's `auto_now` overwrites it on save); the create form
            # sends it, so the direct-serializer test must too
            "last_update": "2026-03-01T06:30",
            "strict_prioritization": False,
            "business_block": True,
            "replace_existing": True,
        }
    )
    assert serializer.is_valid(), serializer.errors
    saved = serializer.save()
    saved.refresh_from_db()
    assert saved.schedule_start == chosen


# --------------------------------------------------------------------------------------
# §6 - the recurring update: the trigger and the `include_ongoing` guard.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_recurring_update_fires_and_changes_schedule(scheduling_fixture):
    """The trigger proof (prompt 17 §6): build the exact form the mule's
    `perform_delayed_update()` builds from the `RecurringAutomaticUpdate` row
    and run `UpdateProcess.run()` in-process. The expired fixture schedule is
    replaced with a fresh one anchored at the update date, not at the frozen
    start.

    The anchor is pinned - and chosen *after* every frozen item has stopped -
    for two reasons:

    * wall-clock independence. The cron path (`perform_update`,
      `update_now=True`) anchors at `datetime.now()`; run in the evening, the
      late anchor cannot fit every step into the interval grid and
      unscheduled steps are filtered away at itemization (utils.py "filter
      away unscheduled and executed steps"), so a now-anchored test would
      pass in the morning and fail in the evening. The `update_now=True`
      path is still covered - robustly - by the `include_ongoing` test below.
    * determinism of the delete branch. `run_update` reschedules a sheet
      whose items "should have finished" (everything stops before the update
      date) or that has an ongoing step; an anchor after the last frozen stop
      makes the whole fixture schedule eligible, both sheets rescheduled.
    """
    from scheduling.models import RecurringAutomaticUpdate, SchedulingEventLog, ToolItem, WaitItem
    from scheduling.services import UpdateProcess

    fx = scheduling_fixture
    run_worker(fx["selected_ids"])
    assert ToolItem.objects.count() == 3 and WaitItem.objects.count() == 2

    recur = RecurringAutomaticUpdate.objects.create(
        pk=1, enable=True, week_days=31, include_ongoing=False, clear_all=False, clear_old=1
    )

    update_anchor = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
    form = {
        "update_now": False,
        "update_date": update_anchor,
        "include_ongoing": recur.include_ongoing,
        "clear_all": recur.clear_all,
        "clear_old": recur.clear_old,
    }
    updater = UpdateProcess()
    updater.__init__(form)
    updater.run()

    items = list(ToolItem.objects.filter(user_booking=False)) + list(WaitItem.objects.filter(user_booking=False))
    assert len(items) == 5, "the same five steps are rescheduled"
    # the fresh schedule is anchored at the update date, not the frozen start
    assert all(item.start >= update_anchor for item in items)
    assert min(item.start for item in items) == update_anchor
    # the trigger actually ran: the worker logged its own 'Started' row
    assert SchedulingEventLog.objects.filter(message="Started").count() == 2


@pytest.mark.django_db(transaction=True)
def test_recurring_update_respects_include_ongoing(scheduling_fixture):
    """The most damaging failure mode of the update path (prompt 17 §6): a step
    a technician has started (`operator_start` set, `operator_stop` empty) is
    *ongoing*. With `include_ongoing=False` (the model default) the sheet that
    holds it keeps out of `to_be_deleted` entirely - sheet-level on purpose,
    because dropping only the ongoing step's row would still reschedule the
    sheet. With `True` the old behaviour stands, by explicit admin choice."""
    from scheduling.models import RecurringAutomaticUpdate
    from scheduling.services import UpdateProcess

    fx = scheduling_fixture
    header_one, header_two = fx["headers"]["one"], fx["headers"]["two"]
    run_worker(fx["selected_ids"])
    sheet_one_before = sheet_rows(header_one)
    assert len(sheet_one_before) == 3

    # the technician started step s1_0 and has not stopped it
    fx["steps"]["s1_0"].operator_start = "0800"
    fx["steps"]["s1_0"].save()

    recur = RecurringAutomaticUpdate.objects.create(
        pk=1, enable=True, week_days=31, include_ongoing=False, clear_all=False, clear_old=0
    )
    form = {
        "update_now": True,
        "include_ongoing": recur.include_ongoing,
        "clear_all": recur.clear_all,
        "clear_old": recur.clear_old,
    }

    updater = UpdateProcess()
    updater.__init__(form)
    updater.run()

    # include_ongoing=False: sheet one is untouched, sheet two was rescheduled
    assert sheet_rows(header_one) == sheet_one_before
    assert all(start > FROZEN_START_UTC for _, start, _ in sheet_rows(header_two))

    # include_ongoing=True: the ongoing sheet is cancelled too - explicit choice
    recur.include_ongoing = True
    recur.save()
    form["include_ongoing"] = True
    updater_two = UpdateProcess()
    updater_two.__init__(form)
    updater_two.run()

    assert all(start > FROZEN_START_UTC for _, start, _ in sheet_rows(header_one))


@pytest.mark.django_db(transaction=True)
def test_mule_week_days_guards_and_weekend_padding(scheduling_fixture, monkeypatch):
    """The mule's gates (prompt 17 §6): `week_days=0` and `>127` schedule
    nothing (the old code died with a CronTrigger ValueError / an IndexError out
    of `run()`'s only loop - an unbounded uwsgi restart loop); a valid mask
    builds the mon-fri cron job; and the missed-update check no longer indexes
    a five-char mask on a Saturday (the padding fix, `mule.py:138`)."""
    from datetime import time as dtime

    import scheduling.mule as mule
    from scheduling.models import RecurringAutomaticUpdate

    RecurringAutomaticUpdate.objects.create(
        pk=1, enable=True, week_days=0, include_ongoing=False, clear_all=False, clear_old=1, update_time=dtime(4, 0)
    )

    # the startup catch-up would fork a real child on an unlucky wall-clock;
    # these three cases are about the gates, so it stays off...
    monkeypatch.setattr(mule, "check_missed_update", False)

    # week_days=0: logged no-op, no job
    mule.check_updates()
    assert mule.background_scheduler.get_jobs() == []

    # week_days=128: bits past Sunday - refused before any trigger is built
    RecurringAutomaticUpdate.objects.filter(pk=1).update(week_days=128)
    mule.check_updates()
    assert mule.background_scheduler.get_jobs() == []

    # week_days=31: one cron job, mon-fri at the configured hour
    RecurringAutomaticUpdate.objects.filter(pk=1).update(week_days=31)
    mule.check_updates()
    jobs = mule.background_scheduler.get_jobs()
    assert len(jobs) == 1
    assert "mon,tue,wed,thu,fri" in str(jobs[0].trigger)

    # Saturday missed-update check: pre-fix this raised IndexError on the
    # five-character mask ('11111'[5]); padded, Saturday is simply not planned.
    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 19, 12, 0, tzinfo=UTC)  # a Saturday

    monkeypatch.setattr(mule, "datetime", FakeDatetime)
    monkeypatch.setattr(mule, "check_missed_update", True)
    # stamp last_run after the fake update_today so the catch-up cannot fire a
    # delayed update (which would sleep and fork) regardless of wall-clock
    RecurringAutomaticUpdate.objects.filter(pk=1).update(last_run=datetime(2026, 12, 19, 5, 0, tzinfo=UTC))

    mule.check_updates()
    assert len(mule.background_scheduler.get_jobs()) == 1


# --------------------------------------------------------------------------------------
# §6 - the mule's missed-update catch-up: who may be woken, and when.
# --------------------------------------------------------------------------------------


def mule_catch_up_calls(monkeypatch, now_utc, *, week_days=31, update_hour=3, last_run):
    """Run `mule.check_updates()` at a fixed wall clock and return the list of
    `update_date` values it asked `perform_delayed_update` to run with.

    The fork is replaced by a recorder (so no child process is started and no
    real update runs), as is `time.sleep`. `check_missed_update` is the mule's
    one-shot latch - the catch-up path runs only on the first cycle after start,
    which is exactly the boot/deploy situation these tests are about.
    """
    from datetime import time as dtime

    import scheduling.mule as mule
    from scheduling.models import RecurringAutomaticUpdate

    RecurringAutomaticUpdate.objects.filter(pk=1).delete()
    RecurringAutomaticUpdate.objects.create(
        pk=1,
        enable=True,
        week_days=week_days,
        include_ongoing=False,
        clear_all=False,
        clear_old=0,
        update_time=dtime(update_hour, 0),
        last_run=last_run,
    )

    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now_utc

    fired = []
    monkeypatch.setattr(mule, "datetime", FakeDatetime)
    monkeypatch.setattr(mule, "time", SimpleNamespace(sleep=lambda seconds: None))
    monkeypatch.setattr(mule, "perform_delayed_update", fired.append)
    monkeypatch.setattr(mule, "check_missed_update", True)

    mule.check_updates()
    return fired


@pytest.mark.django_db(transaction=True)  # check_updates() calls close_all()
def test_mule_catch_up_skips_a_day_the_week_day_mask_excludes(monkeypatch):
    """The dead-code guard, fixed: `reverse_list` holds one *character* per day,
    so `if not reverse_list[day]` was never true ('0' is a non-empty string) and
    the catch-up ran on days the mask excludes. Saturday 2026-12-19, an update
    enabled for Mon-Fri (`week_days=31` -> '1111100'), last run Friday: nothing
    was planned today, so nothing may be caught up. Pre-fix this fired a full
    reschedule on a day the admin never selected."""
    fired = mule_catch_up_calls(
        monkeypatch,
        now_utc=datetime(2026, 12, 19, 12, 0, tzinfo=UTC),  # a Saturday
        week_days=31,
        update_hour=3,
        last_run=datetime(2026, 12, 18, 3, 0, tzinfo=UTC),
    )  # Friday's run

    assert fired == []


@pytest.mark.django_db(transaction=True)  # check_updates() calls close_all()
def test_mule_catch_up_skips_until_the_planned_moment_has_passed(monkeypatch):
    """A moment that has not arrived cannot have been missed. `check_updates()`
    runs at mule start and then every three hours, so a deploy at 01:00 with the
    update planned for 03:00 used to compare Friday's `last_run` against today's
    03:00 and conclude the update was 26 hours late: it fired immediately, hours
    early, with an `update_date` in the future - which makes `run_update` treat
    items that have not finished yet as finished and reschedule their sheets."""
    fired = mule_catch_up_calls(
        monkeypatch,
        now_utc=datetime(2026, 12, 21, 1, 0, tzinfo=UTC),  # Monday 01:00
        week_days=31,
        update_hour=3,
        last_run=datetime(2026, 12, 18, 3, 0, tzinfo=UTC),
    )  # Friday's run

    assert fired == []


@pytest.mark.django_db(transaction=True)  # check_updates() calls close_all()
def test_mule_catch_up_fires_on_a_planned_day_after_the_planned_time(monkeypatch):
    """The trigger still works, which is what the two refusals above must not
    cost: Monday 05:00, planned 03:00, last run Friday -> the weekend and two
    hours of Monday are covered by one run anchored at today's planned time."""
    fired = mule_catch_up_calls(
        monkeypatch,
        now_utc=datetime(2026, 12, 21, 5, 0, tzinfo=UTC),  # Monday 05:00
        week_days=31,
        update_hour=3,
        last_run=datetime(2026, 12, 18, 3, 0, tzinfo=UTC),
    )  # Friday's run

    assert len(fired) == 1, "the missed update must still be caught up"
    update_date = fired[0]
    assert update_date.tzinfo is UTC
    # "pretend the update time was as it was supposed to be" (mule.py): today's
    # planned hour, not the wall clock - the seconds carry the per-node delay.
    assert (update_date.year, update_date.month, update_date.day) == (2026, 12, 21)
    assert (update_date.hour, update_date.minute) == (3, 0)


@pytest.mark.django_db(transaction=True)  # check_updates() calls close_all()
def test_mule_catch_up_leaves_a_day_already_covered_alone(monkeypatch):
    """The ten-minute grace, unchanged: today's planned moment has passed and
    `last_run` already covers it, so a mule restart minutes after the run must
    not run the update twice."""
    fired = mule_catch_up_calls(
        monkeypatch,
        now_utc=datetime(2026, 12, 21, 3, 5, tzinfo=UTC),  # Monday 03:05
        week_days=31,
        update_hour=3,
        last_run=datetime(2026, 12, 21, 3, 0, tzinfo=UTC),
    )  # today's run

    assert fired == []
