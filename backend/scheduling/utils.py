# B6 fix (prompts/02-phase-1-settings.md SS6.1): this module used to `import django` and
# call `django.setup()` at module import time, which breaks under any WSGI/ASGI/management
# command and risks app-registry recursion. `django.db` still has to be imported here
# because run_scheduling() below calls django.db.connections.close_all(); populating the
# app registry moved into run() instead. That guard is a no-op under `fork` - which
# `WorkerProcess.start()` now pins, because Python 3.14 made `forkserver` the default and
# a forkserver child cannot re-import this module at all (its model imports raise
# AppRegistryNotReady while the process object is being unpickled; see
# `shared/mp_start.py` and docs/oncall.md §4.7). The comment about multiprocessing in
# INSTALLED_APPS that used to sit here is stale: B3 removed that entry and scheduling
# only ever needed the stdlib `multiprocessing` module, imported below.
import django.db
from django.apps import apps

# Prompt 15 §3 (defects C16, C17): cross-process mutual exclusion for the single
# scheduler run. `locks` imports only django/psycopg, so there is no cycle.
import logging

from scheduling.locks import SKIPPED_RUN_MESSAGE, release_scheduler_lock, try_acquire_scheduler_lock

logger = logging.getLogger("azura.scheduling")

# from typeguard import typechecked

# import cProfile

import multiprocessing as mp

# Python 3.14 (measured 02/Jan/2027): the default start method on Linux is now
# `forkserver`, which pickles this module's `WorkerProcess` and re-imports the module in a
# cold child - so the model imports below raise `AppRegistryNotReady` before `run()` can
# bootstrap Django, and `create-schedule` answers 200 with no schedule written. `start()`
# therefore pins the interpreter back to `fork`, the method these children are written
# for; see `shared/mp_start.py` (standard library only, so this import adds no
# app-registry dependency) and docs/oncall.md §4.7.
from shared import mp_start
from resources.models import Tool, ToolQualification, ProcessCategory

# from resources.serializers import ToolSerializer, ToolQualificationSerializer, ProcessCategorySerializer
from runsheets.models import Header, Group, Step

# Prompt 12 s2: the scheduler refuses a sheet that is not ACTIVE; naming the state is the
# point, since `1` here and `state__lte=1` in runsheets are the same contract read twice.
from runsheets.enums import HeaderState

# Prompt 14 §5: the one group-selection implementation. The scheduler used to carry a
# second copy of it here (lines 914-962) and the two had drifted on selection_method 0,
# 2 and 3; `runsheets/group_selection.py` is now the only place the rules are written.
# Prompt 16 §6.8 swapped the per-step scalar call for the vectorised batch twin; the
# parity test in tests/test_scheduling_worker.py pins the two to each other.
from runsheets.group_selection import select_group_flags_batch
from scheduling.exceptions import (
    NoStepsToScheduleError,
    NoTimeIntervalsError,
    ScheduleItemWriteError,
    SchedulerInitializationError,
)
from scheduling.models import ScheduleCreationSettings, ToolItem, WaitItem
from scheduling.serializers import (
    ToolItemSchedulingSerializer,
    WaitItemSchedulingSerializer,
    ToolItemSerializer,
    WaitItemSerializer,
    SchedulingEventLogSerializer,
)
from scheduling.data import globe_areas, timezones
from shared.models import Globals
from datetime import datetime, date, time, timedelta, UTC

from django.conf import settings as django_settings
from django.db import transaction

try:
    from zoneinfo import ZoneInfo
except ImportError:
    from backports.zoneinfo import ZoneInfo

import numpy as np
import numpy.typing as npt

import pandas as pd
# pd.set_option('use_inf_as_na', True)


import json
import uuid

from itertools import chain
from .utils_mixin import WorkerProcessMixIn

# Prompt 16 §3 (defect C24): the scheduling interval, in minutes, from one named
# constant. It was the literal `15` in three places - the start-date rounding in
# `read_schedule_settings`, `time_interval_int` in `_run_scheduling`, and the
# duration rounding in `process_runsheets` (`dt.ceil('15 min')`) - and the
# interval is not user-configurable (`ScheduleCreationSettings` has no interval
# field), so the three matched today. A single constant keeps them matched if
# the interval ever becomes configurable; `scheduling/services.py` imports it
# from here for its own rounding.
SCHEDULE_INTERVAL_MINUTES: int = 15

#: Accepted values of `settings.SCHEDULER_RESOURCE_ORDER` (prompt 16 §5).
RESOURCE_ORDER_CHOICES = ("uuid_sorted", "previous_id")


class WorkerProcess(mp.Process, WorkerProcessMixIn):
    debug: bool
    name: str
    enable_timer: bool
    timezone_frontend: str
    selected_ids: list[uuid.UUID]
    start_time: time
    end_time: time
    week_days: int
    schedule_duration: int
    schedule_start_now: bool
    schedule_start: datetime
    strict_prioritization: bool
    business_block: bool
    replace_existing: bool
    start_date: datetime
    daily_start_time: datetime
    daily_end_time: datetime
    business_block_enable: bool
    week_day_flags: list[bool]
    time_interval_int: int
    time_interval: timedelta
    all_steps: pd.DataFrame
    _all_steps: pd.DataFrame
    all_steps_np: npt.NDArray[np.generic]
    selected_id_index: int
    intervals: list[datetime]
    step_columns: list[str]

    tool_load: pd.core.frame.DataFrame
    tool_load_max: pd.core.frame.DataFrame
    operator_load: pd.core.frame.DataFrame
    operator_load_max: pd.core.frame.DataFrame

    tool_load_np: npt.NDArray[np.bool_]
    tool_load_max_np: npt.NDArray[np.bool_]
    tool_ids: list[uuid.UUID]
    tool_ids_np: npt.NDArray[np.generic]

    operator_load_np: npt.NDArray[np.bool_]
    operator_load_max_np: npt.NDArray[np.bool_]
    operator_ids: list[uuid.UUID]
    operator_ids_np: npt.NDArray[np.generic]

    tool_lock: npt.NDArray[np.int16]
    operator_lock: npt.NDArray[np.int16]

    intervals_df: pd.core.frame.DataFrame

    categories: pd.core.frame.DataFrame
    qualifications: pd.core.frame.DataFrame
    qualifications_by_type: dict[int, pd.core.frame.DataFrame]

    time_elapsed: timedelta

    # Prompt 16 §1: name -> column-position map for the hot loop; rebuilt with
    # every all_steps frame swap (see `_load_steps_frame`).
    col: dict[str, int]
    # Prompt 16 §2.1/§5: resource position lookup and the gated deterministic
    # resource ordering (settings.SCHEDULER_RESOURCE_ORDER).
    tool_id_index: dict[uuid.UUID, int]
    operator_id_index: dict[uuid.UUID, int]
    resource_order_maps: dict[int, dict[uuid.UUID, tuple[int, str]]]
    deterministic_resource_order: bool

    def __init__(self, args: dict | None = None):
        if args is None:
            args = {}
        mp.Process.__init__(self)
        self.exit: mp.synchronize.Event = mp.Event()

        self.name: str = "WorkerProcess"

        # shared class instance is first created without args
        # so return without throwing error in that case
        if not len(args):
            return

        self.debug: bool = False
        self.enable_timer: bool = False  # enable to time only selected code sections

        if self.debug:
            logger.debug("[%s] initialization started", self.name)

        # typechecked(self.obtain_timezone())
        self.obtain_timezone()
        # typechecked(self.read_schedule_settings(args))
        self.read_schedule_settings(args)

    def obtain_timezone(self) -> None:

        # retrieve frontend timezone
        try:
            global_settings = Globals.objects.get(pk=1)
        except Globals.DoesNotExist:
            # Prompt 17 §7: was a bare `except:`, which also swallowed database
            # errors into the silent default timezone. A missing Globals row is
            # the only expected failure; a database outage now propagates.
            self.timezone_frontend = "Europe/Amsterdam"
            return

        globe_area = globe_areas[global_settings.globe_area]
        area_timezones = []

        for timezone in timezones:
            split = timezone.split("/")

            if split[0] == globe_area:
                area_timezones.append(split[1])

        area_timezones = sorted(area_timezones)
        zone = area_timezones[global_settings.timezone]
        self.timezone_frontend: str = globe_area + "/" + zone

        # for testing all timezones
        # for timezone in timezones:
        #    utcnow = datetime.now(timezone.utc)
        #    utcnow = utcnow.replace(tzinfo=ZoneInfo(timezone))
        #    print(utcnow)

        if self.debug:
            logger.debug("[%s] frontend timezone information was read", self.name)

    def read_schedule_settings(self, args: dict) -> None:

        if not hasattr(self, "timezone_frontend"):
            raise SchedulerInitializationError("Timezone input error!")

        try:
            instance = ScheduleCreationSettings.objects.get(pk=1)
        except ScheduleCreationSettings.DoesNotExist:
            raise SchedulerInitializationError("Not able to retrieve schedule creation settings!") from None

        # copy settings
        self.selected_ids: list[uuid.UUID] = args["selected_ids"]
        self.start_time: time = instance.start_time  # daily start time
        self.end_time: time = instance.end_time  # daily end time
        self.week_days: int = instance.week_days
        self.schedule_duration: int = instance.schedule_duration
        self.schedule_start_now: bool = instance.schedule_start_now
        self.schedule_start: datetime = instance.schedule_start  # schedule start date set by user
        self.strict_prioritization: bool = instance.strict_prioritization
        self.business_block: bool = instance.business_block
        self.replace_existing: bool = (
            instance.replace_existing
        )  # replace_existing is dealt with in the calling view or updater

        # overrides from updater
        if "schedule_start_now" in args:
            self.schedule_start_now = args["schedule_start_now"]

        if "schedule_start" in args:
            self.schedule_start = args["schedule_start"]

        if "replace_existing" in args:
            self.replace_existing = args["replace_existing"]

        # Prompt 16 §5: the gated resource-selection order (defect C23). Read
        # once per run so a run cannot mix orders halfway through.
        self.resource_order: str = getattr(django_settings, "SCHEDULER_RESOURCE_ORDER", "uuid_sorted")
        if self.resource_order not in RESOURCE_ORDER_CHOICES:
            raise SchedulerInitializationError(
                f"SCHEDULER_RESOURCE_ORDER must be one of {RESOURCE_ORDER_CHOICES}, got {self.resource_order!r}"
            )
        self.deterministic_resource_order: bool = self.resource_order == "previous_id"

        # Prompt 16 §2.4/§3: the interval is set here - the one place every run
        # passes through - so `create_intervals`, the mixin's interval counting
        # and the start-date rounding below all read the same value.
        self.time_interval_int: int = SCHEDULE_INTERVAL_MINUTES  # minutes
        self.time_interval: timedelta = timedelta(minutes=self.time_interval_int)

        # calculate schedule start date; round up to the nearest interval
        time_interval: timedelta = self.time_interval
        utcnow: datetime = datetime.now(UTC)  # ensure that both utcnow instances in next line are exactly equal
        utcnow = utcnow.replace(tzinfo=UTC)  # make timezone aware
        minimal: datetime = datetime.min  # earliest possible datetime
        minimal = minimal.replace(tzinfo=UTC)

        if self.schedule_start_now:  # round up to the nearest interval
            self.start_date = utcnow + ((minimal - utcnow) % time_interval)
        else:
            self.start_date = self.schedule_start + ((minimal - self.schedule_start) % time_interval)

        # convert to frontend timezone
        self.start_date = datetime.fromtimestamp(self.start_date.timestamp(), ZoneInfo(self.timezone_frontend))

        # create datetime object with correct time(); use time() function only; not date
        start_date: datetime = datetime.now(UTC)
        start_date = start_date.replace(
            hour=self.start_time.hour, minute=self.start_time.minute, second=0, microsecond=0, tzinfo=UTC
        )
        self.daily_start_time = (
            minimal + round((start_date - minimal) / time_interval) * time_interval
        )  # round time to the nearest interval (do not round up)
        end_date = start_date.replace(
            hour=self.end_time.hour, minute=self.end_time.minute, second=0, microsecond=0, tzinfo=UTC
        )
        self.daily_end_time = (
            minimal + round((end_date - minimal) / time_interval) * time_interval
        )  # round time to the nearest interval (do not round up)

        # sanity check
        if self.daily_start_time.time() > self.daily_end_time.time():
            self.start_time = self.end_time  # disable daily start/end time

        self.business_block_enable: bool = False
        if (self.start_time != self.end_time) and self.business_block:
            self.business_block_enable = True

        # print(self.start_time)
        # print(self.daily_start_time.time())
        # print(self.end_time)
        # print(self.daily_end_time.time())

        # disallow more than x runsheets for scheduling
        del self.selected_ids[50:]

        # Prompt 17 §6: bits past Sunday cannot be mapped to a weekday - the
        # `bin()` reversal below would index `week_day_flags` out of range
        # (week_days=128 measured: IndexError, which killed the run with a bare
        # traceback). The create-schedule serializer now refuses such values
        # (§5); this guard is for rows written before it existed or through the
        # shell. week_days=0 stays legal here: the flags come out all-False and
        # every interval is disabled - the documented "no days" shape that
        # tests/test_scheduling_worker.py::test_weekday_bit_order_matches_convert_weekdays
        # pins.
        if self.week_days > 127:
            raise SchedulerInitializationError(
                f"week_days={self.week_days} is out of range (0-127); bits past Sunday cannot be mapped to a weekday"
            )

        # convert binary number representing week days to list of booleans
        binary_list = bin(self.week_days)
        reverse_list = binary_list[-1:1:-1]  # 0b part cut out as well
        # Prompt 17 §6: pad to the full seven-day cycle. A mask shorter than
        # seven characters (the default week_days=31 gives five) left the flag
        # list correct only because the loop stopped early; the mule's
        # `weekday()` indexing over the same string needs the padding too
        # (docs/schedule-jobs.md §6).
        reverse_list = reverse_list.ljust(7, "0")

        self.week_day_flags: list[bool] = [False] * 7
        for i, x in enumerate(reverse_list):
            if x == "1":
                self.week_day_flags[i] = True

        if self.debug:
            logger.debug("[%s] schedule settings were read", self.name)

    def shutdown(self) -> None:

        if self.debug:
            logger.debug("[%s] shutdown initiated", self.name)

        try:
            event_form = {}
            event_form["message"] = "Scheduler stop signal received"
            event_form["schedule_start"] = "1990-01-01T00:00"  # need to provide it for some reason
            event_serializer = SchedulingEventLogSerializer(data=event_form, partial=True)

            if event_serializer.is_valid():
                event_serializer.save()
        except Exception:
            # Prompt 17 §7: was a bare `except: pass` - a database outage while
            # logging the stop signal was invisible. The stop itself (below) is
            # what matters; the log line is best-effort and now says so.
            logger.exception("could not log the scheduler stop signal")

        self.exit.set()

    def start(self) -> None:  # mp.Process.start, pinned to `fork`
        # The last point before the OS duplicates this process, and therefore the last
        # point at which the choice can still be made: `fork` hands the child the parent's
        # loaded app registry, which every method below assumes. On the 3.14 default
        # (`forkserver`) the process object is pickled instead and this module is
        # re-imported in a cold child, so the model imports at the top of this file raise
        # `AppRegistryNotReady` and the run never happens - see `shared/mp_start.py` and
        # docs/oncall.md §4.7. `UpdateProcess` inherits this method.
        mp_start.ensure_fork_start_method()
        mp.Process.start(self)

    def run(self) -> None:  # special function called after start()

        if not apps.ready:  # no-op under `fork` (start() above keeps us on it)
            django.setup()

        if self.debug:  # send error messages to console
            self.run_scheduling()
            return

        try:  # semd error messages to SchedulingEventLogSerializer
            self.run_scheduling()
        except Exception as error_message:
            event_form = {}
            event_form["message"] = "Error: " + str(error_message)
            event_form["schedule_start"] = "1990-01-01T00:00"  # need to provide it for some reason
            event_serializer = SchedulingEventLogSerializer(data=event_form, partial=True)

            if event_serializer.is_valid():
                event_serializer.save()
            else:
                logger.error("event log serializer rejected the error report: %s", event_serializer.errors)

    def run_scheduling(self) -> None:
        """Single-scheduler entry point (prompt 15 §3; defects C16, C17).

        Both schedulable processes funnel through here - the request-started
        `WorkerProcess` child (`run()`) and the mule's `UpdateProcess`
        (`run_update()` ends in this method) - so this is the one place
        cross-process mutual exclusion can live. The `pg_try_advisory_lock`
        taken on a dedicated connection (`scheduling/locks.py`) is held for
        the duration of the run; a second run anywhere in the deployment
        fails fast, writes a `SchedulingEventLog` row saying why, and returns.
        """
        # Prompt 17 §3: the update path (services.UpdateProcess.run) holds the
        # lock for its whole run - old-item clearing, recomputation and the
        # write-back must not interleave with anything else. By the time
        # run_update() gets here the lock is already held by this process, so
        # reuse it instead of trying to take it a second time.
        if getattr(self, "_scheduler_lock", None) is not None:
            self._run_scheduling()
            return

        lock_connection = try_acquire_scheduler_lock()

        if lock_connection is None:
            self.log_run_skipped_by_lock()
            return

        try:
            self._run_scheduling()
        finally:
            release_scheduler_lock(lock_connection)

    def log_run_skipped_by_lock(self) -> None:
        """Record in the event log that this child had to give up the run."""
        try:
            event_form = {}
            event_form["message"] = SKIPPED_RUN_MESSAGE
            event_form["schedule_start"] = "1990-01-01T00:00"  # need to provide it for some reason
            event_serializer = SchedulingEventLogSerializer(data=event_form, partial=True)

            if event_serializer.is_valid():
                event_serializer.save()
        except Exception:
            logger.exception("could not log the lock-skipped run in SchedulingEventLog")

    # @typechecked
    def _run_scheduling(self) -> None:

        # check for proper initialization
        if not hasattr(self, "timezone_frontend") or not hasattr(self, "start_date"):
            raise SchedulerInitializationError("Schedule creation initialization error!")

        django.db.connections.close_all()  # child processes need to start new connections

        if self.debug:
            logger.debug("[%s] has started", self.name)
        #            pr = cProfile.Profile()
        #            pr.enable()

        event_form: dict[str, str | int | bool] = {}
        event_form["message"] = "Started"
        event_form["schedule_start"] = "1990-01-01T00:00"  # need to provide it for some reason
        event_serializer = SchedulingEventLogSerializer(data=event_form, partial=True)

        if event_serializer.is_valid():
            event_serializer.save()

        if self.enable_timer:
            self.time_elapsed: timedelta = timedelta(minutes=0)

        # timer for overall operation
        exec_start: datetime = datetime.now(UTC)

        ### Get some work done ###

        # Prompt 16 §3: `time_interval_int`/`time_interval` are set in
        # `read_schedule_settings` now - every run passes through it, so the
        # interval has a single assignment point shared with the start-date
        # rounding and the duration rounding.

        # create time intervals to loop over
        self.create_intervals()

        # get resource information and process it
        self.process_resources()

        # get runsheet information and process it
        self.all_steps: pd.DataFrame

        if self.strict_prioritization:
            self._all_steps: pd.DataFrame

        self.process_runsheets()

        interval_index: int = 0
        self.selected_id_index: int = 0  # runsheet indexer that is used in case of strict prioritization

        # once a day, check if any remaining unscheduled steps
        check_unscheduled_day: date = self.intervals[0].date()

        # while shutdown function has not been called and intervals is not empty
        while not self.exit.is_set():  # loop over intervals with inner loop for all_steps
            # skip interval if outside business hours or selected weekdays
            if self.intervals_df["enabled"].iat[interval_index]:
                # process all steps in all_steps for present time interval
                self.process_step(interval_index)

            # stop loop if no more unscheduled steps; saves a lot of time with few steps and long schedule period
            # check once daily
            if check_unscheduled_day != self.intervals[interval_index].date():
                check_unscheduled_day = self.intervals[interval_index].date()

                # Prompt 16 §2.4: `time_remaining` is integer minutes now.
                has_time_remaining = self.all_steps["time_remaining"] > 0
                any_unscheduled_steps = len(self.all_steps[has_time_remaining])

                if not any_unscheduled_steps:
                    new_sheet_loaded = self.process_strict_prioritization()

                    if new_sheet_loaded:
                        interval_index = 0  # start interval loop again
                        continue

                    break

            # stop loop if all intervals are done
            interval_index += 1

            if interval_index >= len(self.intervals):
                if self.debug:
                    logger.debug("[%s] finished one interval loop", self.name)

                new_sheet_loaded = self.process_strict_prioritization()

                if new_sheet_loaded:
                    interval_index = 0  # start interval loop again
                    continue

                break

        if self.debug:
            logger.debug("[%s] finished scheduling; starting itemizing", self.name)

        if self.strict_prioritization:
            self.all_steps = self._all_steps.copy()

        # filter away unscheduled and executed steps
        with_correct_start = self.all_steps["start"] >= self.start_date
        with_correct_stop = self.all_steps["stop"] > self.all_steps["start"]
        # Prompt 16 §6.2: null-safe "not stopped" test. `operator_stop` is a
        # NOT NULL CharField today, so `.str.len()` never saw a NaN - but the
        # comparison form cannot silently mis-select if the dtype ever changes
        # (`.str.len() == 0` reads NaN as False, i.e. as *stopped*).
        not_executed_steps = self.all_steps["operator_stop"].isna() | (self.all_steps["operator_stop"] == "")
        self.all_steps = self.all_steps[with_correct_start & with_correct_stop & not_executed_steps]

        # prepare steps for conversion to schedule items
        tool_steps = self.all_steps.copy()
        tool_steps["object_type"] = 0
        tool_steps["object_id"] = tool_steps["tool_id"]
        tool_steps["start"] = tool_steps["start"].map(datetime.isoformat)
        tool_steps["stop"] = tool_steps["stop"].map(datetime.isoformat)
        tool_steps = tool_steps.drop(
            columns=[
                "process_category",
                "tool_needed",
                "operator_needed",
                "operator_id",
                "earliest_date",
                "duration",
                "time_remaining",
                "tool_id",
                "tree",
                "qualified_tools",
                "qualified_operators",
            ]
        )

        operator_steps = self.all_steps.copy()
        operator_steps["object_type"] = 1
        operator_steps["object_id"] = operator_steps["operator_id"]
        operator_steps["start"] = operator_steps["start"].map(datetime.isoformat)
        operator_steps["stop"] = operator_steps["stop"].map(datetime.isoformat)
        operator_steps = operator_steps.drop(
            columns=[
                "process_category",
                "tool_needed",
                "operator_needed",
                "earliest_date",
                "duration",
                "time_remaining",
                "tool_id",
                "operator_id",
                "tree",
                "qualified_tools",
                "qualified_operators",
            ]
        )

        wait_steps = self.all_steps.copy()
        wait_steps["object_type"] = 2
        wait_steps["object_id"] = False
        no_tool = wait_steps["tool_id"] == uuid.UUID(int=0)
        no_operator = wait_steps["operator_id"] == uuid.UUID(int=0)
        if len(wait_steps):  # throws error in mypy but no alternative available in pandas; get copy warning otherwise
            wait_steps.loc[no_tool & no_operator, "object_id"] = True
        wait_steps["start"] = wait_steps["start"].map(datetime.isoformat)
        wait_steps["stop"] = wait_steps["stop"].map(datetime.isoformat)
        wait_steps = wait_steps.drop(
            columns=[
                "process_category",
                "tool_needed",
                "operator_needed",
                "earliest_date",
                "duration",
                "time_remaining",
                "tool_id",
                "operator_id",
                "tree",
                "qualified_tools",
                "qualified_operators",
            ]
        )

        # convert steps to schedule items

        tool_items = []
        for tool_step in tool_steps.index:
            if self.exit.is_set():
                break

            single_row_dict = tool_steps.loc[tool_step].to_dict()

            if single_row_dict["object_id"] != uuid.UUID(int=0):
                tool_items.append(single_row_dict)

        operator_items = []
        for operator_step in operator_steps.index:
            if self.exit.is_set():
                break

            single_row_dict = operator_steps.loc[operator_step].to_dict()

            if single_row_dict["object_id"] != uuid.UUID(int=0):
                operator_items.append(single_row_dict)

        wait_items = []
        for wait_step in wait_steps.index:
            if self.exit.is_set():
                break

            single_row_dict = wait_steps.loc[wait_step].to_dict()

            if single_row_dict["object_id"]:
                wait_items.append(single_row_dict)

        # Prompt 16 §9: validate all three sets BEFORE anything is deleted or
        # written (an invalid set used to raise after the old items were
        # already gone, leaving the runsheets with no schedule at all), then
        # write with `bulk_create` instead of `serializer.save()`. The old
        # per-row save() went through `AbstractItem.save()`, which cost an
        # extra `ScheduleCreationSettings` SELECT+UPDATE per row (defect C26,
        # measured in prompt 15 §6: 2 of the 3 queries per row write); the
        # settings bump below replaces those with one statement. Validation is
        # unchanged - the same serializers, the same refusal on an invalid set.
        validated_tool_items = self._validated_item_rows(ToolItemSerializer, tool_items)
        validated_operator_items = self._validated_item_rows(ToolItemSerializer, operator_items)
        validated_wait_items = self._validated_item_rows(WaitItemSerializer, wait_items)

        # Prompt 16 §9 / defect C3: delete + writes + settings bump in one
        # transaction, so a failure part-way cannot leave the schedule
        # half-written and the UI endpoints reading the same tables cannot see
        # a partially written schedule. (Whether a run in progress is visible
        # at all while it writes is the staging/versioning question - reported,
        # not implemented here.)
        with transaction.atomic():
            # remove any pre-existing items of runsheets that were selected to be scheduled
            tool_items_query = ToolItem.objects.filter(user_booking=False).filter(
                step_id__header_id__in=self.selected_ids
            )
            tool_items_query.delete()
            wait_items_query = WaitItem.objects.filter(user_booking=False).filter(
                step_id__header_id__in=self.selected_ids
            )
            wait_items_query.delete()

            if validated_tool_items:
                ToolItem.objects.bulk_create([ToolItem(**row) for row in validated_tool_items])

            if validated_operator_items:
                ToolItem.objects.bulk_create([ToolItem(**row) for row in validated_operator_items])

            if validated_wait_items:
                WaitItem.objects.bulk_create([WaitItem(**row) for row in validated_wait_items])

            # Prompt 16 §9: the single `last_update` bump that used to ride
            # along inside every `AbstractItem.save()` (C26). `bulk_create`
            # bypasses `save()`, so the bump is one statement here instead.
            ScheduleCreationSettings.objects.filter(pk=1).update(last_update=datetime.now(UTC))

        ### Work is finished ###

        if self.debug:
            #            pr.disable()
            #            pr.print_stats(sort='cumtime')
            logger.debug("[%s] is finished", self.name)

        #        profiler.print_stats()

        if self.enable_timer:
            logger.debug("elapsed: %s", self.time_elapsed)

        event_form = {}
        # convert back to utc for event logger
        event_form["start_time"] = self.start_time.strftime("%H:%M")
        event_form["end_time"] = self.end_time.strftime("%H:%M")
        event_form["week_days"] = self.week_days
        event_form["schedule_duration"] = self.schedule_duration
        event_form["schedule_start_now"] = self.schedule_start_now
        event_form["schedule_start"] = self.schedule_start.strftime("%Y-%m-%dT%H:%M")
        event_form["strict_prioritization"] = self.strict_prioritization
        event_form["business_block"] = self.business_block
        # event_form['replace_existing'] = self.replace_existing # maybe add later to log

        time_elapsed_total = datetime.now(UTC) - exec_start
        event_form["run_time"] = f"{time_elapsed_total}"

        runsheets = json.dumps(self.all_steps["code"].unique().tolist())
        event_form["runsheets"] = runsheets

        event_serializer = SchedulingEventLogSerializer(data=event_form, partial=True)

        if event_serializer.is_valid():
            event_serializer.save()

    @staticmethod
    def _validated_item_rows(serializer_class, rows: list[dict]) -> list[dict]:
        """Validate schedule-item row dicts and return their validated data.

        Prompt 16 §9: this keeps the write-back's validation exactly as it was
        (the same serializer, `is_valid()` on the whole set, refusal with the
        serializer's errors on an invalid set - now wrapped in
        `ScheduleItemWriteError`, whose message is the same errors dict the
        old bare `Exception` carried); only the persistence changed, to
        `bulk_create` by the caller, because `serializer.save()` created one
        row at a time through `AbstractItem.save()` (defect C26).
        """
        if not rows:
            return []

        serializer = serializer_class(data=rows, many=True)

        if not serializer.is_valid():
            raise ScheduleItemWriteError(serializer.errors)

        return list(serializer.validated_data)

    # @typechecked
    def create_intervals(self) -> None:

        # create list with timestamps at regular intervals that are to be scheduled
        self.intervals: list[datetime] = []
        index: int = 0
        index_date: datetime = self.start_date
        index_duration: int = 0
        interval: datetime
        next_interval: datetime

        while not self.exit.is_set():  # while shutdown function has not been called
            interval = self.start_date + timedelta(minutes=self.time_interval_int * index)

            self.intervals.append(interval)

            index += 1
            next_interval = interval + timedelta(minutes=self.time_interval_int)

            # if we arrive on new day in next cycle
            if index_date.date() < next_interval.date():
                index_duration += 1

                if index_duration >= self.schedule_duration:
                    break

                index_date = next_interval

        if not len(self.intervals):
            raise NoTimeIntervalsError("No time intervals available for making a schedule!")

    # @typechecked
    def process_resources(self) -> None:

        # convert required resource data to pandas dataframes to get fixed content, avoiding additional queries
        # disallow use of any inactive resources

        # Prompt 16 §8: explicit `order_by` - an unordered queryset hands back
        # rows in whatever order the plan yields, and these frames fix the
        # column order of the load tables the hot loop indexes by position.
        tools_query = Tool.objects.filter(active=True).filter(object_type=0).order_by("id")
        # tool_serializer = ToolSerializer(tools_query, many=True)
        # tools: pd.core.frame.DataFrame = pd.DataFrame(list(tool_serializer.data))
        tools: pd.core.frame.DataFrame = pd.DataFrame(list(tools_query.values()))

        operators_query = Tool.objects.filter(active=True).filter(object_type=1).order_by("id")
        # operator_serializer = ToolSerializer(operators_query, many=True)
        # operators: pd.core.frame.DataFrame = pd.DataFrame(list(operator_serializer.data))
        operators: pd.core.frame.DataFrame = pd.DataFrame(list(operators_query.values()))

        # tools['id'] = tools['id'].map(lambda x: uuid.UUID(x))  #tools['id'].apply(lambda x: uuid.UUID(x)) # id not correctly loaded as uuid
        # operators['id'] = operators['id'].map(lambda x: uuid.UUID(x)) # id not correctly loaded as uuid

        qualifications_query = ToolQualification.objects.order_by("id")
        # qualification_serializer = ToolQualificationSerializer(qualifications_query, many=True)
        # qualifications: pd.core.frame.DataFrame = pd.DataFrame(list(qualification_serializer.data)) # both ids correctly loaded as uuid
        qualifications: pd.core.frame.DataFrame = pd.DataFrame(
            list(qualifications_query.values("category_id_id", "object_id_id", "object_id__object_type"))
        )  # both ids correctly loaded as uuid
        # Phase 7 (prompts/19 §3): `inplace=True` on DataFrame.rename is deprecated
        # (pandas PDEP-8, removed in a future release) and rebinds instead. These three
        # frames are freshly built on the line above and nothing else holds a reference
        # to them, so rebinding is identical here - and `self.qualifications` /
        # `self.categories` are assigned from these locals further down (lines ~1001),
        # which still receives the renamed frame either way.
        qualifications = qualifications.rename(
            columns={
                "category_id_id": "category_id",
                "object_id_id": "object_id",
                "object_id__object_type": "object_type",
            },
        )

        categories_query = ProcessCategory.objects.filter(active=True).order_by("id")
        # category_serializer = ProcessCategorySerializer(categories_query, many=True)
        # categories: pd.core.frame.DataFrame = pd.DataFrame(list(category_serializer.data)) # id not correctly loaded as uuid; parent_id is correctly loaded
        categories: pd.core.frame.DataFrame = pd.DataFrame(list(categories_query.values()))
        categories = categories.rename(columns={"parent_id_id": "parent_id"})

        # convert ids to uuid
        # categories['id'] = categories['id'].map(lambda x: uuid.UUID(x))

        # load items but filter out pre-existing schedule items for to-be-scheduled runsheets that are not user bookings
        # replace_existing is dealt with in the calling view or updater
        tool_query = ToolItem.objects.exclude(
            step_id__header_id__id__in=self.selected_ids, user_booking=False
        ).order_by("id")
        tool_items_serializer = ToolItemSchedulingSerializer(tool_query, many=True)
        wait_query = WaitItem.objects.exclude(
            step_id__header_id__id__in=self.selected_ids, user_booking=False
        ).order_by("id")
        wait_items_serializer = WaitItemSchedulingSerializer(wait_query, many=True)
        items: pd.core.frame.DataFrame = pd.DataFrame(
            list(chain(tool_items_serializer.data, wait_items_serializer.data))
        )
        # items: pd.core.frame.DataFrame = pd.DataFrame(list(chain(tool_query.values('object_id_id','block','object_id__object_type'),wait_query.values())))

        if len(items):
            # items['object_type'] = items['object_type'].fillna(items['object_id__object_type'])
            # items.drop(columns=['object_id__object_type'])
            items["object_type"] = items["object_type"].fillna(-1).astype(int)

            items = items.rename(columns={"object_id_id": "object_id"})

            # Prompt 16 §7.7: parse once and convert once, instead of a
            # per-row `datetime.fromtimestamp(x.timestamp(), ZoneInfo(...))`
            # lambda that constructed a ZoneInfo per row and read naive
            # timestamps as host-local. Real values arrive aware-UTC from the
            # serializer, so `utc=True` changes nothing for them (and
            # `tz_convert` is probed equal to the per-row conversion across a
            # DST boundary); the missing-value sentinel - a naive
            # `pd.Timestamp("19900101")`, i.e. host-local via `.timestamp()` -
            # is pinned to UTC here so the run does not depend on the host's
            # clock settings, and unparseable values coerce to the sentinel
            # instead of raising.
            sentinel = pd.Timestamp("1990-01-01", tz="UTC")
            frontend_zone = ZoneInfo(self.timezone_frontend)
            items["start"] = (
                pd.DatetimeIndex(pd.to_datetime(items["start"], format="mixed", errors="coerce", utc=True))
                .fillna(sentinel)
                .tz_convert(frontend_zone)
            )
            items["stop"] = (
                pd.DatetimeIndex(pd.to_datetime(items["stop"], format="mixed", errors="coerce", utc=True))
                .fillna(sentinel)
                .tz_convert(frontend_zone)
            )

        tool_ids: list[uuid.UUID] = []

        if len(tools):
            tool_ids = list(tools["id"])

        tool_load: pd.core.frame.DataFrame = pd.DataFrame(index=pd.DatetimeIndex(self.intervals), columns=tool_ids)
        tool_load = tool_load.fillna(0)  # loads work for tools

        tool_load_max: pd.core.frame.DataFrame = pd.DataFrame(index=pd.DatetimeIndex(self.intervals), columns=tool_ids)
        tool_load_max = tool_load_max.fillna(1)  # max load work for tools

        tool_lock: pd.core.frame.DataFrame = pd.DataFrame(columns=["lock"])  # lock on resource for ongoing steps
        tool_lock["index"] = tool_ids
        tool_lock["lock"] = -1  # lock with step_index; -1 is unlocked

        operator_ids: list[uuid.UUID] = []

        if len(operators):
            operator_ids = list(operators["id"])

        operator_load: pd.core.frame.DataFrame = pd.DataFrame(
            index=pd.DatetimeIndex(self.intervals), columns=operator_ids
        )
        operator_load = operator_load.fillna(0)  # loads work for operators

        operator_load_max: pd.core.frame.DataFrame = pd.DataFrame(
            index=pd.DatetimeIndex(self.intervals), columns=operator_ids
        )
        operator_load_max = operator_load_max.fillna(1)  # max load work for operators

        operator_lock: pd.core.frame.DataFrame = pd.DataFrame(columns=["lock"])  # lock on resource for ongoing steps
        operator_lock["index"] = operator_ids
        operator_lock["lock"] = -1  # lock with step_index; -1 is unlocked

        # process information about availability set within each resource
        tool_load_max = self.process_resource_availability(tools, tool_load_max)
        operator_load_max = self.process_resource_availability(operators, operator_load_max)

        # apply time restrictions from schedule settings to load_max
        # make dataframe with intervals and calculate which should be disabled
        intervals_df = pd.DataFrame(index=pd.DatetimeIndex(self.intervals))
        intervals_df["enabled"] = True
        # Prompt 16 §7.5: `index.day_of_week` is `datetime.isoweekday() - 1`
        # (Monday = 0 ... Sunday = 6; probed over all seven days, and
        # `dayofweek` is deprecated in pandas 3). That is the same bit order
        # `convert_weekdays` produces (`bin()` reversed, bit 0 = Monday) and
        # that `self.week_day_flags` is indexed by - pinned by
        # test_weekday_bit_order_matches_convert_weekdays.
        intervals_df["isoweekday"] = np.asarray(self.week_day_flags)[intervals_df.index.day_of_week]

        if self.business_block_enable:
            time_selection = intervals_df.between_time(self.start_time, self.end_time, inclusive="left")
            intervals_df.loc[~intervals_df.index.isin(time_selection.index), "enabled"] = False

        intervals_df["enabled"] = intervals_df["enabled"] & intervals_df["isoweekday"]

        # apply disabled intervals to load_max dataframes
        tool_load_max.loc[intervals_df["enabled"] == False] = 0  # noqa: E712  # element-wise/exact compare; truthiness form is wrong here
        operator_load_max.loc[intervals_df["enabled"] == False] = 0  # noqa: E712  # element-wise/exact compare; truthiness form is wrong here

        # Alter max load according to scheduled items
        object_type: int = 0
        object_id: uuid.UUID
        start: datetime
        end: datetime

        # Prompt 16 §7.6: the membership test used to rebuild
        # `list(tool_load_max.keys())` per item row; hoisted into sets once.
        tool_load_columns = set(tool_load_max.keys())
        operator_load_columns = set(operator_load_max.keys())

        for _i, row in items.iterrows():
            object_type = row["object_type"]
            object_id = row["object_id"]
            start = row["start"]
            end = row["stop"]

            if start >= end:  # sanity check
                continue

            if object_type == 0 and object_id in tool_load_columns:  # resource may not be active
                time_mask = (tool_load_max.index >= start) & (tool_load_max.index < end)
                tool_load_max.loc[time_mask, [object_id]] = 0

            if object_type == 1 and object_id in operator_load_columns:  # resource may not be active
                time_mask = (operator_load_max.index >= start) & (operator_load_max.index < end)
                operator_load_max.loc[time_mask, [object_id]] = 0

        # copy local variables to class global
        # drop index columns now that they are no longer needed
        #
        # Prompt 16 §2/§6: the `.to_numpy().copy()` is load-bearing - pandas 3
        # Copy-on-Write hands out **read-only** arrays from `to_numpy()` on
        # single-dtype frames (probed), and the mixin writes into these arrays
        # when it marks a resource load; without the copy every run dies with
        # `ValueError: assignment destination is read-only` at the first
        # scheduled interval.
        self.tool_load: pd.core.frame.DataFrame = tool_load
        self.tool_load_max: pd.core.frame.DataFrame = tool_load_max
        self.operator_load: pd.core.frame.DataFrame = operator_load
        self.operator_load_max: pd.core.frame.DataFrame = operator_load_max

        self.tool_load_np: npt.NDArray[np.bool_] = (
            self.tool_load.reset_index().drop(columns=["index"]).astype(bool).to_numpy().copy()
        )
        self.tool_load_max_np: npt.NDArray[np.bool_] = (
            self.tool_load_max.reset_index().drop(columns=["index"]).astype(bool).to_numpy().copy()
        )
        self.tool_ids: list[uuid.UUID] = tool_ids
        self.tool_ids_np: npt.NDArray[np.generic] = np.array(tool_ids)
        # Prompt 16 §2.1: position lookup for the hot loop (replaces
        # `self.tool_ids.index(tool_id)` per scheduled step), and the
        # membership test that lets a resource missing from the loaded table
        # fail one step instead of raising inside the run.
        self.tool_id_index: dict[uuid.UUID, int] = {
            resource_id: position for position, resource_id in enumerate(tool_ids)
        }

        self.operator_load_np: npt.NDArray[np.bool_] = (
            self.operator_load.reset_index().drop(columns=["index"]).astype(bool).to_numpy().copy()
        )
        self.operator_load_max_np: npt.NDArray[np.bool_] = (
            self.operator_load_max.reset_index().drop(columns=["index"]).astype(bool).to_numpy().copy()
        )
        self.operator_ids: list[uuid.UUID] = operator_ids
        self.operator_ids_np: npt.NDArray[np.generic] = np.array(operator_ids)
        self.operator_id_index: dict[uuid.UUID, int] = {
            resource_id: position for position, resource_id in enumerate(operator_ids)
        }

        self.tool_lock: npt.NDArray[np.int16] = tool_lock.to_numpy()
        self.operator_lock: npt.NDArray[np.int16] = operator_lock.to_numpy()

        self.intervals_df = intervals_df.drop(columns=["isoweekday"])

        self.categories: pd.core.frame.DataFrame = categories
        self.qualifications: pd.core.frame.DataFrame = qualifications
        # Prompt 16 §4.6: pre-filter the qualifications once per run instead of
        # filtering the whole frame on every `get_qualified_resources` call.
        self.qualifications_by_type: dict[int, pd.core.frame.DataFrame] = {
            object_type_value: qualifications[qualifications["object_type"] == object_type_value]
            for object_type_value in (0, 1)
        }

        # Prompt 16 §5 (defect C23): the deterministic ordering key for the
        # gated "previous_id" resource selection - (Tool.previous_id, name) per
        # resource id. Built always (cheap: one pass over the loaded rows); the
        # mixin only consults it when `deterministic_resource_order` is on.
        self.resource_order_maps: dict[int, dict[uuid.UUID, tuple[int, str]]] = {}
        for object_type_value, resources_frame in ((0, tools), (1, operators)):
            self.resource_order_maps[object_type_value] = (
                {row["id"]: (row["previous_id"], row["name"]) for _, row in resources_frame.iterrows()}
                if len(resources_frame)
                else {}
            )

    # @typechecked
    def process_resource_availability(
        self, resources: pd.core.frame.DataFrame, resource_load_max: pd.core.frame.DataFrame
    ) -> pd.core.frame.DataFrame:

        # Prompt 16 §7.1-7.3 restructure: `availability_set` and the per-pass
        # resource frames are bound before the branches that used to leave them
        # unbound (`availability_set` was assigned inside `if len(resources):`
        # and read outside it - one edit away from an `UnboundLocalError`), each
        # pass has its own local frame instead of reusing `relevant_resources`
        # across passes without a reset, and the manual
        # `while`/`index += 1`/`continue`/`break` loops are `for` loops that
        # still honour the exit flag.

        # apply weekday selection
        availability_set = resources["availability_set"] == True if len(resources) else None  # noqa: E712  # element-wise/exact compare; truthiness form is wrong here
        weekday_resources = resources[availability_set] if availability_set is not None else resources

        if len(resources) and len(weekday_resources):
            resource_load_max["index"] = resource_load_max.index
            # Prompt 16 §7.5: `day_of_week` == `isoweekday() - 1` for all seven
            # days (probed; `dayofweek` is deprecated in pandas 3), and bit 0
            # of `Tool.week_days` is Monday - the order `convert_weekdays` and
            # `self.week_day_flags` use (pinned by test_weekday_bit_order).
            resource_load_max["isoweekday"] = resource_load_max["index"].day_of_week
            resource_load_max = resource_load_max.drop(columns=["index"])

            for index in range(len(weekday_resources)):
                if self.exit.is_set():
                    break

                resource_id = weekday_resources["id"].iat[index]
                week_day_flags = weekday_resources["week_day_flags"].iat[index]

                week_day_list = []
                for i, x in enumerate(week_day_flags):
                    if x == "1":
                        week_day_list.append(i)

                selected_days = resource_load_max["isoweekday"].isin(week_day_list)
                resource_load_max.loc[~selected_days, resource_id] = 0

            resource_load_max = resource_load_max.drop(columns=["isoweekday"])

        # apply business hours selection
        if len(resources):
            invalid_start_end = resources["start_time"] == resources["end_time"]
            business_resources = resources[availability_set & ~invalid_start_end]
        else:
            business_resources = resources

        if not len(business_resources):
            return resource_load_max

        for index in range(len(business_resources)):
            if self.exit.is_set():
                break

            resource_id = business_resources["id"].iat[index]

            resource_start_time = business_resources["start_time"].iat[index]
            resource_end_time = business_resources["end_time"].iat[index]

            # Prompt 16 §7.4: a boolean mask over the interval index instead
            # of `between_time(...)` + `index.isin(...)` per resource.
            # `inclusive="left"` means start included, end excluded, and
            # pandas' `between_time` wraps midnight when start > end (probed);
            # `_business_hours_mask` matches both, in O(intervals).
            keep = self._business_hours_mask(resource_load_max.index, resource_start_time, resource_end_time)
            resource_load_max.loc[~keep, resource_id] = 0

        return resource_load_max

    @staticmethod
    def _business_hours_mask(index: pd.DatetimeIndex, start_time: time, end_time: time) -> npt.NDArray[np.bool_]:
        """Which timestamps of `index` fall inside the daily window [start, end).

        Prompt 16 §7.4. Matches `DatetimeIndex.between_time(start, end,
        inclusive="left")`, including its midnight wrap when `start > end`
        (probed on pandas 3.1.2: 22:00 -> 06:00 selects 22:00, 23:30 and
        01:00, and excludes 06:00 itself).
        """
        start_delta = pd.Timedelta(
            hours=start_time.hour,
            minutes=start_time.minute,
            seconds=start_time.second,
            microseconds=start_time.microsecond,
        )
        end_delta = pd.Timedelta(
            hours=end_time.hour, minutes=end_time.minute, seconds=end_time.second, microseconds=end_time.microsecond
        )
        time_of_day = index - index.normalize()
        if start_delta <= end_delta:
            return (time_of_day >= start_delta) & (time_of_day < end_delta)
        return (time_of_day >= start_delta) | (time_of_day < end_delta)

    # @typechecked
    def process_runsheets(self) -> None:

        # django queries for runsheets
        headers_query_orig = (
            Header.objects.filter(id__in=self.selected_ids)
            .all()
            .values("id", "name", "prefix", "code", "priority", "earliest_date", "state")
        )
        # Prompt 16 (prompt 15 §6 findings): explicit `columns` so a selection
        # that matches nothing - every header deleted between the request and
        # this run - yields an empty frame WITH the columns. The bare
        # `pd.DataFrame([])` had no columns, and the first access
        # (`groups_query['header_id']` below, or `headers_query['id']`) raised
        # `KeyError` and killed the whole run.
        headers_query = pd.DataFrame(
            list(headers_query_orig), columns=["id", "name", "prefix", "code", "priority", "earliest_date", "state"]
        )  # id correctly loaded as uuid

        groups_query_orig = Group.objects.filter(header_id__in=self.selected_ids).all().values("header_id", "size")
        groups_query = pd.DataFrame(list(groups_query_orig), columns=["header_id", "size"])

        # get steps ordered by previous_id; runsheets will be mashed together but when filtering on header_id it will
        # give each runsheet in the correct step order
        steps_query_orig = (
            Step.objects.filter(header_id__in=self.selected_ids)
            .order_by("previous_id")
            .all()
            .values(
                "id",
                "header_id",
                "previous_id",
                "process_category",
                "tool",
                "tool_needed",
                "operator",
                "operator_needed",
                "groups",
                "selection_method",
                "selected_groups",
                "time_fixed",
                "time_per_batch",
                "batch_size",
                "same_day_needed",
                "operator_stop",
                "start",
                "stop",
                "dependency",
                "dependency_needed",
                "time",
                "time_delta",
                "time_delta_sign",
                "chain",
                "chain_needed",
            )
        )
        steps_query = pd.DataFrame(
            list(steps_query_orig),
            columns=[
                "id",
                "header_id",
                "previous_id",
                "process_category",
                "tool",
                "tool_needed",
                "operator",
                "operator_needed",
                "groups",
                "selection_method",
                "selected_groups",
                "time_fixed",
                "time_per_batch",
                "batch_size",
                "same_day_needed",
                "operator_stop",
                "start",
                "stop",
                "dependency",
                "dependency_needed",
                "time",
                "time_delta",
                "time_delta_sign",
                "chain",
                "chain_needed",
            ],
        )

        steps_query = steps_query.rename(columns={"id": "step_id"})

        # create dataframe with all steps from all selected_ids in the same order as the selection
        # also calculate duration and resource requirement
        all_steps = pd.DataFrame()
        index: int = 0
        selected_id: uuid.UUID = uuid.UUID(int=0)

        while not self.exit.is_set() and len(self.selected_ids):  # while shutdown function has not been called
            selected_id = self.selected_ids[index]

            # get header and groups and steps associated with header
            headers_match = headers_query["id"] == selected_id
            header = headers_query[headers_match].reset_index(drop=True)
            header = header.drop(columns=["id"])

            if header["state"].iat[0] != HeaderState.ACTIVE:  # do not add inactive runsheets
                index += 1

                if index >= len(self.selected_ids):
                    break
                continue

            groups_match = groups_query["header_id"] == selected_id
            groups = groups_query[groups_match].reset_index(drop=True)
            groups = groups.drop(columns=["header_id"])

            steps_match = steps_query["header_id"] == selected_id
            steps = steps_query[steps_match].reset_index(drop=True)

            if header.empty or steps.empty:  # allow groups.empty for waiting steps
                index += 1

                if index >= len(self.selected_ids):
                    break
                continue
            # check and simplify need for resources and dependency
            # Prompt 16 §6.4: normalise the four capability/need pairs to
            # concrete booleans. The columns are NOT NULL at the schema level
            # and pandas' object-dtype `&` already reads a stray None as False
            # (probed), so no fixture row needed the normalisation - but an
            # explicit one keeps the truth table independent of dtype
            # inference (defect C8's class).
            for capability, need in (
                ("tool", "tool_needed"),
                ("operator", "operator_needed"),
                ("dependency", "dependency_needed"),
                ("chain", "chain_needed"),
            ):
                steps[need] = steps[capability].fillna(False).astype(bool) & steps[need].fillna(False).astype(bool)
            steps = steps.drop(columns=["tool", "operator", "dependency", "chain"])

            # copy header information to each step
            # Prompt 16 §6.6: `steps.join(header)` did NOT broadcast - it
            # aligns on the index, so every row but the first got NaN for the
            # header columns (probed), and the `.values[:] =` writes that
            # papered over it are read-only under pandas 3 Copy-on-Write for
            # the NaN-padded columns (also probed - `ValueError: assignment
            # destination is read-only`). `header` is exactly one row here:
            # `id` is the primary key (at most one match) and the emptiness
            # check above passed. Assign the single row's values explicitly.
            no_steps = len(steps)
            if len(header) != 1:
                raise SchedulerInitializationError(
                    f"expected exactly one header row for {selected_id}, got {len(header)}"
                )
            header_row = header.iloc[0]
            for column in ("prefix", "code", "name", "priority", "earliest_date", "state"):
                steps[column] = header_row[column]
            steps["code"] = steps["code"].astype("int")

            # re-arrange groups dataframe to have same format as steps dataframe
            no_groups = len(groups)
            groups = groups.T.reset_index()
            groups = groups.drop(columns=["index"])

            # Prompt 16 §6.7: `pd.concat([groups]*len(steps))` allocated a list
            # of n frames and concatenated them; np.tile builds the identical
            # block in one allocation (probed equal). The memory is the same
            # O(steps x groups) either way - that is what sum(axis=1) below
            # needs anyway; the win is avoiding the concat machinery, which at
            # 500 steps x 64 groups was the largest allocation of the run.
            if no_steps > 0:
                groups = pd.DataFrame(np.tile(groups.to_numpy(), (no_steps, 1)), columns=list(groups.columns))

            ### calculate sample batch size and drop columns afterwards ###

            # deal with group selectors 0 to 3

            # row selectors
            withoutgroupselection = steps["groups"] == False  # noqa: E712  # element-wise/exact compare; truthiness form is wrong here
            method_none = steps["selection_method"] == 0
            method_odd = steps["selection_method"] == 2
            method_even = steps["selection_method"] == 3

            groups.iloc[groups[withoutgroupselection].index, :] = 0  # all groups
            groups.iloc[groups[method_none].index, :] = 0  # all groups
            groups.iloc[groups[method_odd].index, ::2] = 0  # set even groups to zero for odd_method
            groups.iloc[groups[method_even].index, 1::2] = 0  # set odd groups to zero for even_method

            # deal with group selectors 4 and 5 - and ask every other method for its
            # flags too, so that this scheduler and `runsheets` share one implementation
            # (prompt 14 §5, defect C28).
            #
            # The rules live in `runsheets/group_selection.py`, which
            # `GroupsWorker` - the stop path that freezes `Step.stop_groups` -
            # calls as well; the two had drifted apart on methods 0, 2 and 3.
            # Prompt 16 §6.8 swapped the per-step Python loop for
            # `select_group_flags_batch`, the vectorised twin of the scalar
            # `select_group_flags` (parity-pinned in
            # tests/test_scheduling_worker.py). The ndarray mask form matters:
            # `groups[~flags_df] = 0` with a *DataFrame* mask is a silent
            # no-op under pandas 3 Copy-on-Write (probed), which is how
            # methods 4/5 lost their bitmask entirely on this pandas.
            flags = select_group_flags_batch(steps["selection_method"], steps["selected_groups"], no_groups)
            groups[~flags] = 0
            # add column 'amount', copy data from groups and drop obsolete columns
            steps["amount"] = groups.sum(axis=1)

            ### calculate step duration and drop columns afterwards ###

            # add column duration and set to zero by default (meaning infinite)
            steps["duration"] = timedelta(minutes=0)
            # Prompt 10 §4 (defect C9's defensive half, to be coordinated with prompt 17):
            # `amount / 0` is `inf` and not `NaN`, so the `fillna(0)` on the next line never
            # catches a `batch_size = 0` row, and the step duration becomes nonsense
            # without a trace. `MinValueValidator(1)` in `resources/models.py` stops such
            # a row at write time and `resources/migrations/0002_integrity_repairs.py`
            # repairs the stored ones; a value that still cannot divide is read as 1 here.
            # Prompt 16 §6.1: verified in place - the guard covers the `inf` case the
            # fillna cannot catch, and `batch_size` NULL (the "no batching" marker) reads
            # as 1 because `NaN >= 1` is False.
            steps["batch_size"] = steps["batch_size"].where(steps["batch_size"] >= 1, other=1)
            steps["no_batches"] = steps["amount"] / steps["batch_size"]  # can be NaN
            steps["no_batches"] = steps["no_batches"].fillna(0)  # replace NaN for 0
            steps["no_batches"] = steps["no_batches"].map(np.ceil)  # apply ceil

            # convert booleans to +1/-1 or 0/1
            # Prompt 16 §6.5 + prompt 15 §6: `.replace({...}, inplace=True)` on a
            # column is a silent no-op under pandas 3 Copy-on-Write (probed -
            # ChainedAssignmentError), which left `time_delta_sign` a bool column
            # and the duration arithmetic below a `TypeError` (`Cannot multiply
            # 'timedelta64[us]' by bool`). Reassign, and cast to int explicitly:
            # dict-key replacement on a bool column yields object dtype (probed),
            # and the multiplication needs ints. (Prompt 16 §6.9: selection_method
            # 4's `range(first, last)` is NOT an off-by-one - the scalar function
            # unions it with the bitmask, which makes the span inclusive of both
            # ends; both old copies agreed, so neither is changed.)
            steps["time_delta_sign"] = steps["time_delta_sign"].map({True: 1, False: -1}).astype(int)
            steps["time"] = steps["time"].map({False: 0, True: 1}).astype(int)

            steps["duration"] = (
                steps["time_fixed"]
                + (steps["time_per_batch"] * steps["no_batches"])
                + (steps["time"] * (steps["time_delta_sign"] * steps["time_delta"]))
            )

            # set duration to zero if duration lower than zero
            withlowerthanzero = steps["duration"] < timedelta(minutes=0)
            steps.loc[steps[withlowerthanzero].index, "duration"] = timedelta(minutes=0)

            # set duration to zero if groups selection enabled but no samples selected
            withgroupselection = (steps["groups"] == True) & (steps["amount"] == 0)  # noqa: E712  # element-wise/exact compare; truthiness form is wrong here
            steps.loc[steps[withgroupselection].index, "duration"] = timedelta(minutes=0)

            steps = steps.drop(
                columns=[
                    "time_fixed",
                    "time_per_batch",
                    "batch_size",
                    "time",
                    "time_delta",
                    "time_delta_sign",
                    "no_batches",
                    "groups",
                    "selection_method",
                    "selected_groups",
                ]
            )

            # add steps from single runsheet to overall collection
            all_steps = pd.concat([all_steps, steps], ignore_index=True)

            # stop loop if all selected_ids are done
            index += 1
            if index >= len(self.selected_ids):
                break

        # exit if no steps to plan in
        # does not need to be an error so do not throw an exception
        if not len(all_steps):
            raise NoStepsToScheduleError("No steps available for scheduling!")

        # set end date of incompleted steps with duration of zero to far into the future
        # disables scheduling of subsequent steps
        # Prompt 16 §6.2/§6.3: null-safe "not stopped" test (the `.str.len()`
        # on a column whose dtype depends on what the DB returned is exactly
        # the kind that silently mis-selects - CharField is NOT NULL today, so
        # the comparison form is the durable one), and ONE combined mask instead
        # of a subset frame's index being applied back to the full frame (which
        # only works while the indices happen to align).
        not_stopped_selector = all_steps["operator_stop"].isna() | (all_steps["operator_stop"] == "")
        zero_duration_steps_selector = all_steps["duration"] == timedelta(minutes=0)

        far_away_date = self.start_date + timedelta(days=365)
        far_away_date = far_away_date.replace(tzinfo=UTC)
        all_steps.loc[zero_duration_steps_selector & not_stopped_selector, "stop"] = far_away_date

        # set duration of stopped steps to zero, so they will be ignored
        stopped_steps_selector = ~not_stopped_selector
        all_steps.loc[stopped_steps_selector, "duration"] = timedelta(minutes=0)
        # round up to the configured scheduling interval
        # (Prompt 16 §3 / defect C24: the rounding used to be hard-coded to
        # '15 min' while the interval lives in `SCHEDULE_INTERVAL_MINUTES` -
        # they match today (the interval is not user-configurable), but a
        # future interval change would otherwise silently produce schedules
        # that do not tile the grid.)
        all_steps["duration"] = all_steps["duration"].dt.ceil(f"{SCHEDULE_INTERVAL_MINUTES} min")

        # Prompt 16 §2.4: integer minutes from here on. Dividing timedeltas
        # yields a float, and np.ceil on a ratio that should be exactly 4.0 but
        # computes as 4.0000000011 yields 5 (probed with a microsecond-long
        # duration). Durations are exact multiples of the interval after the
        # ceil above, so the conversion is lossless; all hot-loop arithmetic
        # (`time_remaining`, interval counts) is now integer. Fixture steps
        # whose interval count changed: 0 of 5 (all durations were exact
        # multiples already - the drift is latent, not live).
        all_steps["duration"] = (all_steps["duration"] / timedelta(minutes=1)).astype("int64")

        # keeps track of how much is already scheduled
        all_steps["time_remaining"] = all_steps["duration"]

        all_steps["tool_id"] = uuid.UUID(int=0)  # ID of assigned resource
        all_steps["operator_id"] = uuid.UUID(int=0)  # ID of assigned resource

        # get positions in category tree based on process_category and insert into all_steps
        # Prompt 16 §4.3: a step whose `process_category` names a missing or
        # renamed category used to get an empty tree silently - no qualified
        # tools, no qualified operators, and the scheduler just never schedules
        # it. The walk now runs per step so the warning can name the step, and
        # every problem is recorded in SchedulingEventLog as well.
        trees: list[list[uuid.UUID]] = []
        category_problems: list[str] = []
        for step_id_value, category_name in zip(all_steps["step_id"], all_steps["process_category"], strict=False):
            trees.append(self.get_category_tree(category_name, step_id=step_id_value, problems=category_problems))
        all_steps["tree"] = trees
        self.log_category_problems(category_problems)

        # get all qualified resources for each category tree
        # Prompt 16 §4.6: get_qualified_resources deduplicates now (a resource
        # qualified on both a category and its parent used to appear once per
        # qualification). With the default uuid_sorted selection the duplicate
        # did not change the choice (np.intersect1d de-duplicates its output),
        # but the previous_id order would have repeated the same tool.
        all_steps["qualified_tools"] = all_steps["tree"].apply(lambda x: self.get_qualified_resources(x, 0))
        all_steps["qualified_operators"] = all_steps["tree"].apply(lambda x: self.get_qualified_resources(x, 1))

        # remove inactive resources
        # (Prompt 16 §7.6-class: `list(self.tool_load.keys())` was rebuilt per
        # step row; hoisted into sets once.)
        tool_columns = set(self.tool_load.keys())
        operator_columns = set(self.operator_load.keys())
        all_steps["qualified_tools"] = all_steps["qualified_tools"].map(lambda x: [a for a in x if a in tool_columns])
        all_steps["qualified_operators"] = all_steps["qualified_operators"].map(
            lambda x: [a for a in x if a in operator_columns]
        )

        # Prompt 16 §5 (defect C23): under the gated "previous_id" order, sort
        # each qualified list by (Tool.previous_id, name) so the mixin's
        # first-available pick is stable and explainable. Under the default
        # "uuid_sorted" the lists keep their qualification order and the mixin
        # keeps today's np.intersect1d choice.
        if self.deterministic_resource_order:
            all_steps["qualified_tools"] = all_steps["qualified_tools"].map(lambda x: self.order_resources(x, 0))
            all_steps["qualified_operators"] = all_steps["qualified_operators"].map(
                lambda x: self.order_resources(x, 1)
            )

        # add column for temporary blocking
        all_steps["block"] = False

        # with strict prioritization, first only run first runsheet
        if self.strict_prioritization:
            _all_steps = all_steps.copy()  # make copy of all_steps

            if len(all_steps):
                select_first_runsheet = all_steps["header_id"] == self.selected_ids[0]
                all_steps = all_steps[select_first_runsheet]  # keep only first runsheet
                deselect_first_runsheet = _all_steps["header_id"] != self.selected_ids[0]
                _all_steps = _all_steps[deselect_first_runsheet]  # remove first runsheet from copy

        if self.strict_prioritization:
            self._all_steps = _all_steps

        # Prompt 16 §1: binds all_steps + the numpy mirror + the column map in
        # one place, so `self.col` can never outlive the frame it describes.
        self._load_steps_frame(all_steps)

    # @typechecked
    def process_strict_prioritization(self) -> bool:

        if self.strict_prioritization:
            self.selected_id_index += 1

            if self.selected_id_index < len(self.selected_ids):
                self._all_steps = pd.concat(
                    [self._all_steps, self.all_steps], ignore_index=True
                )  # copy newly made steps
                select_next_runsheet = self._all_steps["header_id"] == self.selected_ids[self.selected_id_index]
                # Prompt 16 §1: `_load_steps_frame` rebuilds the numpy mirror
                # and the column map together, so the hot loop can never read a
                # stale `self.col` against a freshly swapped frame.
                self._load_steps_frame(self._all_steps[select_next_runsheet])  # keep only next runsheet
                deselect_next_runsheet = self._all_steps["header_id"] != self.selected_ids[self.selected_id_index]
                self._all_steps = self._all_steps[deselect_next_runsheet]  # remove next runsheet from copy
                return True
            self._all_steps = pd.concat([self._all_steps, self.all_steps], ignore_index=True)  # copy newly made steps
            return False

        return False

    def _load_steps_frame(self, frame: pd.DataFrame) -> None:
        """Bind `self.all_steps` with its numpy mirror and column-position map.

        Prompt 16 §1: the hot loop used to call `self.step_columns.index('...')`
        ~15 times per step per interval - each one an O(columns) scan. The map
        is built once per frame swap; every hot-loop lookup reads `self.col[...]`
        instead. `step_columns` stays bound for reporting and any external
        reader; the mixin reads the map.
        """
        self.all_steps = frame
        self.all_steps_np = frame.to_numpy()
        self.step_columns: list[str] = list(frame.columns)
        self.col: dict[str, int] = {name: position for position, name in enumerate(frame.columns)}

    # get list of category parents, if present
    # @typechecked
    def get_category_tree(
        self, category_name: str, step_id: uuid.UUID | None = None, problems: list[str] | None = None
    ) -> list[uuid.UUID]:
        """The category `category_name` plus every ancestor, nearest first.

        Prompt 16 §4 rewrite, each item with its reason:

        * no per-step `self.categories.copy()` - the function only reads, and
          `process_runsheets` used to copy the whole frame once per step;
        * a name matching more than one row resolves deterministically to the
          lowest id with a warning, instead of `.item()` raising `ValueError`
          and killing the whole run;
        * an unknown category is logged naming the step and the category, and
          the caller records it in `SchedulingEventLog` - the old silent `[]`
          made a step unschedulable with no diagnostic at all;
        * the `index >= 100` sanity check is replaced by an explicit `seen`
          set: a cycle is detected on the first revisit and logged;
        * `parent_id` nulls are normalised explicitly - the column can hold
          NaN (pandas widens it), and `if parent_id:` is True for NaN;
        * a parent missing from the active-category frame (an inactive parent -
          the frame is filtered on `active=True`) ends the walk with a warning
          instead of `.item()` raising on an empty selection.
        """
        tree: list[uuid.UUID] = []
        df = self.categories  # read-only; the old code copied the whole frame per step

        def note(message: str) -> None:
            where = f"step {step_id}" if step_id is not None else "category"
            full = f"{where}: {message}"
            logger.warning("%s", full)
            if problems is not None:
                problems.append(full)

        # find id of category that was defined in the step
        category_search_result = df.loc[df["name"] == category_name, "id"]

        if not len(category_search_result):
            note(
                f"process_category {category_name!r} does not name an active category; "
                "the step will have no qualified resources"
            )
            return tree

        if len(category_search_result) > 1:
            ids = sorted(category_search_result)
            note(
                f"process_category {category_name!r} matches {len(ids)} categories; resolving to the lowest id {ids[0]}"
            )
            category_id = ids[0]
        else:
            category_id = category_search_result.iloc[0]

        tree.append(category_id)

        seen: set = {category_id}
        while not self.exit.is_set():
            # value of parent_id for current category_id
            parent_rows = df.loc[df["id"] == category_id, "parent_id"]
            if not len(parent_rows):
                # The category itself is missing from the (active-only) frame -
                # its parent chain cannot be walked. Old code: `.item()` on an
                # empty selection raised ValueError and killed the run.
                note(f"category {category_id} is not in the active-category frame; stopping the tree walk here")
                break

            parent_id = parent_rows.iloc[0]

            # Prompt 16 §4.5: normalise nulls - NaN is truthy, None is not,
            # and the frame can hold either.
            if parent_id is None or (isinstance(parent_id, float) and np.isnan(parent_id)):
                break

            if parent_id in seen:
                note(f"category tree cycle at {parent_id}; stopping the walk")
                break

            tree.append(parent_id)
            seen.add(parent_id)
            category_id = parent_id

        return tree

    def log_category_problems(self, problems: list[str]) -> None:
        """Record the category-tree warnings in SchedulingEventLog (prompt 16 §4.3).

        One row for the whole run, capped at the model's 1024-character message
        limit; the per-occurrence warnings already went to the logger. Uses the
        same serializer as every other event-log write, so the log-trimming
        behaviour is unchanged.
        """
        if not problems:
            return

        message = "; ".join(problems)
        if len(message) > 980:
            message = message[:977] + "..."

        try:
            event_form: dict[str, str] = {}
            event_form["message"] = "Scheduling categories: " + message
            event_form["schedule_start"] = "1990-01-01T00:00"  # need to provide it for some reason
            event_serializer = SchedulingEventLogSerializer(data=event_form, partial=True)

            if event_serializer.is_valid():
                event_serializer.save()
        except Exception:
            logger.exception("could not record category problems in SchedulingEventLog")

    def order_resources(self, resources: list[uuid.UUID], object_type: int) -> list[uuid.UUID]:
        """Deterministic (previous_id, name) ordering for the gated selection.

        Prompt 16 §5 (defect C23). Only called when
        `settings.SCHEDULER_RESOURCE_ORDER == "previous_id"`; the default keeps
        today's np.intersect1d (lexicographically smallest UUID) choice.
        """
        order_map = self.resource_order_maps.get(object_type, {})
        return sorted(resources, key=lambda resource: order_map.get(resource, (2**31, "")))

    # get list of resources qualified for elements in category tree
    # @typechecked
    def get_qualified_resources(self, tree: list[uuid.UUID], object_type: int) -> list[uuid.UUID]:

        qualified: list[uuid.UUID] = []

        # Prompt 16 §4.6: the per-object_type filter is precomputed once per
        # run in `process_resources` instead of filtering the whole frame on
        # every call, and the result is deduplicated preserving order - a
        # resource qualified on both a category and its parent used to appear
        # once per qualification (C31's constraint now prevents duplicate rows,
        # but the same tree can legitimately reach one resource through two
        # branches, and the previous_id order would then repeat the tool).
        qualifications_by_type = self.qualifications_by_type
        df = qualifications_by_type.get(object_type)

        if df is None or not len(df):
            return qualified

        seen: set[uuid.UUID] = set()

        for branch in tree:
            if self.exit.is_set():
                break

            # get id of resource with requested qualification
            qualified_items = df.loc[df["category_id"] == branch, "object_id"]

            if not qualified_items.empty:  # if items present, add to list
                for resource in qualified_items.tolist():
                    if resource not in seen:
                        seen.add(resource)
                        qualified.append(resource)

        return qualified

    # @typechecked
    def convert_weekdays(self, week_days: int) -> str:

        # Prompt 10 §4: `Tool.week_days` is nullable and **NULL means "no weekday
        # restriction"** - the reading prompt 10 chose (`week_days = 0` would mean "no
        # day selected", i.e. never available, and the serializer now refuses that value).
        # `bin(None)` raised `TypeError` and killed the whole scheduling run; a nullable
        # column reaches pandas as `NaN`/`None`, so the missing mask is mapped to the
        # all-days mask (`0b1111111`, bit 0 = Monday) instead of failing.
        # `int()` covers the same shape a float column produces (pandas widens a column
        # holding `NaN` to float, and `bin(3.0)` is a `TypeError` too).
        if week_days is None or (isinstance(week_days, float) and np.isnan(week_days)):
            week_days = 0b1111111

        binary_list = bin(int(week_days))
        return binary_list[-1:1:-1]
