"""Worker-behaviour regression net for `scheduling` (prompts/16-sub-scheduling-worker.md).

Where `tests/test_scheduling_contract.py` pins the HTTP surface, this file pins what the
worker itself produces. Every expected schedule below was **measured against today's
code** (throwaway probe, then re-pinned here) - nothing is an aspiration.

Every test that runs a worker carries `@pytest.mark.django_db(transaction=True)`:
`_run_scheduling` calls `django.db.connections.close_all()`, and only committed rows
survive that on the scheduler's fresh connection (the fixture docstring says the same).
`run_scheduling` takes the cross-process advisory lock from `scheduling/locks.py` on a
dedicated connection; two runs in one test are fine - the second takes the lock after
the first released it.

The four test names below are referenced from code comments in `scheduling/` and must
keep existing under those names:

* `test_block_unblock_off_by_one`        - mixin C13 (inclusive block/unblock slice);
* `test_resource_selection_gate`         - mixin C23 (`SCHEDULER_RESOURCE_ORDER`, both orders);
* `test_completion_uses_le_zero`         - mixin C14 (completion clamp);
* `test_weekday_bit_order_matches_convert_weekdays` - utils §7.5 (bit 0 = Monday).

Plus the group-selection parity test `scheduling/utils.py:38` and
`runsheets/group_selection.py:165` point at: the vectorised `select_group_flags_batch`
must agree with the scalar `select_group_flags` over every method x mask pattern.

Measured schedule of `scheduling_fixture` (frontend Europe/Amsterdam, UTC+1 in Jan;
intervals run 09:00-23:45 local, `week_days=31` = Mon-Fri, business block off):

    ToolItem 101/0  sched-tool-beta   08:00 -> 08:30   (Beta tool step)
    ToolItem 101/1  sched-oper-gamma  08:30 -> 09:00   (Gamma operator step, gated by 101/0)
    ToolItem 102/0  sched-tool-beta   08:30 -> 09:00   (waits for the tool, not the sheet)
    WaitItem 101/2  -                 09:00 -> 09:30
    WaitItem 102/1  -                 09:00 -> 09:30

All times UTC. Two consecutive runs are byte-identical (`replace_existing` deletes the
previous non-booking rows of the selected headers before writing).
"""

import json
import uuid
from datetime import datetime, timedelta, UTC

import pytest

UTC = UTC

# The frozen start of `scheduling_fixture`: Thursday 2026-01-15 08:00 UTC = 09:00 local.
FROZEN_START_UTC = datetime(2026, 1, 15, 8, 0, tzinfo=UTC)
SENTINEL = datetime(1990, 1, 1, tzinfo=UTC)  # the "not started" marker the fixture uses
HALF_HOUR = timedelta(minutes=30)


# --------------------------------------------------------------------------------------
# helpers - the fixture's `make_header`/`make_step` pattern, local because the fixture
# does not expose them. Custom scenarios build their own sheets on top of the fixture's
# categories/tools/settings so every run shares one deterministic world.
# --------------------------------------------------------------------------------------


def make_header(code, prefix, frozen_start=FROZEN_START_UTC):
    from runsheets.enums import HeaderState
    from runsheets.models import Header, Group

    header = Header.objects.create(
        code=code,
        prefix=prefix,
        name="opn",
        title=f"title-{code}",
        created=frozen_start,
        last_update=frozen_start,
        earliest_date=frozen_start,
        completion_date=frozen_start,
        activation_date=frozen_start,
        state=HeaderState.ACTIVE,  # the scheduler refuses anything else
    )
    # two inert groups per sheet, exactly like the fixture: `process_runsheets` reads
    # `groups_query['header_id']` before its "allow groups.empty" guard.
    Group.objects.create(header_id=header, label="G1", size=1, prefix=prefix)
    Group.objects.create(header_id=header, label="G2", size=1, prefix=prefix)
    return header


def make_step(
    header,
    previous_id,
    category,
    tool=False,
    tool_needed=False,
    operator=False,
    operator_needed=False,
    time_fixed=HALF_HOUR,
    same_day_needed=False,
    dependency=False,
    dependency_needed=False,
    chain=False,
    chain_needed=False,
):
    from runsheets.models import Step

    return Step.objects.create(
        header_id=header,
        previous_id=previous_id,
        process_category=category,
        prefix=header.prefix,
        tool=tool,
        tool_needed=tool_needed,
        operator=operator,
        operator_needed=operator_needed,
        time_fixed=time_fixed,
        start=SENTINEL,
        stop=SENTINEL,
        same_day_needed=same_day_needed,
        dependency=dependency,
        dependency_needed=dependency_needed,
        chain=chain,
        chain_needed=chain_needed,
    )


def make_booking(tool, step, start_utc, stop_utc):
    """A `user_booking` ToolItem: loaded as resource load, never deleted by a run."""
    from scheduling.models import ToolItem

    return ToolItem.objects.create(
        step_id=step,
        object_id=tool,
        user_booking=True,
        start=start_utc,
        stop=stop_utc,
    )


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


def run_worker(selected_ids):
    from scheduling.utils import WorkerProcess

    worker = WorkerProcess({"selected_ids": list(selected_ids)})
    worker.run_scheduling()
    return worker


# --------------------------------------------------------------------------------------
# the DoD: the deterministic fixture's schedule, asserted step by step, and two
# consecutive runs that are identical.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_fixture_schedule_is_pinned_step_by_step(scheduling_fixture):
    """The fixture produces exactly the five measured items, with the measured times."""
    fx = scheduling_fixture
    run_worker(fx["selected_ids"])

    assert item_rows() == [
        ("ToolItem", 101, 0, "sched-tool-beta", "2026-01-15T08:00:00+00:00", "2026-01-15T08:30:00+00:00", False, None),
        ("ToolItem", 101, 1, "sched-oper-gamma", "2026-01-15T08:30:00+00:00", "2026-01-15T09:00:00+00:00", False, None),
        ("ToolItem", 102, 0, "sched-tool-beta", "2026-01-15T08:30:00+00:00", "2026-01-15T09:00:00+00:00", False, None),
        ("WaitItem", 101, 2, "-", "2026-01-15T09:00:00+00:00", "2026-01-15T09:30:00+00:00", False, None),
        ("WaitItem", 102, 1, "-", "2026-01-15T09:00:00+00:00", "2026-01-15T09:30:00+00:00", False, None),
    ]

    # the event log: a 'Started' row per run and one completion row carrying the
    # settings snapshot and the scheduled sheet codes.
    from scheduling.models import SchedulingEventLog

    events = list(SchedulingEventLog.objects.order_by("id"))
    assert [event.message for event in events] == ["Started", ""]
    completion = events[1]
    # `runsheets` is persisted as the JSON *string* of the unique codes (json.dumps).
    assert json.loads(completion.runsheets) == [101, 102]
    assert completion.week_days == 31
    assert completion.schedule_duration == 1
    assert completion.business_block is True
    assert completion.strict_prioritization is False
    assert completion.schedule_start_now is False


@pytest.mark.django_db(transaction=True)
def test_two_consecutive_runs_are_identical(scheduling_fixture):
    """`replace_existing` rewrites the selection: run 2 == run 1, no duplicated rows."""
    fx = scheduling_fixture
    run_worker(fx["selected_ids"])
    first = item_rows()
    assert len(first) == 5

    run_worker(fx["selected_ids"])
    second = item_rows()

    assert second == first
    assert len(second) == 5  # delete-before-write, not append


# --------------------------------------------------------------------------------------
# dependency / chain / same-day constraints. Each scenario uses one custom ACTIVE sheet
# on top of the fixture's tools/categories and pins one piece of the interval loop.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_same_tool_steps_serialise_in_sheet_order(scheduling_fixture):
    """Three 30-min Beta-tool steps sharing one tool cannot overlap: 08:00, 08:30, 09:00."""
    fx = scheduling_fixture
    header = make_header(103, "C")
    for previous_id in (0, 1, 2):
        make_step(header, previous_id, fx["categories"]["beta"].name, tool=True, tool_needed=True)

    run_worker([header.id])

    rows = item_rows()
    assert len(rows) == 3
    assert all(row[0] == "ToolItem" and row[3] == "sched-tool-beta" for row in rows)
    starts = [row[4] for row in rows]
    stops = [row[5] for row in rows]
    assert starts == ["2026-01-15T08:00:00+00:00", "2026-01-15T08:30:00+00:00", "2026-01-15T09:00:00+00:00"]
    # strictly sequential: each step starts where the previous one stopped
    assert stops == [row[4] for row in rows[1:]] + ["2026-01-15T09:30:00+00:00"]


@pytest.mark.django_db(transaction=True)
def test_dependency_needed_gate_is_the_last_dependency_false_step(scheduling_fixture):
    """A `dependency_needed` step gates on the *nearest preceding dependency-false
    step*, not on its immediate predecessor - and dep-false steps block the steps
    behind them until they are scheduled."""
    fx = scheduling_fixture
    header = make_header(104, "D")
    make_step(
        header, 0, fx["categories"]["beta"].name, tool=True, tool_needed=True
    )  # the gate: dep-false, blocks behind
    make_step(
        header, 1, fx["categories"]["beta"].name, tool=True, tool_needed=True, dependency=True, dependency_needed=True
    )  # dep-true: gated by the last dep-F = A
    make_step(
        header, 2, fx["categories"]["alpha"].name, dependency=True, dependency_needed=True
    )  # wait step, dep-true: also gated by A

    run_worker([header.id])

    rows = item_rows()
    assert len(rows) == 3
    a, b, c = rows
    # A is scheduled first at the interval start...
    assert a[4] == "2026-01-15T08:00:00+00:00" and a[5] == "2026-01-15T08:30:00+00:00"
    # ...B and C both clear the gate only once A has *stopped* (08:30), and start
    # together: C's gate is A, not B, so C is not held back by B's 08:30-09:00 slot.
    assert b[4] == c[4] == "2026-01-15T08:30:00+00:00"
    assert b[5] == c[5] == "2026-01-15T09:00:00+00:00"


@pytest.mark.django_db(transaction=True)
def test_dependency_needed_without_the_dependency_flag_is_normalised_away(scheduling_fixture):
    """`dependency_needed` only means something when `dependency` is on: the worker
    normalises it to `dependency & dependency_needed`, so without the flag B and C
    chain strictly after A instead of gating on it - measured 2026-12-16."""
    fx = scheduling_fixture
    header = make_header(108, "H")
    make_step(header, 0, fx["categories"]["beta"].name, tool=True, tool_needed=True)  # the gate: dep-false
    make_step(
        header, 1, fx["categories"]["beta"].name, tool=True, tool_needed=True, dependency=False, dependency_needed=True
    )  # normalised away
    make_step(header, 2, fx["categories"]["alpha"].name, dependency=False, dependency_needed=True)  # normalised away

    run_worker([header.id])

    rows = item_rows()
    assert len(rows) == 3
    a, b, c = rows
    assert (a[4], a[5]) == ("2026-01-15T08:00:00+00:00", "2026-01-15T08:30:00+00:00")
    # no gate: B starts where A stopped; C - gated by nothing - starts where B
    # stopped. The dep-false step still blocks the steps behind it until it is
    # scheduled, so the chain stays strictly sequential.
    assert (b[4], b[5]) == ("2026-01-15T08:30:00+00:00", "2026-01-15T09:00:00+00:00")
    assert (c[4], c[5]) == ("2026-01-15T09:00:00+00:00", "2026-01-15T09:30:00+00:00")


@pytest.mark.django_db(transaction=True)
def test_same_day_needed_defers_to_the_next_day(scheduling_fixture):
    """A `same_day_needed` step may not be split across days; when the tool is booked
    for the whole of day 1 it starts at the first interval of day 2."""
    from scheduling.models import ScheduleCreationSettings

    fx = scheduling_fixture
    ScheduleCreationSettings.objects.filter(pk=1).update(schedule_duration=2)

    header = make_header(105, "E")
    step = make_step(header, 0, fx["categories"]["beta"].name, tool=True, tool_needed=True, same_day_needed=True)

    # book the tool for the entire local day 1 (09:00 local -> 00:00 local next day),
    # i.e. 08:00 UTC 15 Jan -> 23:00 UTC 15 Jan.
    make_booking(
        fx["tools"]["beta"], step, datetime(2026, 1, 15, 8, 0, tzinfo=UTC), datetime(2026, 1, 15, 23, 0, tzinfo=UTC)
    )

    run_worker([header.id])

    rows = item_rows()
    # the booking row survives the run (`replace_existing` deletes only the
    # non-booking rows), so the scheduled chain is filtered out of it
    booking = [row for row in rows if row[6]]
    assert len(booking) == 1
    assert booking[0][4] == "2026-01-15T08:00:00+00:00"
    assert booking[0][5] == "2026-01-15T23:00:00+00:00"
    scheduled = [row for row in rows if not row[6]]
    assert len(scheduled) == 1
    row = scheduled[0]
    # day 2's first interval is 00:00 local = 23:00 UTC on 15 Jan
    assert row[4] == "2026-01-15T23:00:00+00:00"
    assert row[5] == "2026-01-15T23:30:00+00:00"
    assert row[3] == "sched-tool-beta"


# --------------------------------------------------------------------------------------
# the four tests whose names are pinned by code comments in `scheduling/`.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_resource_selection_gate(scheduling_fixture, settings):
    """`SCHEDULER_RESOURCE_ORDER` selects among equally-qualified active tools:
    default `uuid_sorted` (lexicographic uuid) vs `previous_id` (sheet order, name as
    tie-break). Name referenced from `scheduling/utils_mixin.py:331`."""
    from resources.models import ProcessCategory, Tool, ToolQualification
    from scheduling.exceptions import SchedulerInitializationError
    from scheduling.utils import WorkerProcess

    category = ProcessCategory.objects.create(name="gate-cat")
    ids = {
        "u_a": uuid.UUID("00000000-0000-0000-0000-00000000000a"),
        "u_b": uuid.UUID("00000000-0000-0000-0000-00000000000b"),
        "u_c": uuid.UUID("00000000-0000-0000-0000-00000000000c"),
    }
    # names chosen so the *name* tie-break inside equal previous_id is observable too:
    # within previous_id=1, "aaa" (u_a) precedes "bbb" (u_b).
    tools = {
        "u_a": Tool.objects.create(id=ids["u_a"], name="aaa", previous_id=1),
        "u_b": Tool.objects.create(id=ids["u_b"], name="bbb", previous_id=1),
        "u_c": Tool.objects.create(id=ids["u_c"], name="zzz", previous_id=0),
    }
    for tool in tools.values():
        ToolQualification.objects.create(category_id=category, object_id=tool)

    header = make_header(106, "F")
    make_step(header, 0, category.name, tool=True, tool_needed=True)

    # default order: lexicographically smallest uuid wins (u_a ...000a)
    run_worker([header.id])
    rows = item_rows()
    assert len(rows) == 1
    assert rows[0][3] == "aaa"

    # explicit `previous_id` order: lowest previous_id wins (u_c "zzz", prev 0),
    # which also proves the setting is read fresh per worker construction.
    settings.SCHEDULER_RESOURCE_ORDER = "previous_id"
    try:
        run_worker([header.id])
        rows = item_rows()
        assert len(rows) == 1
        assert rows[0][3] == "zzz"

        # an unknown value is refused at construction, before any query
        settings.SCHEDULER_RESOURCE_ORDER = "nonsense"
        with pytest.raises(SchedulerInitializationError):
            WorkerProcess({"selected_ids": [header.id]})
    finally:
        settings.SCHEDULER_RESOURCE_ORDER = "uuid_sorted"


@pytest.mark.django_db(transaction=True)
def test_block_unblock_off_by_one(scheduling_fixture):
    """A dependency-false step blocks every following step, and unblocks them
    *inclusively* (mixin C13): an exclusive unblock slice would leave the last
    wait step blocked forever. With the tool booked for local 09:00-10:00
    (08:00-09:00 UTC) the chain starts at the booking's exact end - A 10:00-10:30,
    B 10:30-11:00, C 11:00-11:30, D 11:30-12:00 local (09:00-11:00 UTC).
    Name referenced from `scheduling/utils_mixin.py:248`."""
    fx = scheduling_fixture
    header = make_header(107, "G")
    step_a = make_step(header, 0, fx["categories"]["beta"].name, tool=True, tool_needed=True)
    for previous_id in (1, 2, 3):
        make_step(header, previous_id, fx["categories"]["alpha"].name)  # wait steps behind A

    # book the tool for local 09:00-10:00 = 08:00-09:00 UTC (day 1's first two hours)
    make_booking(
        fx["tools"]["beta"], step_a, datetime(2026, 1, 15, 8, 0, tzinfo=UTC), datetime(2026, 1, 15, 9, 0, tzinfo=UTC)
    )

    run_worker([header.id])

    rows = item_rows()
    # the booking row survives the run; the chain is the four non-booking
    # rows (an exclusive unblock slice would strand step D)
    scheduled = [row for row in rows if not row[6]]
    assert len(scheduled) == 4
    rows = scheduled
    assert rows[0][0] == "ToolItem" and rows[0][3] == "sched-tool-beta"
    starts = [row[4] for row in rows]
    assert starts == [
        "2026-01-15T09:00:00+00:00",  # 10:00 local: the booking's exact end, not 09:45
        "2026-01-15T09:30:00+00:00",
        "2026-01-15T10:00:00+00:00",
        "2026-01-15T10:30:00+00:00",
    ]
    stops = [row[5] for row in rows]
    assert stops == [
        "2026-01-15T09:30:00+00:00",
        "2026-01-15T10:00:00+00:00",
        "2026-01-15T10:30:00+00:00",
        "2026-01-15T11:00:00+00:00",
    ]


# --------------------------------------------------------------------------------------
# chain availability (prompt 26). `_check_chain_availability` crashed with a
# ValueError on *every* call until prompt 26's step-1 repair: `self.tool_ids` /
# `self.operator_ids` are Python lists (scheduling/utils.py:979), so
# `resource_ids == resource_id` is the scalar False, and NumPy >= 2 rejects
# `np.where(False)` ("Calling nonzero on 0d arrays is not allowed"). The path only
# runs with `strict_prioritization` on and a step's `chain & chain_needed`, and no
# fixture set that combination, so nothing ever entered the function and the crash
# was never caught. The unit test below pins the repair; the two DB tests are the
# fit / no-fit pair prompt 26 §5(b) asks for - without a test that enters the
# function, "the suite is green" says nothing about the chain walk.
# --------------------------------------------------------------------------------------


def test_chain_availability_does_not_raise_with_list_ids():
    """Production-shaped state (ids as Python lists) must yield verdicts, not a
    ValueError, and the call must leave the load matrix bit-identical - the
    writes go into the function's local copy, never into `self.*_load_np`."""
    import numpy as np
    import pandas as pd

    from scheduling.utils import WorkerProcess

    worker = WorkerProcess()  # no args: construction returns before any DB access
    intervals = [datetime(2026, 1, 15, 8, 0, tzinfo=UTC) + timedelta(minutes=15 * i) for i in range(12)]
    worker.intervals = intervals
    worker.time_interval = timedelta(minutes=15)
    worker.time_interval_int = 15

    ids = [uuid.UUID(int=1), uuid.UUID(int=2), uuid.UUID(int=3)]
    worker.tool_ids = ids  # production shape: a list, exactly as process_resources binds it
    worker.tool_ids_np = np.array(ids)
    worker.tool_load_np = np.zeros((len(intervals), len(ids)), dtype=bool)
    worker.tool_load_max_np = np.ones((len(intervals), len(ids)), dtype=bool)
    worker.operator_ids = ids
    worker.operator_ids_np = np.array(ids)
    worker.operator_load_np = np.zeros((len(intervals), len(ids)), dtype=bool)
    worker.operator_load_max_np = np.ones((len(intervals), len(ids)), dtype=bool)

    # two rows: step 0 is the current step (its own row is never read by the
    # chain walk); step 1 is the follower the walk must process, qualified for
    # ids[0] only so blocking that one column refuses the chain
    frame = pd.DataFrame(
        [
            {
                "previous_id": 0,
                "time_remaining": 30,
                "same_day_needed": False,
                "tool_needed": True,
                "qualified_tools": [ids[0]],
                "chain_needed": True,
                "operator_needed": False,
                "qualified_operators": [],
            },
            {
                "previous_id": 1,  # != 0 keeps the walk alive past chain_index 1
                "time_remaining": 30,
                "same_day_needed": False,
                "tool_needed": True,
                "qualified_tools": [ids[0]],
                "chain_needed": False,  # the walk stops after this follower
                "operator_needed": True,
                "qualified_operators": [ids[0]],
            },
        ]
    )
    worker._load_steps_frame(frame)

    # everything free: the chain fits, and the call leaves the load matrix alone
    before = worker.tool_load_np.copy()
    assert worker.check_chain_availability(False, 0, 0, 2, ids[0]) is True
    assert np.array_equal(worker.tool_load_np, before)

    # the follower's window [2, 4) busy on its only qualified tool: refused,
    # and still no write to the real matrix
    worker.tool_load_np[2:4, 0] = True
    before = worker.tool_load_np.copy()
    assert worker.check_chain_availability(False, 0, 0, 2, ids[0]) is False
    assert np.array_equal(worker.tool_load_np, before)

    # ... and the same verdict pair on the operator side
    before = worker.operator_load_np.copy()
    assert worker.check_chain_availability(True, 0, 0, 2, ids[0]) is True
    assert np.array_equal(worker.operator_load_np, before)
    worker.operator_load_np[2:4, 0] = True
    before = worker.operator_load_np.copy()
    assert worker.check_chain_availability(True, 0, 0, 2, ids[0]) is False
    assert np.array_equal(worker.operator_load_np, before)


@pytest.mark.django_db(transaction=True)
def test_chain_that_fits_is_scheduled(scheduling_fixture):
    """A `chain & chain_needed` step under strict prioritization whose follower's
    tool is free in the advanced window is scheduled normally: A 08:00-08:30,
    B 08:30-09:00 UTC. Enters `check_chain_availability` (prompt 26 §5(b): no
    pre-existing fixture did - chaining is disabled without strict
    prioritization, `utils_mixin.py:128`)."""
    from scheduling.models import ScheduleCreationSettings

    fx = scheduling_fixture
    ScheduleCreationSettings.objects.filter(pk=1).update(strict_prioritization=True)

    header = make_header(110, "K")
    make_step(header, 0, fx["categories"]["beta"].name, tool=True, tool_needed=True, chain=True, chain_needed=True)
    make_step(header, 1, fx["categories"]["beta"].name, tool=True, tool_needed=True)

    run_worker([header.id])

    rows = [row for row in item_rows() if not row[6]]
    assert len(rows) == 2
    assert rows[0][3] == rows[1][3] == "sched-tool-beta"
    assert rows[0][4] == "2026-01-15T08:00:00+00:00" and rows[0][5] == "2026-01-15T08:30:00+00:00"
    assert rows[1][4] == "2026-01-15T08:30:00+00:00" and rows[1][5] == "2026-01-15T09:00:00+00:00"


@pytest.mark.django_db(transaction=True)
def test_chain_refused_when_follower_tool_busy(scheduling_fixture):
    """The same sheet, but the tool is user-booked for 08:30-09:00 UTC: A's own
    window [08:00, 08:30) is free, yet the chain is refused because the
    follower's window [08:30, 09:00) is booked out - so A slips to 09:00 and
    the schedule differs from the fit case. This is what proves the chain walk
    is entered and its verdict honoured; before prompt 26's repair this run
    died with the np.where ValueError instead of scheduling."""
    from scheduling.models import ScheduleCreationSettings

    fx = scheduling_fixture
    ScheduleCreationSettings.objects.filter(pk=1).update(strict_prioritization=True)

    header = make_header(111, "L")
    step_a = make_step(
        header, 0, fx["categories"]["beta"].name, tool=True, tool_needed=True, chain=True, chain_needed=True
    )
    make_step(header, 1, fx["categories"]["beta"].name, tool=True, tool_needed=True)

    # book the tool for 08:30-09:00 UTC: one interval after A's window starts,
    # exactly inside the follower's advanced window
    make_booking(
        fx["tools"]["beta"], step_a, datetime(2026, 1, 15, 8, 30, tzinfo=UTC), datetime(2026, 1, 15, 9, 0, tzinfo=UTC)
    )

    run_worker([header.id])

    rows = item_rows()
    booking = [row for row in rows if row[6]]
    assert len(booking) == 1
    assert (booking[0][4], booking[0][5]) == ("2026-01-15T08:30:00+00:00", "2026-01-15T09:00:00+00:00")
    scheduled = [row for row in rows if not row[6]]
    assert len(scheduled) == 2
    # the chain refusal pushed A past the booking - the schedule differs from
    # test_chain_that_fits_is_scheduled, which starts at 08:00
    assert scheduled[0][4] == "2026-01-15T09:00:00+00:00" and scheduled[0][5] == "2026-01-15T09:30:00+00:00"
    assert scheduled[1][4] == "2026-01-15T09:30:00+00:00" and scheduled[1][5] == "2026-01-15T10:00:00+00:00"


# --------------------------------------------------------------------------------------
# group selection: the vectorised twin must agree with the scalar rule for every
# method x bitmask pattern (pinned by scheduling/utils.py:38 and
# runsheets/group_selection.py:169; defect C28's lesson is that two copies of a
# rule drift apart). Pure unit tests - no DB, no worker.
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("group_count", [1, 2, 3, 5, 8])
def test_group_selection_batch_matches_scalar(group_count):
    """Zip-wise equality across methods 0-7 + 99 and ten bitmask patterns.

    The first vectorised version failed this test twice over (measured
    2026-12-16): method-5 rows never got their bitmask applied at all, and
    method-4 rows with a single set bit above position 0 answered "nothing"
    where the scalar rule keeps the raw bitmask.
    """
    from runsheets.group_selection import select_group_flags, select_group_flags_batch

    methods = [0, 1, 2, 3, 4, 5, 6, 7, 99]
    masks = [None, 0, 1, 2, 3, 5, 6, 0b111111, 0b10000000, 0b101]
    pairs = [(method, mask) for method in methods for mask in masks]

    batch = select_group_flags_batch([method for method, _ in pairs], [mask for _, mask in pairs], group_count)
    assert batch.shape == (len(pairs), group_count)
    for index, (method, mask) in enumerate(pairs):
        assert batch[index].tolist() == select_group_flags(method, mask, group_count), (method, mask, group_count)


@pytest.mark.parametrize("method", [0, 1, 2, 3, 4, 5, 6, 7, 99])
def test_group_selection_batch_group_count_zero(method):
    """0 groups: the scalar answers [] for every method (`range(0)` never fills
    a flag, and method 4's scan hits `first == last` on the empty row); the
    batch answers a zero-width row. The first vectorised version raised
    `ValueError: attempt to get argmax of an empty sequence` here."""
    from runsheets.group_selection import select_group_flags, select_group_flags_batch

    assert select_group_flags(method, 0b111111, 0) == []
    batch = select_group_flags_batch([method], [0b111111], 0)
    assert batch.shape == (1, 0)
    assert batch[0].tolist() == []


def test_group_selection_mask_and_single_bit_edges():
    """The measured edges the parity comparison rests on (the scalar function
    is the scheduler's own rule, re-checked here):

    * method 5 keeps the raw bitmask, bits at or beyond group_count dropped,
      `None` reading as 0;
    * method 4: a single set bit at position 0 answers "nothing"
      (`first == last`), a single set bit above it keeps the raw bitmask
      (`last` stays 0, so `range(first, last)` is empty), and two or more
      bits union the bitmask with the span - which makes the span inclusive
      of both ends.
    """
    from runsheets.group_selection import select_group_flags

    # method 5: raw bitmask
    assert select_group_flags(5, 0b101, 3) == [True, False, True]
    assert select_group_flags(5, 0b10000000, 3) == [False, False, False]  # bit beyond count
    assert select_group_flags(5, None, 2) == [False, False]  # NULL reads as 0
    assert select_group_flags(5, 0b111111, 2) == [True, True]  # high bits dropped

    # method 4: single-bit edges and the inclusive span
    assert select_group_flags(4, 0b1, 3) == [False, False, False]  # sole bit at 0 -> nothing
    assert select_group_flags(4, 0b10, 3) == [False, True, False]  # sole bit above 0 -> bitmask
    assert select_group_flags(4, None, 3) == [False, False, False]
    assert select_group_flags(4, 0b11, 3) == [True, True, False]  # span covers both ends
    assert select_group_flags(4, 0b101, 8) == [True, True, True] + [False] * 5  # gap filled
    assert select_group_flags(4, 0b10000000, 8) == [False] * 7 + [True]  # sole bit at 7 survives


# --------------------------------------------------------------------------------------
# The weekday bit order (utils.py §7.5 + convert_weekdays) and the completion clamp
# (mixin C14). Both are white-box on purpose: `process_runsheets` ceils durations to
# interval multiples, so a non-multiple duration is only reachable by driving
# `schedule_interval_for_step` directly - which is exactly what the clamp defends
# against.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_weekday_bit_order_matches_convert_weekdays(scheduling_fixture):
    """Bit 0 = Monday everywhere. `read_schedule_settings` builds `week_day_flags`
    by reversing `bin()` (utils.py:286-293); `convert_weekdays` emits the same
    reversal as a string (utils.py:1494-1508); and pandas `Index.day_of_week`
    (Monday=0 ... Sunday=6) is the index the flags are looked up with
    (utils.py:803). Name pinned by the comment at `scheduling/utils.py:801-802`."""
    import numpy as np
    import pandas as pd

    from scheduling.models import ScheduleCreationSettings
    from scheduling.utils import WorkerProcess

    fx = scheduling_fixture
    worker = WorkerProcess({"selected_ids": fx["selected_ids"]})

    # the fixture setting: week_days = 31 = Mon-Fri
    assert worker.week_days == 31
    assert worker.week_day_flags == [True, True, True, True, True, False, False]

    for week_days in (0b1111111, 31, 8, 64, 0):
        ScheduleCreationSettings.objects.filter(pk=1).update(week_days=week_days)
        worker.read_schedule_settings({"selected_ids": fx["selected_ids"]})
        converted = worker.convert_weekdays(worker.week_days)
        # convert_weekdays emits bit 0 first; the flag positions beyond the mask's
        # bit length stay False, so padding the string to 7 reproduces the flags
        assert [char == "1" for char in converted] + [False] * (7 - len(converted)) == worker.week_day_flags

    # single-bit spot checks: 8 = Thursday, 64 = Sunday
    ScheduleCreationSettings.objects.filter(pk=1).update(week_days=8)
    worker.read_schedule_settings({"selected_ids": fx["selected_ids"]})
    assert worker.week_day_flags == [False, False, False, True, False, False, False]
    ScheduleCreationSettings.objects.filter(pk=1).update(week_days=64)
    worker.read_schedule_settings({"selected_ids": fx["selected_ids"]})
    assert worker.week_day_flags == [False, False, False, False, False, False, True]

    # the nullable column's missing mask means "no restriction" (prompt 10 §4)
    assert worker.convert_weekdays(None) == "1111111"
    assert worker.convert_weekdays(float("nan")) == "1111111"

    # §7.5's lookup: `np.asarray(week_day_flags)[index.day_of_week]`. 2026-01-12 is
    # a Monday, so the seven days from it cover Monday..Sunday in day_of_week order
    days = pd.DatetimeIndex([datetime(2026, 1, 12 + offset, tzinfo=UTC) for offset in range(7)])
    assert list(days.day_of_week) == list(range(7))  # Monday = 0 ... Sunday = 6
    flags = np.asarray([True, True, True, True, True, False, False])  # the fixture's 31
    assert [bool(flags[dow]) for dow in days.day_of_week] == [True, True, True, True, True, False, False]


def test_completion_uses_le_zero():
    """Mixin C14 (utils_mixin.py:731): completion is `time_remaining <= 0` plus a
    `max(int(...), 0)` clamp - exact equality with zero could miss the completion
    when the float pipeline overshoots. A 40-minute step on 15-minute intervals
    ends at 10 - 15 = -5, clamped to 0, and `stop` lands on the interval end
    (08:45). The name is pinned by the comment at `scheduling/utils_mixin.py:731`."""
    import pandas as pd

    from scheduling.utils import WorkerProcess

    worker = WorkerProcess()  # no args: construction returns before any DB access
    worker.intervals = [
        datetime(2026, 1, 15, 8, 0, tzinfo=UTC),
        datetime(2026, 1, 15, 8, 15, tzinfo=UTC),
        datetime(2026, 1, 15, 8, 30, tzinfo=UTC),
    ]
    worker.time_interval = timedelta(minutes=15)
    worker.time_interval_int = 15
    frame = pd.DataFrame(
        [
            {
                "start": SENTINEL,
                "stop": SENTINEL,
                "tool_id": uuid.UUID(int=0),
                "operator_id": uuid.UUID(int=0),
                # not an exact multiple of the interval: the third step overshoots to -5
                "duration": 40,
                "time_remaining": 40,
            }
        ]
    )
    worker._load_steps_frame(frame)

    zero = uuid.UUID(int=0)
    step = worker.all_steps_np[0]
    for interval_index in range(2):
        worker.schedule_interval_for_step(interval_index, 0, False, zero, False, zero)
        # 40 -> 25 -> 10: still open, `stop` is the not-started sentinel
        assert int(step[worker.col["time_remaining"]]) == 25 - 15 * interval_index
        assert step[worker.col["stop"]] == SENTINEL

    worker.schedule_interval_for_step(2, 0, False, zero, False, zero)
    # 10 - 15 = -5, caught by `<= 0` and clamped to 0 - a `== 0` gate would have
    # missed the completion here and never released the step's locks
    assert int(step[worker.col["time_remaining"]]) == 0
    assert step[worker.col["start"]] == FROZEN_START_UTC
    # stop = interval start + one interval = 08:30 + 15 min = 08:45
    assert step[worker.col["stop"]] == datetime(2026, 1, 15, 8, 45, tzinfo=UTC)


# --------------------------------------------------------------------------------------
# the worker's exception paths: every custom exception in scheduling/exceptions.py that
# a run can raise, with its exact message and the trigger its code comment describes.
# --------------------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_no_steps_to_schedule_error(scheduling_fixture):
    """An ACTIVE sheet without steps raises NoStepsToScheduleError
    ("No steps available for scheduling!") from `run_scheduling` instead of
    writing an empty schedule."""
    from scheduling.exceptions import NoStepsToScheduleError

    empty = make_header(109, "I")  # ACTIVE but step-less

    with pytest.raises(NoStepsToScheduleError, match="No steps available for scheduling!"):
        run_worker([empty.id])


@pytest.mark.django_db(transaction=True)
def test_no_time_intervals_error(scheduling_fixture):
    """`create_intervals` raises NoTimeIntervalsError when the exit flag is already
    set and no interval can be produced for the window."""
    from scheduling.exceptions import NoTimeIntervalsError
    from scheduling.utils import WorkerProcess

    worker = WorkerProcess({"selected_ids": scheduling_fixture["selected_ids"]})
    worker.exit.set()
    with pytest.raises(NoTimeIntervalsError, match="No time intervals available"):
        worker.create_intervals()


@pytest.mark.django_db(transaction=True)
def test_scheduler_initialization_errors(scheduling_fixture):
    """Both SchedulerInitializationError triggers of `read_schedule_settings`
    (utils.py:203-209): a missing frontend timezone (a bare worker that never ran
    the timezone read) and a deleted settings row."""
    from scheduling.exceptions import SchedulerInitializationError
    from scheduling.models import ScheduleCreationSettings
    from scheduling.utils import WorkerProcess

    bare = WorkerProcess()  # no args: no timezone_frontend attribute
    with pytest.raises(SchedulerInitializationError, match="Timezone input error!"):
        bare.read_schedule_settings({"selected_ids": []})

    ScheduleCreationSettings.objects.filter(pk=1).delete()
    with pytest.raises(SchedulerInitializationError, match="Not able to retrieve schedule creation settings!"):
        WorkerProcess({"selected_ids": scheduling_fixture["selected_ids"]})


def test_schedule_item_write_error_wraps_serializer_errors():
    """`_validated_item_rows` returns [] for empty input and wraps serializer
    validation errors in ScheduleItemWriteError (the message is the errors dict)
    instead of writing a partial schedule."""
    from scheduling.exceptions import ScheduleItemWriteError
    from scheduling.serializers import ToolItemSchedulingSerializer
    from scheduling.utils import WorkerProcess

    assert WorkerProcess._validated_item_rows(ToolItemSchedulingSerializer, []) == []

    with pytest.raises(ScheduleItemWriteError) as excinfo:
        WorkerProcess._validated_item_rows(ToolItemSchedulingSerializer, [{}])
    errors = excinfo.value.args[0]
    assert 0 in errors
    assert {field.code for field in errors[0]["step_id"]} == {"required"}
    assert {field.code for field in errors[0]["object_id"]} == {"required"}
