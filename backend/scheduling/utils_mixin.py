# B6 fix (prompts/02-phase-1-settings.md SS6.1): `import django` + `django.setup()` at
# module import time removed - this module is pure numpy/Cython-annotated Python and never
# touches a Django API, so it has no app-registry dependency at all.
# from typeguard import typechecked

"""
from .utils import profiler

def profile(func):
    def inner(*args, **kwargs):
        profiler.add_function(func)
        profiler.enable_by_count()
        return func(*args, **kwargs)
    return inner
"""

import cython as ct

if ct.compiled:
    from cython.cimports import numpy as np
    from cython.cimports.cpython.datetime import datetime

from datetime import datetime, UTC

import numpy as np
import numpy.typing as npt

# pd.set_option('use_inf_as_na', True)  (prompt 14/lint sweep: `import pandas as pd`
# dropped — its only two references in this file, here and line ~537 below, are both
# commented out; pandas itself is imported live in `scheduling/services.py`, which is
# what loads and drives this mixin, and `scheduling/utils.py`, which is its owner module.)

# from typing import Hashable, cast

import logging
import uuid

# Prompt 16 §2.1: the hot loop now logs the step-level failures it used to
# raise on (a resource missing from the loaded table, an unknown category)
# instead of letting one bad row kill the whole scheduling run.
logger = logging.getLogger("azura.scheduling")


@ct.cclass
class WorkerProcessMixIn:  # cython class can only use simple base classes so use a mixin next to mp.Process
    @ct.ccall  # required as entry point for C method call
    def process_step(self, interval_index: ct.int) -> ct.void:
        self._process_step(interval_index)

    # @typechecked
    @ct.cfunc
    # @profile
    def _process_step(self, interval_index: ct.int) -> ct.void:

        #        if self.enable_timer: exec_step = datetime.now(timezone.utc)

        # type hints
        tool_needed: ct.bint
        tool_available: ct.bint
        tool_id: uuid.UUID
        operator_needed: ct.bint
        operator_available: ct.bint
        operator_id: uuid.UUID
        wait_needed: ct.bint
        wait_available: ct.bint
        chain_needed: ct.bint
        tool_locked: npt.NDArray[np.int16]
        operator_locked: npt.NDArray[np.int16]
        no_intervals_step: ct.int
        same_day_needed: ct.bint
        is_same_day: ct.bint
        previous_id: ct.int
        current_step: ct.bint
        header_id: ct.int  # noqa: F842  # Cython annotation - 00-CONTEXT 7

        # step_columns: list[str] = list(self.all_steps.columns)
        # step_values_array: npt.NDArray[np.generic] = self.all_steps.values
        # step_values_array: npt.NDArray[np.generic] = self.all_steps.to_numpy()

        # for step_index, step in self.all_steps.iterrows(): # iterrows or iloc+squeeze is terrible here
        # putting all needed row elements into a dict for better readability is much slower as well
        # use iat and use it directly in the code for fast response
        # alternative is convert to numpy array; gives same speed so far

        # no_steps: int = len(self.all_steps)
        # for step_index in range(no_steps):

        # for step_index, step_values in enumerate(step_values_array):
        # for step_index, step_values in enumerate(self.all_steps.values):
        # for step_index, step_values in enumerate(step_values_array):
        # for step_index in np.arange(step_values_array.shape[0]):
        for step_index in np.arange(self.all_steps_np.shape[0]):
            # step_values = step_values_array[step_index]
            step_values = self.all_steps_np[step_index]

            # process step if not blocked
            # if self.all_steps['block'].iat[step_index]:
            if step_values[self.col["block"]]:
                continue

            # process step if not fully scheduled
            # if not self.all_steps['time_remaining'].iat[step_index] > timedelta(minutes=0):
            # Prompt 16 §2.4: `time_remaining` is integer minutes now.
            if not step_values[self.col["time_remaining"]] > 0:
                continue

            # process step if interval is equal or after earliest_date
            # if not self.all_steps['earliest_date'].iat[step_index] <= self.intervals[interval_index]:
            if not step_values[self.col["earliest_date"]] <= self.intervals[interval_index]:
                continue

            # tool_needed = self.all_steps['tool_needed'].iat[step_index]
            tool_needed = step_values[self.col["tool_needed"]]
            tool_available = False
            tool_id = uuid.UUID(int=0)
            # operator_needed = self.all_steps['operator_needed'].iat[step_index]
            operator_needed = step_values[self.col["operator_needed"]]
            operator_available = False
            operator_id = uuid.UUID(int=0)

            wait_needed = not tool_needed and not operator_needed
            wait_available = False

            # chain_needed = self.all_steps['chain_needed'].iat[step_index]
            chain_needed = step_values[self.col["chain_needed"]]

            # disable chaining without strict prioritization
            if chain_needed and not self.strict_prioritization:
                chain_needed = False

            if self.enable_timer:
                exec_step = datetime.now(UTC)
            # all needed time intervals for step
            # no_intervals_step = np.int64(np.ceil(self.all_steps['time_remaining'].iat[step_index] / self.time_interval))
            # Prompt 16 §2.4: `time_remaining` and the interval are both
            # integer minutes now, so the count is exact integer arithmetic -
            # no float ratio to ceil. The old `np.ceil(td / td)` yielded 5 for
            # a duration that should be exactly 4 intervals when the division
            # computed 4.0000000011 (probed with a microsecond-long duration).
            no_intervals_step = int(
                (step_values[self.col["time_remaining"]] + self.time_interval_int - 1) // self.time_interval_int
            )

            if tool_needed:
                # check if a resource was locked for the step
                tool_locked = np.where(self.tool_lock[:, 0] == step_index)[0]  # all found indexes

                if tool_locked.size:  # if numpy found a locked resource for step
                    tool_id = self.tool_lock[tool_locked[0], 1]
                    tool_available = True
                else:  # if no lock, search for a qualified resource
                    # qualified_resources = self.all_steps['qualified_tools'].iat[step_index]
                    qualified_resources = step_values[self.col["qualified_tools"]]

                    tool_available, tool_id = self.check_resource_availability(
                        False, interval_index, step_index, no_intervals_step, qualified_resources
                    )

                    # check chain requirements if appropriate
                    if tool_available and chain_needed:
                        tool_available = self.check_chain_availability(
                            False, interval_index, step_index, no_intervals_step, tool_id
                        )

            # skip operator search if no tool available
            if operator_needed and (tool_needed == tool_available):
                # check if a resource was locked for the step
                operator_locked = np.where(self.operator_lock[:, 0] == step_index)[0]  # all found indexes

                if operator_locked.size:  # if numpy found a locked resource for step
                    operator_id = self.operator_lock[operator_locked[0], 1]
                    operator_available = True
                else:  # if no lock, search for a qualified resource
                    # qualified_resources = self.all_steps['qualified_operators'].iat[step_index]
                    qualified_resources = step_values[self.col["qualified_operators"]]

                    operator_available, operator_id = self.check_resource_availability(
                        True, interval_index, step_index, no_intervals_step, qualified_resources
                    )

                    # check chain requirements if appropriate
                    if operator_available and chain_needed:
                        operator_available = self.check_chain_availability(
                            True, interval_index, step_index, no_intervals_step, operator_id
                        )

            if self.enable_timer:
                self.time_elapsed += datetime.now(UTC) - exec_step

            # Require same day processing or not, based on recipe option
            # same_day_needed = self.all_steps['same_day_needed'].iat[step_index]
            same_day_needed = step_values[self.col["same_day_needed"]]
            is_same_day = False

            # check if all needed intervals are on the same day and in case of business hours enabled, before the end_time
            if same_day_needed:
                is_same_day = True

                # if last_interval is beyond schedule period
                if (interval_index + no_intervals_step - 1) >= len(self.intervals):
                    is_same_day = False
                else:
                    first_date = self.intervals[interval_index].date()
                    last_interval = self.intervals[interval_index + no_intervals_step - 1]

                    if self.business_block_enable and last_interval.time() >= self.daily_end_time.time():
                        is_same_day = False

                    if last_interval.date() != first_date:
                        is_same_day = False

            if wait_needed:
                wait_available = True

                if self.business_block_enable:
                    if (
                        self.intervals[interval_index].time() >= self.daily_end_time.time()
                    ):  # exclude time intervals after end time
                        wait_available = False

                    if (
                        self.intervals[interval_index].time() < self.daily_start_time.time()
                    ):  # exclude time intervals before start time
                        wait_available = False

                if not self.week_day_flags[
                    self.intervals[interval_index].isoweekday() - 1
                ]:  # exclude time intervals in de-selected week days
                    wait_available = False

            # if next step in sheet needs to wait for present step then temporarily block remaining steps
            # if not self.all_steps['dependency_needed'].iat[step_index]:
            if not step_values[self.col["dependency_needed"]]:
                # steps_from_same_sheet = self.all_steps['header_id'] == self.all_steps['header_id'].iat[step_index]
                # steps_from_same_sheet = self.all_steps['header_id'] == step_values[self.col['header_id']]

                if self.strict_prioritization:
                    last_step_in_sheet = self.all_steps_np.shape[0] - 1
                else:
                    last_step_in_sheet = np.where(
                        self.all_steps_np[:, self.col["header_id"]]
                        == self.all_steps_np[step_index, self.col["header_id"]]
                    )[-1][-1]

                # last_step_in_sheet = self.all_steps[steps_from_same_sheet].index[-1]
                # last_step_in_sheet = steps_from_same_sheet.index[-1]

                if step_index < last_step_in_sheet:
                    # self.all_steps['block'].iloc[start:stop].values[:] = True
                    # Prompt 16 §2.2 (defect C13): the slice used to stop AT
                    # `last_step_in_sheet`, excluding the sheet's final step from both
                    # block and unblock. The pre-Cython copy sliced `.iloc[start : last + 1]`
                    # (inclusive; docs/scheduling-map.md §2.1), so inclusive is the intent.
                    # Measured behaviour-neutral on a 4-step sheet whose first step cannot
                    # start until late - `check_dependencies` rejects the skipped step for
                    # the same reason the block would (test_block_unblock_off_by_one).
                    self.all_steps_np[step_index + 1 : last_step_in_sheet + 1, self.col["block"]] = True

            # Only proceed if needed resources are available and same_day requirement fulfilled
            if (
                (tool_needed == tool_available)
                & (operator_needed == operator_available)
                & (same_day_needed == is_same_day)
            ) & (wait_needed == wait_available):
                # previous_id = self.all_steps['previous_id'].iat[step_index]
                # current_step = self.all_steps['dependency_needed'].iat[step_index]
                previous_id = step_values[self.col["previous_id"]]
                current_step = step_values[self.col["dependency_needed"]]

                # Only proceed if dependencies are fulfilled
                if self.check_dependencies(interval_index, step_index, previous_id, current_step):
                    self.schedule_interval_for_step(
                        interval_index, step_index, tool_needed, tool_id, operator_needed, operator_id
                    )

                    # release any block on remaining steps
                    # steps_from_same_sheet = self.all_steps['header_id'] == self.all_steps['header_id'].iat[step_index]
                    # steps_from_same_sheet = self.all_steps['header_id'] == step_values[self.col['header_id']]
                    # last_step_in_sheet = self.all_steps[steps_from_same_sheet].index[-1]

                    if self.strict_prioritization:
                        last_step_in_sheet = self.all_steps_np.shape[0] - 1
                    else:
                        last_step_in_sheet = np.where(
                            self.all_steps_np[:, self.col["header_id"]]
                            == self.all_steps_np[step_index, self.col["header_id"]]
                        )[-1][-1]

                    # self.all_steps['block'].iloc[start:stop].values[:] = False
                    # Prompt 16 §2.2: inclusive end, matching the block above.
                    self.all_steps_np[step_index + 1 : last_step_in_sheet + 1, self.col["block"]] = False

        # copy results back into pandas dataframe
        self.all_steps["start"] = self.all_steps_np[:, self.col["start"]]
        self.all_steps["stop"] = self.all_steps_np[:, self.col["stop"]]
        self.all_steps["tool_id"] = self.all_steps_np[:, self.col["tool_id"]]
        self.all_steps["operator_id"] = self.all_steps_np[:, self.col["operator_id"]]
        self.all_steps["time_remaining"] = self.all_steps_np[:, self.col["time_remaining"]]
        # if self.enable_timer: self.time_elapsed += datetime.now(timezone.utc) - exec_step

    @ct.ccall  # required as entry point for C method call
    def check_resource_availability(
        self,
        resource_type: ct.bint,
        interval_index: ct.int,
        step_index: ct.int,
        no_intervals_step: ct.int,
        qualified_resources: list[uuid.UUID],
    ) -> tuple[int, uuid.UUID]:
        return self._check_resource_availability(
            resource_type, interval_index, step_index, no_intervals_step, qualified_resources
        )

    # @typechecked
    @ct.cfunc
    def _check_resource_availability(
        self,
        resource_type: ct.bint,
        interval_index: ct.int,
        step_index: ct.int,
        no_intervals_step: ct.int,
        qualified_resources: list[uuid.UUID],
    ) -> tuple[int, uuid.UUID]:

        resource_available: ct.bint = False
        resource_id: uuid.UUID = uuid.UUID(int=0)
        qualified_resources_np: npt.NDArray[np.generic] = np.array(qualified_resources)

        if not resource_type:  # tool
            resource_load_np = self.tool_load_np
            resource_load_max_np = self.tool_load_max_np
            resources_ids_np = self.tool_ids_np
            resource_lock = self.tool_lock
            # qualified_resources_np = np.array(self.all_steps['qualified_tools'].iat[step_index])
        else:  # operator
            resource_load_np = self.operator_load_np
            resource_load_max_np = self.operator_load_max_np
            resources_ids_np = self.operator_ids_np
            resource_lock = self.operator_lock
            # qualified_resources_np = np.array(self.all_steps['qualified_operators'].iat[step_index])

        if resource_load_max_np[interval_index].any():
            # make comparison to see if all needed intervals are available
            df1: npt.NDArray[np.bool_] = resource_load_np[interval_index : interval_index + no_intervals_step]
            df2: npt.NDArray[np.bool_] = resource_load_max_np[interval_index : interval_index + no_intervals_step]
            comparison_all: npt.NDArray[np.bool_] = (~df1 & df2).all(axis=0)

            available: npt.NDArray[np.generic] = resources_ids_np[comparison_all]
            available_and_qualified: npt.NDArray[np.generic] = np.intersect1d(available, qualified_resources_np)

            if len(available_and_qualified):
                # Prompt 16 §5 (defect C23): np.intersect1d returns SORTED
                # values, so the default pick is the lexicographically smallest
                # UUID - arbitrary for UUID4 keys; which tool a lab got depended
                # on random bytes. Gated behind settings.SCHEDULER_RESOURCE_ORDER:
                # the default ("uuid_sorted") keeps that behaviour; "previous_id"
                # takes the first *available* resource in the qualified list's
                # order - which process_runsheets sorted by (Tool.previous_id,
                # name) when the gate is on - instead of intersecting into a
                # sorted set. (test_resource_selection_gate pins both orders.)
                if getattr(self, "deterministic_resource_order", False):
                    available_set = set(available.tolist())
                    first_index: uuid.UUID = uuid.UUID(int=0)
                    for candidate in qualified_resources_np.tolist():
                        if candidate in available_set:
                            first_index = candidate
                            break
                else:
                    first_index = available_and_qualified[0]

                # Prompt 16 §2.1: bare [0] on a possibly-empty np.where result
                # was an IndexError inside the hot loop - one resource missing
                # from the lock table killed the whole run (the table is built
                # from the same tool_ids list, so this only fires when a
                # resource disappeared between process_resources and the run).
                # Log and fail that step, not the run.
                resource_lock_index = np.where(resource_lock[:, 1] == first_index)[0]
                if not resource_lock_index.size:
                    logger.warning(
                        "step %s: resource %s is not in the loaded %s table; skipping step",
                        step_index,
                        first_index,
                        "tool" if not resource_type else "operator",
                    )
                    return resource_available, resource_id

                resource_lock_index = resource_lock_index[0]
                lock: ct.int = resource_lock[resource_lock_index, 0]

                # also check if resource is unlocked or locked by same step
                if lock == -1 or lock == step_index:
                    resource_id = first_index
                    resource_available = True

        return resource_available, resource_id

    @ct.ccall  # required as entry point for C method call
    def check_chain_availability(
        self,
        resource_type: ct.bint,
        interval_index: ct.int,
        step_index: ct.int,
        no_intervals_step: ct.int,
        resource_id: uuid.UUID,
    ) -> ct.bint:
        return self._check_chain_availability(resource_type, interval_index, step_index, no_intervals_step, resource_id)

    # @typechecked
    @ct.cfunc
    def _check_chain_availability(
        self,
        resource_type: ct.bint,
        interval_index: ct.int,
        step_index: ct.int,
        no_intervals_step: ct.int,
        resource_id: uuid.UUID,
    ) -> ct.bint:

        chain_available: ct.bint = True

        if not resource_type:  # tool
            resource_load_np = self.tool_load_np
            resource_load_max_np = self.tool_load_max_np
            resource_ids_np = self.tool_ids_np
            resource_needed = "tool_needed"
            qualified_resources = "qualified_tools"
        else:  # operator
            resource_load_np = self.operator_load_np
            resource_load_max_np = self.operator_load_max_np
            resource_ids_np = self.operator_ids_np
            resource_needed = "operator_needed"
            qualified_resources = "qualified_operators"

        start_index: ct.int = interval_index
        stop_index: ct.int = start_index + no_intervals_step

        # place current step into copy of load dataframe
        # Prompt 26 §3 (crash repair): the lookup must go through the numpy
        # mirror. `self.tool_ids`/`self.operator_ids` are Python lists
        # (utils.py:979), so `resource_ids == resource_id` is the scalar False,
        # and NumPy >= 2 rejects `np.where(False)` with "Calling nonzero on 0d
        # arrays is not allowed" - the chain path crashed the whole scheduling
        # run on every call. Under NumPy 1.x the same line silently selected
        # zero columns, so the write never fired either; the verdicts are
        # unchanged by the repair. Pinned by
        # test_chain_availability_does_not_raise_with_list_ids.
        resource_id_np = np.where(resource_ids_np == resource_id)  # return type is tuple; cannot do cython type hint
        resource_load_np_copy: npt.NDArray[np.bool_] = resource_load_np.copy()
        resource_load_np_copy[start_index:stop_index, resource_id_np] = True

        # assess resource requirements of any other steps in chain

        intervals_length: ct.int = len(self.intervals)

        # step_values_array: npt.NDArray[np.generic] = self.all_steps.to_numpy()

        # for chain_index, chain_step in self.all_steps.iloc[step_index+1:].iterrows():
        # for chain_index in np.arange(step_index+1,step_values_array.shape[0]):
        for chain_index in np.arange(step_index + 1, self.all_steps_np.shape[0]):
            # chain_step = step_values_array[chain_index]
            chain_step = self.all_steps_np[chain_index]

            # chain_index = cast(int, chain_index) # convert hashable | None output from pandas to int
            # chain_index = ct.cast(ct.int, chain_index) # convert hashable | None output from pandas to int

            # stop if runsheet had no more steps
            if chain_step[self.col["previous_id"]] == 0:
                break

            # Prompt 16 §2.4: integer-minute arithmetic (see _process_step).
            no_intervals_chain: ct.int = int(
                (chain_step[self.col["time_remaining"]] + self.time_interval_int - 1) // self.time_interval_int
            )
            start_index = stop_index
            stop_index = start_index + no_intervals_chain

            if start_index > intervals_length or stop_index > intervals_length:
                chain_available = False
                break

            # first check if chain fails on same_day_needed
            if chain_step[self.col["same_day_needed"]]:
                is_same_day: ct.bint = True

                # if stop_index is beyond schedule period
                if stop_index >= intervals_length or start_index >= intervals_length:
                    is_same_day = False
                else:
                    first_date = self.intervals[start_index].date()
                    for interval in self.intervals[start_index:stop_index]:
                        if interval.date() != first_date:
                            is_same_day = False
                            break

                if not is_same_day:
                    chain_available = False
                    break

            # check if resource needed and available for chained step
            if chain_step[self.col[resource_needed]]:
                qualified_resources_chain = chain_step[self.col[qualified_resources]]
                qualified_resources_np_chain = np.array(qualified_resources_chain)

                df1 = resource_load_np_copy[start_index:stop_index]
                df2 = resource_load_max_np[start_index:stop_index]
                comparison_all = (~df1 & df2).all(axis=0)

                available = resource_ids_np[comparison_all]
                available_and_qualified = np.intersect1d(available, qualified_resources_np_chain)

                if len(available_and_qualified):
                    # Prompt 16 §5: same gated selection as
                    # `_check_resource_availability` - first available in the
                    # qualified list's order under "previous_id", today's
                    # smallest-UUID pick otherwise.
                    if getattr(self, "deterministic_resource_order", False):
                        available_set = set(available.tolist())
                        first_index: uuid.UUID = uuid.UUID(int=0)
                        for candidate in qualified_resources_np_chain.tolist():
                            if candidate in available_set:
                                first_index = candidate
                                break
                    else:
                        first_index = available_and_qualified[0]

                    # if resources available for chained step, place it in copy of load dataframe
                    # (numpy mirror, as above - a Python list would crash np.where)
                    resource = np.where(resource_ids_np == first_index)

                    resource_load_np_copy[start_index:stop_index, resource] = True
                else:
                    chain_available = False
                    break

            # stop if chained step has chain function disabled
            if not chain_step[self.col["chain_needed"]]:
                break

            chain_index += 1

        return chain_available

    @ct.ccall  # required as entry point for C method call
    def check_dependencies(
        self, interval_index: ct.int, step_index: ct.int, previous_id: ct.int, current_step: ct.bint
    ) -> ct.bint:
        return self._check_dependencies(interval_index, step_index, previous_id, current_step)

    # @typechecked
    @ct.cfunc
    def _check_dependencies(
        self, interval_index: ct.int, step_index: ct.int, previous_id: ct.int, current_step: ct.bint
    ) -> ct.bint:

        dependencies_oke: ct.bint = True  # assume preceding steps have finished processing

        if previous_id != 0:  # zero means first step, so no dependency
            # previous_step = self.all_steps['dependency_needed'].iat[step_index-1]
            previous_step = self.all_steps_np[step_index - 1, self.col["dependency_needed"]]

            # if previous step is false then dependency is on previous step
            if not previous_step:
                # If previous job still has time remaining that has not been scheduled
                # time_remaining = self.all_steps['time_remaining'].iat[step_index-1]
                time_remaining = self.all_steps_np[step_index - 1, self.col["time_remaining"]]

                if time_remaining > 0:
                    dependencies_oke = False

                # if previous step has been fully scheduled, but end date is after start date of current step
                # stop = self.all_steps['stop'].iat[step_index-1]
                stop = self.all_steps_np[step_index - 1, self.col["stop"]]

                if stop >= self.intervals[interval_index] + self.time_interval:
                    dependencies_oke = False
            # if current_step and previous is true then dependency is on previous step or
            # earlier step without dependence_needed or no dependency at all because there is no
            # earlier step without dependence_needed
            elif current_step:
                # previous steps in all_steps, possibly including other runsheets
                # previous_steps = self.all_steps.iloc[0:step_index]

                # find last instance of a step with previous_id=0
                # first_step_mask = previous_steps['previous_id'] == 0
                # last_index: Hashable | None = previous_steps[first_step_mask].last_valid_index()

                if self.strict_prioritization:
                    last_index = 0
                else:
                    previous_id_array = np.where(self.all_steps_np[0:step_index, self.col["previous_id"]] == 0)[-1]

                    if previous_id_array.shape[0]:  # if any rows present
                        last_index = previous_id_array[-1]
                    else:
                        # raise Exception("Missing first step inside experiment sheet!")
                        return False

                # previous steps from current runsheet only
                # if last_index is not None:
                # previous_steps = previous_steps.iloc[cast(int, last_index):]
                #    previous_steps = previous_steps.iloc[ct.cast(ct.int, last_index):]
                # previous_steps = self.all_steps_np[0:step_index]

                # find last instance with no dependence_needed
                # false_mask = previous_steps['dependency_needed'] == False
                # last_index = previous_steps[false_mask].last_valid_index()

                dependency_needed_array = np.where(
                    # Element-wise/exact compare against False. The truthiness form ruff
                    # suggests is WRONG here: this is a numpy boolean array, and `not arr`
                    # raises "truth value of an array with more than one element is
                    # ambiguous". E712 is refused at this site.
                    self.all_steps_np[last_index:step_index, self.col["dependency_needed"]] == False  # noqa: E712
                )[-1]

                last_index = dependency_needed_array[-1] if dependency_needed_array.shape[0] else None

                # if last_index exists, dependency is last_index; otherwise no dependency
                if last_index is not None:
                    # If previous job still has time remaining that has not been scheduled
                    # time_remaining = self.all_steps['time_remaining'].iat[cast(int, last_index)]
                    # time_remaining = self.all_steps['time_remaining'].iat[ct.cast(ct.int, last_index)]
                    time_remaining = self.all_steps_np[last_index, self.col["time_remaining"]]

                    if time_remaining > 0:
                        dependencies_oke = False

                    # if previous step has been fully scheduled, but end date is after start date of current step
                    # stop = self.all_steps['stop'].iat[cast(int, last_index)]
                    # stop = self.all_steps['stop'].iat[ct.cast(ct.int, last_index)]
                    stop = self.all_steps_np[last_index, self.col["stop"]]

                    if stop >= self.intervals[interval_index] + self.time_interval:
                        dependencies_oke = False

            # if not current_step but previous is true then dependency is on all previous steps
            # adjacent to current step with dependency_needed is true
            else:
                # previous steps in all_steps, possibly including other runsheets
                # previous_steps = self.all_steps.iloc[0:step_index]
                # previous_steps[::-1] # reverse dataframe

                # find last instance of a step with no dependence_needed
                # first_step_mask = previous_steps['dependency_needed'] == False
                # first_index: Hashable | None = previous_steps[first_step_mask].first_valid_index()

                dependency_needed_array = np.where(
                    # Element-wise/exact compare against False - see the note at the
                    # `dependency_needed` branch above; the truthiness form is wrong for
                    # a numpy boolean array. E712 is refused at this site.
                    self.all_steps_np[0:step_index, self.col["dependency_needed"]] == False  # noqa: E712
                )[-1]

                first_index = dependency_needed_array[0] if dependency_needed_array.shape[0] else None

                # previous steps that current step is dependent on

                # dependent_steps: pd.DataFrame = pd.DataFrame(columns=previous_steps.keys())

                # if not first_index is None:
                # dependent_steps = previous_steps.iloc[cast(int, first_index)+1:]
                #    dependent_steps = previous_steps.iloc[ct.cast(ct.int, first_index)+1:]

                if first_index is not None:
                    time_remaining_array = np.where(
                        self.all_steps_np[first_index + 1 : step_index, self.col["time_remaining"]] > 0
                    )[-1]

                    if time_remaining_array.shape[0]:
                        dependencies_oke = False

                    stop_array = np.where(
                        self.all_steps_np[first_index + 1 : step_index, self.col["stop"]]
                        >= self.intervals[interval_index] + self.time_interval
                    )[-1]

                    if stop_array.shape[0]:
                        dependencies_oke = False

                """
                for i in range(len(dependent_steps)):
                    # If previous job still has time remaining that has not been scheduled
                    time_remaining = dependent_steps['time_remaining'].iloc[i]

                    if time_remaining > timedelta(minutes=0):
                        dependencies_oke = False

                    # if previous step has been fully scheduled, but end date is after start date of current step
                    stop = dependent_steps['stop'].iloc[i]

                    if stop >= self.intervals[interval_index] + self.time_interval:
                        dependencies_oke = False
                """

        return dependencies_oke

    @ct.ccall  # required as entry point for C method call
    def schedule_interval_for_step(
        self,
        interval_index: ct.int,
        step_index: ct.int,
        tool_needed: ct.bint,
        tool_id: uuid.UUID,
        operator_needed: ct.bint,
        operator_id: uuid.UUID,
    ) -> ct.void:
        self._schedule_interval_for_step(interval_index, step_index, tool_needed, tool_id, operator_needed, operator_id)

    # @typechecked
    @ct.cfunc
    def _schedule_interval_for_step(
        self,
        interval_index: ct.int,
        step_index: ct.int,
        tool_needed: ct.bint,
        tool_id: uuid.UUID,
        operator_needed: ct.bint,
        operator_id: uuid.UUID,
    ) -> ct.void:

        # view not available due to pandas shenanigans, so copy it; iat is faster than iloc here
        step = {}
        # step['start'] = self.all_steps['start'].iat[step_index]
        step["start"] = self.all_steps_np[step_index][self.col["start"]]
        # step['stop'] = self.all_steps['stop'].iat[step_index]
        step["stop"] = self.all_steps_np[step_index][self.col["stop"]]
        # step['tool_id'] = self.all_steps['tool_id'].iat[step_index]
        step["tool_id"] = self.all_steps_np[step_index][self.col["tool_id"]]
        # step['operator_id'] = self.all_steps['operator_id'].iat[step_index]
        step["operator_id"] = self.all_steps_np[step_index][self.col["operator_id"]]
        # step['time_remaining'] = self.all_steps['time_remaining'].iat[step_index]
        step["time_remaining"] = self.all_steps_np[step_index][self.col["time_remaining"]]
        # step['duration'] = self.all_steps['duration'].iat[step_index]
        step["duration"] = self.all_steps_np[step_index][self.col["duration"]]

        # Prompt 16 §2.1: a resource missing from the loaded table (deleted
        # between process_resources and the run) used to raise IndexError /
        # KeyError inside the hot loop and kill the whole run. Fail that step
        # for this interval instead - log and return; the step stays
        # unscheduled and the run continues with the other steps.
        if tool_needed and tool_id not in self.tool_id_index:
            logger.warning("step %s: tool %s is not in the loaded resource table; skipping step", step_index, tool_id)
            return

        if operator_needed and operator_id not in self.operator_id_index:
            logger.warning(
                "step %s: operator %s is not in the loaded resource table; skipping step", step_index, operator_id
            )
            return

        # Set start time if the job had not been scheduled yet
        # if self.all_steps['time_remaining'].iat[step_index] == self.all_steps['duration'].iat[step_index]:
        # Prompt 16 §2.4: both sides are integer minutes now, so this equality
        # is exact (the float pipeline could miss it by a rounding error).
        if step["time_remaining"] == step["duration"]:
            # convert interval date to utc for storage in database
            timestamp = self.intervals[interval_index].timestamp()
            interval_date_utc = datetime.fromtimestamp(timestamp, UTC)

            step["start"] = interval_date_utc

            # put locks on resources
            # Prompt 16 §2.1: bare [0] on a possibly-empty np.where result was
            # an IndexError inside the hot loop; guard and skip instead (the
            # membership guard above makes this unreachable today - the lock
            # table is built from the same tool_ids list).
            if tool_needed:
                tool_lock_index = np.where(self.tool_lock[:, 1] == tool_id)[0]
                if tool_lock_index.size:
                    self.tool_lock[tool_lock_index[0], 0] = step_index

            if operator_needed:
                operator_lock_index = np.where(self.operator_lock[:, 1] == operator_id)[0]
                if operator_lock_index.size:
                    self.operator_lock[operator_lock_index[0], 0] = step_index

        # Add resources needed for job to loading dataframe for current time interval
        if tool_needed:
            step["tool_id"] = tool_id
            # Prompt 16 §2.1: position lookup via the dict built in
            # `process_resources` (was `self.tool_ids.index(tool_id)`, an
            # O(resources) scan per scheduled interval); the membership guard
            # above means the key is present here.
            index = self.tool_id_index[tool_id]
            self.tool_load_np[interval_index, index] = True

        if operator_needed:
            step["operator_id"] = operator_id
            index = self.operator_id_index[operator_id]
            self.operator_load_np[interval_index, index] = True

        # Reduce time_remaining for the time interval that was scheduled
        # (Prompt 16 §2.4: integer minutes.)
        step["time_remaining"] = step["time_remaining"] - self.time_interval_int

        # If step has finished in current time interval then set end time
        # Prompt 16 §2.3 (defect C14): exact equality with zero could miss the
        # completion - the float pipeline could leave time_remaining slightly
        # above zero (never equal) or overshoot below it - and the step would
        # never be marked complete and never release its lock. `<= 0` plus the
        # clamp cannot miss. With integer-minute durations that are exact
        # multiples of the interval (the ceil in process_runsheets guarantees
        # this) the value lands exactly on 0; the clamp is the defence for
        # anything that does not. (test_completion_uses_le_zero pins a
        # duration that is not an exact multiple of the interval.)
        if step["time_remaining"] <= 0:
            step["time_remaining"] = max(int(step["time_remaining"]), 0)

            # convert interval date to utc for storage in database
            timestamp = self.intervals[interval_index].timestamp()
            interval_date_utc = datetime.fromtimestamp(timestamp, UTC)

            step["stop"] = interval_date_utc + self.time_interval

            # remove locks on resources for next time interval
            # Prompt 16 §2.1: guarded, as above.
            if tool_needed:
                tool_lock_index = np.where(self.tool_lock[:, 1] == tool_id)[0]
                if tool_lock_index.size:
                    self.tool_lock[tool_lock_index[0], 0] = -1

            if operator_needed:
                operator_lock_index = np.where(self.operator_lock[:, 1] == operator_id)[0]
                if operator_lock_index.size:
                    self.operator_lock[operator_lock_index[0], 0] = -1

        # self.all_steps['start'].iat[step_index] = step['start']
        self.all_steps_np[step_index][self.col["start"]] = step["start"]
        # self.all_steps['stop'].iat[step_index] = step['stop']
        self.all_steps_np[step_index][self.col["stop"]] = step["stop"]
        # self.all_steps['tool_id'].iat[step_index] = step['tool_id']
        self.all_steps_np[step_index][self.col["tool_id"]] = step["tool_id"]
        # self.all_steps['operator_id'].iat[step_index] = step['operator_id']
        self.all_steps_np[step_index][self.col["operator_id"]] = step["operator_id"]
        # self.all_steps['time_remaining'].iat[step_index] = step['time_remaining']
        self.all_steps_np[step_index][self.col["time_remaining"]] = step["time_remaining"]
