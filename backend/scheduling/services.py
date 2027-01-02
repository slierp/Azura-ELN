# B6 fix (prompts/02-phase-1-settings.md SS6.1): the module-level `import django` +
# `django.setup()` that used to sit here are gone - they ran at import time and break
# under WSGI/ASGI/management commands. `django.db` must stay imported because
# run_update() calls django.db.connections.close_all(); the app-registry bootstrap moved
# into run(), where it is a no-op under `fork`. `UpdateProcess` inherits
# `WorkerProcess.start()` (utils.py), which pins `fork` - Python 3.14's `forkserver`
# default cannot even re-import this module in a child, because the model imports above
# need a registry that a cold child does not have yet (shared/mp_start.py,
# docs/oncall.md §4.7).
import django.db
from django.apps import apps
from django.db import transaction

# Prompt 17 §7: the debug/error prints of this module went to `print()`; they
# go to the same logger the worker and the lock use ("azura.scheduling"), so a
# deployment collecting logs sees one stream for the whole scheduler.
import logging

# from typeguard import typechecked

"""
import cython as ct

if ct.compiled:
    from cython.cimports import numpy as np
    from cython.cimports.cpython.datetime import datetime
"""

import multiprocessing as mp
from runsheets.models import Step, Header
from scheduling.exceptions import SchedulerInitializationError
from scheduling.models import ToolItem, WaitItem, SchedulingPriorityItem
from scheduling.serializers import SchedulingEventLogSerializer

# Prompt 17 §3: the update path holds the scheduler lock for its whole run -
# the same lock `run_scheduling` takes for a create run, so the two cannot
# interleave anywhere in the deployment (the lock module imports only
# django/psycopg, so there is no cycle).
from scheduling.locks import release_scheduler_lock, try_acquire_scheduler_lock

# Prompt 16 §3: the scheduling interval has one named constant (utils.py); the
# update path's rounding must not drift from the worker's.
from scheduling.utils import SCHEDULE_INTERVAL_MINUTES, WorkerProcess

logger = logging.getLogger("azura.scheduling")

from datetime import datetime, timedelta, UTC

import numpy as np
import numpy.typing as npt

import pandas as pd
# pd.set_option('use_inf_as_na', True)

from itertools import chain
import uuid


# inherit WorkerProcess so scheduling method can be re-used as parent method
class UpdateProcess(WorkerProcess):
    # try to save some memory
    # Prompt 17: `include_ongoing` is read from the update form (§6) and
    # `_scheduler_lock` is the advisory-lock connection `run()` holds for the
    # whole update (§3); `run_scheduling` reuses it instead of re-acquiring.
    __slots__ = (
        "_scheduler_lock",
        "clear_all",
        "clear_old",
        "debug",
        "enable_timer",
        "exit",
        "include_ongoing",
        "name",
        "update_date",
        "update_now",
    )

    def __init__(self, args=()):
        mp.Process.__init__(self)
        self.exit: mp.synchronize.Event = mp.Event()

        self.name: str = "UpdateProcess"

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
        # typechecked(self.read_update_args(args))
        self.read_update_args(args)

    def read_update_args(self, args) -> None:

        self.update_now: bool = args["update_now"]

        if not self.update_now:
            self.update_date: datetime = args["update_date"]
            self.update_date = self.update_date.replace(tzinfo=UTC)

        self.clear_all: bool = args["clear_all"]
        self.clear_old: bool = args["clear_old"]
        # Prompt 17 §6: `include_ongoing` was collected by both callers (the
        # mule's form and `update-schedule`) and then ignored - the TODO in
        # `run_update` below. It is read here now and decides whether a sheet
        # whose last step has already started but not stopped may be rescheduled.
        # `.get` keeps the flag optional: a form that predates the field (or a
        # hand-built one in a test) still works, and the model default is False.
        self.include_ongoing: bool = args.get("include_ongoing", False)

    def run(self) -> None:  # special function called after start()

        if not apps.ready:  # no-op under `fork` (inherited start() keeps us on it)
            django.setup()

        # Prompt 17 §3: hold the scheduler lock for the whole update - not just
        # the write-back inside `run_scheduling()`. The update path deletes old
        # items (`clear_old`/`clear_all`), recomputes every selected sheet and
        # writes the new schedule back; a create-schedule starting in the middle
        # of that would interleave with the deletes and the write-back.
        # `run_scheduling` reuses this lock (utils.py §3); a second run anywhere
        # in the deployment fails fast, logs why, and returns - the same shape
        # as the worker's lock-skipped run.
        lock_connection = try_acquire_scheduler_lock()

        if lock_connection is None:
            self.log_run_skipped_by_lock()
            return

        self._scheduler_lock = lock_connection

        try:
            if self.debug:  # send error messages to console
                self.run_update()
                return

            try:  # semd error messages to SchedulingEventLogSerializer
                self.run_update()
            except Exception as error_message:
                event_form = {}
                event_form["message"] = "Error: " + str(error_message)
                event_form["schedule_start"] = "1990-01-01T00:00"  # need to provide it for some reason
                event_serializer = SchedulingEventLogSerializer(data=event_form, partial=True)

                if event_serializer.is_valid():
                    event_serializer.save()
                else:
                    logger.error("event log serializer rejected the error report: %s", event_serializer.errors)
        finally:
            self._scheduler_lock = None
            release_scheduler_lock(lock_connection)

    # @typechecked
    def run_update(self) -> None:

        django.db.connections.close_all()  # child processes need to start new connections

        # check for proper initialization
        if not hasattr(self, "timezone_frontend") or not hasattr(self, "update_now"):
            raise SchedulerInitializationError("Schedule update initialization error!")

        if self.debug:
            logger.debug("[%s] has started", self.name)

        ### Get some work done ###

        # calculate update date; round up to the nearest interval
        # (Prompt 16 §3: the single named constant from scheduling/utils.py,
        # not a second literal that could drift from the worker's grid.)
        time_interval_int: int = SCHEDULE_INTERVAL_MINUTES  # minutes
        time_interval: timedelta = timedelta(minutes=time_interval_int)
        utcnow: datetime = datetime.now(UTC)  # ensure that both utcnow instances in next line are exactly equal
        utcnow = utcnow.replace(tzinfo=UTC)  # make intervals timezone aware
        minimal: datetime = datetime.min  # earliest possible datetime
        minimal = minimal.replace(tzinfo=UTC)

        if self.update_now:
            self.update_date = utcnow + ((minimal - utcnow) % time_interval)
        else:
            self.update_date = self.update_date + ((minimal - self.update_date) % time_interval)

        # get scheduled items
        tool_query = (
            ToolItem.objects.filter(user_booking=False)
            .order_by("start")
            .all()
            .values("step_id__header_id__id", "step_id__previous_id", "start", "stop")
        )
        wait_query = (
            WaitItem.objects.filter(user_booking=False)
            .order_by("start")
            .all()
            .values("step_id__header_id__id", "step_id__previous_id", "start", "stop")
        )
        items = pd.DataFrame(list(chain(tool_query, wait_query)))
        items = items.rename(columns={"step_id__header_id__id": "header_id", "step_id__previous_id": "previous_id"})

        if not len(items):
            return

        scheduled_ids: npt.NDArray[np.generic] = items.header_id.unique()

        # create dataframe with all steps from all scheduled_ids

        # get headers associated with scheduled_ids
        header_query = Header.objects.filter(id__in=scheduled_ids).all().values("id", "priority", "activation_date")
        all_headers = pd.DataFrame(list(header_query))

        # get steps associated with each header; order does not matter
        step_query = (
            Step.objects.filter(header_id__in=scheduled_ids)
            .all()
            .values("id", "header_id", "previous_id", "operator_start", "operator_stop", "start", "stop")
        )
        all_steps = pd.DataFrame(list(step_query))

        to_be_deleted: list[uuid.UUID] = []

        # find steps which should have finished and add their header_id to delete list
        requirement_start = items["start"] < self.update_date
        requirement_stop = items["stop"] <= self.update_date
        should_be_finished_items = items[requirement_start & requirement_stop]

        # select steps whose header_id and previous_id is in should_be_finished_items
        should_be_finished_steps = all_steps[
            all_steps["header_id"].isin(should_be_finished_items["header_id"])
            & all_steps["previous_id"].isin(should_be_finished_items["previous_id"])
        ]

        not_finished = should_be_finished_steps["operator_stop"] == ""
        to_be_deleted.extend(should_be_finished_steps[not_finished].header_id.unique())

        # find steps which should not have finished and add their header_id to delete list
        requirement_start = items["start"] > self.update_date
        requirement_stop = items["stop"] > self.update_date
        should_not_be_finished_items = items[requirement_start & requirement_stop]

        # select steps whose header_id and previous_id is also in should_not_be_finished_items
        index: int = 0
        should_not_be_finished_steps = pd.DataFrame()
        while not self.exit.is_set() and len(should_not_be_finished_items):
            header_id: uuid.UUID = should_not_be_finished_items["header_id"].iat[index]
            _previous_id: np.int64 = should_not_be_finished_items["previous_id"].iat[index]
            previous_id: int = int(_previous_id)

            selector = (all_steps["header_id"] == header_id) & (all_steps["previous_id"] == previous_id)
            should_not_be_finished_step = all_steps.loc[selector]
            should_not_be_finished_steps = pd.concat(
                [should_not_be_finished_steps, should_not_be_finished_step], ignore_index=True
            )

            index += 1
            if index >= len(should_not_be_finished_items):
                break

        if len(should_not_be_finished_steps):
            finished = should_not_be_finished_steps["operator_stop"] != ""
            to_be_deleted.extend(should_not_be_finished_steps[finished].header_id.unique())

        # Prompt 17 §6: the `include_ongoing` guard - the most damaging failure
        # mode in this file. A step a technician has already started
        # (operator_start set, operator_stop empty) is *ongoing*, and the old
        # code cancelled it without being asked: the flag was collected by both
        # callers (the mule's form and `update-schedule`) and then ignored -
        # the TODO that sat below. With the flag False (the model default) a
        # sheet with **any** ongoing step is left alone entirely: the guard is
        # sheet-level on purpose, because dropping just the ongoing step's row
        # would still reschedule the sheet and destroy the technician's work
        # in progress. With True the old behaviour stands, by explicit admin
        # choice. Null-safe in the shape of utils.py's prompt 16 §6.2 fix:
        # `operator_start`/`operator_stop` are NOT NULL CharFields today ('' is
        # the marker), and `.notna()` keeps the test correct if the dtype
        # ever widens.
        if not self.include_ongoing:
            started = all_steps["operator_start"].notna() & (all_steps["operator_start"] != "")
            stopped = all_steps["operator_stop"].notna() & (all_steps["operator_stop"] != "")
            ongoing_headers = set(all_steps[started & ~stopped]["header_id"].unique())
            to_be_deleted = [header for header in to_be_deleted if header not in ongoing_headers]

        if not len(to_be_deleted):
            return

        to_be_rescheduled = to_be_deleted

        # Prompt 17 §6: `clear_all` and `clear_old` together. Precedence, as
        # before: `clear_all` first (every non-user item gone, every scheduled
        # sheet rescheduled), then `clear_old`. The guard: `clear_all`'s
        # contract is "non-user items"; once it has run, `clear_old` must not
        # be the back door that deletes user bookings too - the combination
        # then wiped every manual booking older than the cutoff while
        # rescheduling only scheduled sheets. With `clear_all` False the old
        # behaviour stands (`clear_old` is documented to clear user bookings
        # as well). The two deletes are one logical operation, so they share a
        # transaction: a failure part-way cannot leave tools cleared and waits
        # not (prompt 17 §2).
        with transaction.atomic():
            if self.clear_all:  # clear all non-user items and reschedule all scheduled runsheets
                tool_items = ToolItem.objects.filter(user_booking=False).all()
                tool_items.delete()
                wait_items = WaitItem.objects.filter(user_booking=False).all()
                wait_items.delete()

                to_be_rescheduled = []
                to_be_rescheduled.extend(scheduled_ids)

            if self.clear_old:  # clear old items; even if they are user bookings
                age = timedelta(days=self.clear_old)
                cutoff = utcnow - age
                if self.clear_all:
                    tool_items = ToolItem.objects.filter(start__lte=cutoff).filter(user_booking=False)
                    wait_items = WaitItem.objects.filter(start__lte=cutoff).filter(user_booking=False)
                else:
                    tool_items = ToolItem.objects.filter(start__lte=cutoff)
                    wait_items = WaitItem.objects.filter(start__lte=cutoff)
                tool_items.delete()
                wait_items.delete()

        if not len(to_be_rescheduled):
            return

        priority_list_query = SchedulingPriorityItem.objects.order_by("order")
        priority_list_data = list(priority_list_query.values_list("header_id", flat=True))

        # header_ids that are to be rescheduled and are in the priority list; these come first
        in_priority_list = [x for x in priority_list_data if x in to_be_rescheduled]

        # header_ids that are to be rescheduled and are not in the priority list; these come second
        not_in_priority_list = [x for x in to_be_rescheduled if x not in priority_list_data]

        # sort runsheets that were not in the priority list according to user requested priority
        unsorted_headers = all_headers[all_headers["id"].isin(not_in_priority_list)]

        high_prio = unsorted_headers[unsorted_headers["priority"] == 2]
        high_prio = high_prio.sort_values("activation_date")
        normal_prio = unsorted_headers[unsorted_headers["priority"] == 1]
        normal_prio = normal_prio.sort_values("activation_date")
        low_prio = unsorted_headers[unsorted_headers["priority"] == 0]
        low_prio = low_prio.sort_values("activation_date")

        priority_list = in_priority_list
        priority_list.extend(high_prio["id"].tolist())
        priority_list.extend(normal_prio["id"].tolist())
        priority_list.extend(low_prio["id"].tolist())

        form: dict[str, list[uuid.UUID] | bool | datetime] = {}
        form["selected_ids"] = priority_list
        form["schedule_start_now"] = self.update_now
        form["schedule_start"] = self.update_date
        form["replace_existing"] = True

        self.read_schedule_settings(form)
        self.run_scheduling()

        ### Work is finished ###

        if self.debug:
            logger.debug("[%s] run_update finished", self.name)
