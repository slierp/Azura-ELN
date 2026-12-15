# B6 fix (prompts/02-phase-1-settings.md SS6.1): this module used to `import django` and
# call `django.setup()` at module import time, which breaks under any WSGI/ASGI/management
# command and risks app-registry recursion. `django.db` still has to be imported here
# because run_scheduling() below calls django.db.connections.close_all(); populating the
# app registry moved into run() instead. That guard is a no-op under fork (the default
# start method on Linux, and what uwsgi uses) and necessary under spawn/forkserver, where
# the child re-imports this module cold. The comment about multiprocessing in
# INSTALLED_APPS that used to sit here is stale: B3 removed that entry and scheduling
# only ever needed the stdlib `multiprocessing` module, imported below.
import django.db
from django.apps import apps

# Prompt 15 §3 (defects C16, C17): cross-process mutual exclusion for the single
# scheduler run. `locks` imports only django/psycopg, so there is no cycle.
import logging

from scheduling.locks import (SKIPPED_RUN_MESSAGE, release_scheduler_lock,
                              try_acquire_scheduler_lock)

logger = logging.getLogger("azura.scheduling")

#from typeguard import typechecked

#import cProfile

"""
from line_profiler import LineProfiler
profiler = LineProfiler()

def profile(func):
    def inner(*args, **kwargs):
        profiler.add_function(func)
        profiler.enable_by_count()
        return func(*args, **kwargs)
    return inner
"""

"""
import cython as ct

if ct.compiled:
    from cython.cimports import numpy as np
    from cython.cimports.cpython.datetime import datetime
"""

import multiprocessing as mp
from resources.models import Tool, ToolQualification, ProcessCategory
#from resources.serializers import ToolSerializer, ToolQualificationSerializer, ProcessCategorySerializer
from runsheets.models import Header, Group, Step

# Prompt 12 s2: the scheduler refuses a sheet that is not ACTIVE; naming the state is the
# point, since `1` here and `state__lte=1` in runsheets are the same contract read twice.
from runsheets.enums import HeaderState
# Prompt 14 §5: the one group-selection implementation. The scheduler used to carry a
# second copy of it here (lines 914-962) and the two had drifted on selection_method 0,
# 2 and 3; `runsheets/group_selection.py` is now the only place the rules are written.
from runsheets.group_selection import select_group_flags
from scheduling.models import ScheduleCreationSettings, ToolItem, WaitItem
from scheduling.serializers import ToolItemSchedulingSerializer, WaitItemSchedulingSerializer, ToolItemSerializer, WaitItemSerializer, SchedulingEventLogSerializer
from scheduling.data import globe_areas, timezones
from shared.models import Globals
from datetime import datetime, date, time, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:
    from backports.zoneinfo import ZoneInfo

import numpy as np
import numpy.typing as npt

import pandas as pd
#pd.set_option('use_inf_as_na', True)

from typing import cast

import json, uuid

from itertools import chain
from .utils_mixin import WorkerProcessMixIn

class WorkerProcess(mp.Process,WorkerProcessMixIn):

    # try to save some memory
    """ # slots does not work with cython mixin for some reason
    __slots__ = ("debug", "timezone_frontend", "selected_ids", "start_time", "end_time", "week_days",\
        "selected_ids", "schedule_duration", "selected_ids", "schedule_start_now", "schedule_start", "start_date",\
        "strict_prioritization", "business_block", "replace_existing", "daily_start_time", "daily_end_time", "week_day_flags",\
        "enable_timer", "time_interval_int", "time_interval", "intervals", "tool_load", "tool_load_max", "operator_load",\
        "operator_load_max", "tool_load_np", "tool_load_max_np", "tool_ids", "tool_ids_np", "operator_load_np", "operator_load_max_np",\
        "operator_ids", "operator_ids_np", "tool_lock", "operator_lock", "intervals_df", "categories", "business_block_enable",\
        "qualifications", "all_steps", "_all_steps", "exit", "name", "time_elapsed","step_columns")
    """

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

    time_elapsed: timedelta

    def __init__(self, args: dict = {}):
        mp.Process.__init__(self)
        self.exit: mp.synchronize.Event = mp.Event()

        self.name: str = "WorkerProcess"

        # shared class instance is first created without args
        # so return without throwing error in that case
        if not len(args):
            return

        self.debug: bool = False
        self.enable_timer: bool = False # enable to time only selected code sections

        if self.debug:
            print("[" + self.name + "] initialization started") 

        #typechecked(self.obtain_timezone())
        self.obtain_timezone()
        #typechecked(self.read_schedule_settings(args))
        self.read_schedule_settings(args)

    def obtain_timezone(self) -> None:

        # retrieve frontend timezone
        try:
            global_settings = Globals.objects.get(pk=1)
        except:
            self.timezone_frontend = 'Europe/Amsterdam'
            return

        globe_area = globe_areas[global_settings.globe_area]
        area_timezones = []

        for timezone in timezones:
            split = timezone.split('/')

            if split[0] == globe_area:
                area_timezones.append(split[1])

        area_timezones = sorted(area_timezones)
        zone = area_timezones[global_settings.timezone];
        self.timezone_frontend: str = globe_area + '/' + zone

        # for testing all timezones
        #for timezone in timezones:
        #    utcnow = datetime.now(timezone.utc)
        #    utcnow = utcnow.replace(tzinfo=ZoneInfo(timezone))
        #    print(utcnow)

        if self.debug:
            print("[" + self.name + "] frontend timezone information was read")

    def read_schedule_settings(self, args: dict) -> None:

        if not hasattr(self, 'timezone_frontend'):
            raise Exception("Timezone input error!")

        try:
            instance = ScheduleCreationSettings.objects.get(pk=1)
        except:
            raise Exception("Not able to retrieve schedule creation settings!")

        # copy settings
        self.selected_ids: list[uuid.UUID] = args['selected_ids']
        self.start_time: time = instance.start_time # daily start time
        self.end_time: time = instance.end_time # daily end time
        self.week_days: int = instance.week_days
        self.schedule_duration: int = instance.schedule_duration
        self.schedule_start_now: bool = instance.schedule_start_now
        self.schedule_start: datetime = instance.schedule_start # schedule start date set by user
        self.strict_prioritization: bool = instance.strict_prioritization
        self.business_block: bool = instance.business_block
        self.replace_existing: bool = instance.replace_existing # replace_existing is dealt with in the calling view or updater

        # overrides from updater
        if 'schedule_start_now' in args:
            self.schedule_start_now = args['schedule_start_now']

        if 'schedule_start' in args:
            self.schedule_start = args['schedule_start']

        if 'replace_existing' in args:
            self.replace_existing = args['replace_existing']

        # calculate schedule start date; round up to nearest 15 min interval
        time_interval: timedelta = timedelta(minutes=15)
        utcnow: datetime = datetime.now(timezone.utc) # ensure that both utcnow instances in next line are exactly equal
        utcnow = utcnow.replace(tzinfo=timezone.utc) # make timezone aware  
        minimal: datetime = datetime.min # earliest possible datetime        
        minimal = minimal.replace(tzinfo=timezone.utc)

        if self.schedule_start_now: # round up to nearest 15 min
            self.start_date = utcnow + ((minimal - utcnow) % time_interval)
        else:
            self.start_date = self.schedule_start + ((minimal - self.schedule_start) % time_interval)

        # convert to frontend timezone
        self.start_date = datetime.fromtimestamp(self.start_date.timestamp(),ZoneInfo(self.timezone_frontend))

        # create datetime object with correct time(); use time() function only; not date
        start_date: datetime = datetime.now(timezone.utc)
        start_date = start_date.replace(hour=self.start_time.hour,minute=self.start_time.minute,second=0,microsecond=0,tzinfo=timezone.utc)
        self.daily_start_time = minimal + round((start_date - minimal) / time_interval) * time_interval # round time to nearest 15 min (do not round up)
        end_date = start_date.replace(hour=self.end_time.hour,minute=self.end_time.minute,second=0,microsecond=0,tzinfo=timezone.utc)
        self.daily_end_time = minimal + round((end_date - minimal) / time_interval) * time_interval # round time to nearest 15 min (do not round up)

        # sanity check
        if self.daily_start_time.time() > self.daily_end_time.time():
            self.start_time = self.end_time # disable daily start/end time

        self.business_block_enable: bool = False
        if (not self.start_time == self.end_time) and self.business_block:
            self.business_block_enable = True

        #print(self.start_time)
        #print(self.daily_start_time.time())
        #print(self.end_time)
        #print(self.daily_end_time.time())

        # disallow more than x runsheets for scheduling
        del self.selected_ids[50:]

        # convert binary number representing week days to list of booleans
        binary_list = bin(self.week_days)
        reverse_list = binary_list[-1:1:-1] # 0b part cut out as well

        self.week_day_flags: list[bool] = [False]*7
        for i,x in enumerate(reverse_list):
           if x == '1':
                self.week_day_flags[i] = True

        if self.debug:
            print("[" + self.name + "] schedule settings were read")

    def shutdown(self) -> None:

        if self.debug:
            print("[" + self.name + "] shutdown initiated")
        
        try:
            event_form = {}
            event_form['message'] = 'Scheduler stop signal received'
            event_form['schedule_start'] = '1990-01-01T00:00' # need to provide it for some reason
            event_serializer = SchedulingEventLogSerializer(data=event_form, partial=True)

            if event_serializer.is_valid():
                event_serializer.save()
        except:
            pass

        self.exit.set()

    def run(self) -> None: # special function called after start()

        if not apps.ready: # spawn/forkserver re-import this module cold; no-op under fork
            django.setup()

        if self.debug: # send error messages to console
            self.run_scheduling()
            return

        try: # semd error messages to SchedulingEventLogSerializer
            self.run_scheduling()           
        except Exception as error_message:

            event_form = {}
            event_form['message'] = 'Error: ' + str(error_message)
            event_form['schedule_start'] = '1990-01-01T00:00' # need to provide it for some reason
            event_serializer = SchedulingEventLogSerializer(data=event_form, partial=True)

            if event_serializer.is_valid():
                event_serializer.save()
            else:
                print(str(event_serializer.errors))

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
            event_form['message'] = SKIPPED_RUN_MESSAGE
            event_form['schedule_start'] = '1990-01-01T00:00' # need to provide it for some reason
            event_serializer = SchedulingEventLogSerializer(data=event_form, partial=True)

            if event_serializer.is_valid():
                event_serializer.save()
        except Exception:
            logger.exception("could not log the lock-skipped run in SchedulingEventLog")

    #@typechecked
    def _run_scheduling(self) -> None:

        # check for proper initialization
        if not hasattr(self, 'timezone_frontend') or not hasattr(self, 'start_date'):
            raise Exception("Schedule creation initialization error!")

        django.db.connections.close_all() # child processes need to start new connections

        if self.debug:
            print("[" + self.name + "] has started")
#            pr = cProfile.Profile()
#            pr.enable()

        event_form: dict[str, str | int | bool] = {}
        event_form['message'] = 'Started'
        event_form['schedule_start'] = '1990-01-01T00:00' # need to provide it for some reason
        event_serializer = SchedulingEventLogSerializer(data=event_form, partial=True)

        if event_serializer.is_valid():
            event_serializer.save()
        
        if self.enable_timer: self.time_elapsed: timedelta = timedelta(minutes=0)

        # timer for overall operation
        exec_start: datetime = datetime.now(timezone.utc)

        ### Get some work done ###

        self.time_interval_int: int = 15 # minutes
        self.time_interval: timedelta = timedelta(minutes=self.time_interval_int)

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
        self.selected_id_index: int = 0 # runsheet indexer that is used in case of strict prioritization             

        # once a day, check if any remaining unscheduled steps
        check_unscheduled_day: date = self.intervals[0].date()

        # while shutdown function has not been called and intervals is not empty
        while not self.exit.is_set(): # loop over intervals with inner loop for all_steps
                        
            # skip interval if outside business hours or selected weekdays
            if self.intervals_df['enabled'].iat[interval_index]:

                # process all steps in all_steps for present time interval
                self.process_step(interval_index)

            # stop loop if no more unscheduled steps; saves a lot of time with few steps and long schedule period
            # check once daily
            if not check_unscheduled_day == self.intervals[interval_index].date():

                check_unscheduled_day = self.intervals[interval_index].date()

                has_time_remaining = self.all_steps['time_remaining'] > timedelta(minutes=0)
                any_unscheduled_steps = len(self.all_steps[has_time_remaining])

                if not any_unscheduled_steps:

                    new_sheet_loaded = self.process_strict_prioritization()

                    if new_sheet_loaded:
                        interval_index = 0 # start interval loop again
                        continue
                    
                    break

            # stop loop if all intervals are done
            interval_index += 1

            if interval_index >= len(self.intervals):

                if self.debug:
                    print("[" + self.name + "] finished one interval loop")

                new_sheet_loaded = self.process_strict_prioritization()

                if new_sheet_loaded:
                    interval_index = 0 # start interval loop again
                    continue

                break

        if self.debug:
            print("[" + self.name + "] finished scheduling; starting itemizing")

        if self.strict_prioritization:
            self.all_steps = self._all_steps.copy()

        # filter away unscheduled and executed steps
        with_correct_start = self.all_steps['start'] >= self.start_date
        with_correct_stop = self.all_steps['stop'] > self.all_steps['start']
        not_executed_steps =  self.all_steps['operator_stop'].str.len() == 0
        self.all_steps = self.all_steps[with_correct_start & with_correct_stop & not_executed_steps]

        # prepare steps for conversion to schedule items
        tool_steps = self.all_steps.copy()
        tool_steps['object_type'] = 0 
        tool_steps['object_id'] = tool_steps['tool_id']
        tool_steps['start'] = tool_steps['start'].map(datetime.isoformat)
        tool_steps['stop'] = tool_steps['stop'].map(datetime.isoformat)
        tool_steps = tool_steps.drop(columns=['process_category','tool_needed','operator_needed','operator_id',
                                              'earliest_date','duration','time_remaining','tool_id','tree','qualified_tools',
                                              'qualified_operators'])

        operator_steps = self.all_steps.copy()
        operator_steps['object_type'] = 1 
        operator_steps['object_id'] = operator_steps['operator_id']
        operator_steps['start'] = operator_steps['start'].map(datetime.isoformat)
        operator_steps['stop'] = operator_steps['stop'].map(datetime.isoformat)
        operator_steps = operator_steps.drop(columns=['process_category','tool_needed','operator_needed','earliest_date',
                                                      'duration','time_remaining','tool_id','operator_id','tree','qualified_tools',
                                                      'qualified_operators'])

        wait_steps = self.all_steps.copy()
        wait_steps['object_type'] = 2
        wait_steps['object_id'] = False
        no_tool = wait_steps['tool_id'] == uuid.UUID(int=0)
        no_operator = wait_steps['operator_id'] == uuid.UUID(int=0)
        if len(wait_steps): # throws error in mypy but no alternative available in pandas; get copy warning otherwise
            wait_steps.loc[no_tool & no_operator,'object_id'] = True
        wait_steps['start'] = wait_steps['start'].map(datetime.isoformat)
        wait_steps['stop'] = wait_steps['stop'].map(datetime.isoformat)
        wait_steps = wait_steps.drop(columns=['process_category','tool_needed','operator_needed','earliest_date','duration',
                                                      'time_remaining','tool_id','operator_id','tree','qualified_tools',
                                                      'qualified_operators'])

        # remove any pre-existing items of runsheets that were selected to be scheduled
        tool_items_query = ToolItem.objects.filter(user_booking=False).filter(step_id__header_id__in=self.selected_ids)
        tool_items_query.delete()
        wait_items_query = WaitItem.objects.filter(user_booking=False).filter(step_id__header_id__in=self.selected_ids)
        wait_items_query.delete()

        # convert steps to schedule items

        tool_items = []
        #for tool_index, tool_step in tool_steps.iterrows():
        for tool_step in tool_steps.index:

            if self.exit.is_set():
                break
            
            #single_row = pd.Series(tool_step.squeeze())
            #single_row_dict = single_row.to_dict()
            single_row_dict = tool_steps.loc[tool_step].to_dict()

            if not single_row_dict['object_id'] == uuid.UUID(int=0):
                tool_items.append(single_row_dict)

        if len(tool_items):
            tool_serializer = ToolItemSerializer(data=tool_items, many=True)

            if tool_serializer.is_valid():
                tool_serializer.save()
            else:
                raise Exception(tool_serializer.errors)

        operator_items = []
        #for operator_index, operator_step in operator_steps.iterrows():
        for operator_step in operator_steps.index:

            if self.exit.is_set():
                break

            #single_row = pd.Series(operator_step.squeeze())
            #single_row_dict = single_row.to_dict()
            single_row_dict = operator_steps.loc[operator_step].to_dict()

            if not single_row_dict['object_id'] == uuid.UUID(int=0):
                operator_items.append(single_row_dict)

        if len(operator_items):
            tool_serializer = ToolItemSerializer(data=operator_items, many=True)

            if tool_serializer.is_valid():
                tool_serializer.save()
            else:
                raise Exception(tool_serializer.errors)

        wait_items = []
        #for wait_index, wait_step in wait_steps.iterrows():
        for wait_step in wait_steps.index:

            if self.exit.is_set():
                break

            #single_row = pd.Series(wait_step.squeeze())
            #single_row_dict = single_row.to_dict()
            single_row_dict = wait_steps.loc[wait_step].to_dict()

            if single_row_dict['object_id']:
                wait_items.append(single_row_dict)


        if len(wait_items):
            wait_serializer = WaitItemSerializer(data=wait_items, many=True)

            if wait_serializer.is_valid():
                wait_serializer.save()
            else:
                raise Exception(wait_serializer.errors)
        
        ### Work is finished ###

        if self.debug:
#            pr.disable()
#            pr.print_stats(sort='cumtime')
            print("[" + self.name + "] is finished")

#        profiler.print_stats()

        if self.enable_timer:
            print(self.time_elapsed)

        event_form = {}
        # convert back to utc for event logger
        event_form['start_time'] = self.start_time.strftime("%H:%M")
        event_form['end_time'] = self.end_time.strftime("%H:%M")
        event_form['week_days'] = self.week_days
        event_form['schedule_duration'] = self.schedule_duration
        event_form['schedule_start_now'] = self.schedule_start_now
        event_form['schedule_start'] = self.schedule_start.strftime("%Y-%m-%dT%H:%M")
        event_form['strict_prioritization'] = self.strict_prioritization
        event_form['business_block'] = self.business_block
        #event_form['replace_existing'] = self.replace_existing # maybe add later to log

        time_elapsed_total = datetime.now(timezone.utc) - exec_start
        event_form['run_time'] = '{}'.format(time_elapsed_total)

        runsheets = json.dumps(self.all_steps['code'].unique().tolist())
        event_form['runsheets'] = runsheets

        event_serializer = SchedulingEventLogSerializer(data=event_form, partial=True)

        if event_serializer.is_valid():
            event_serializer.save()

    #@typechecked
    def create_intervals(self) -> None:

        # create list with timestamps at regular intervals that are to be scheduled
        self.intervals: list[datetime] = []
        index: int = 0
        index_date: datetime = self.start_date
        index_duration: int = 0
        interval: datetime
        next_interval: datetime

        while not self.exit.is_set(): # while shutdown function has not been called

            interval = (self.start_date + timedelta(minutes = self.time_interval_int*index))
            
            self.intervals.append(interval)

            index += 1
            next_interval = (interval + timedelta(minutes = self.time_interval_int))
            
            # if we arrive on new day in next cycle
            if index_date.date() < next_interval.date():
                index_duration += 1

                if index_duration >= self.schedule_duration:
                    break

                index_date = next_interval

        if not len(self.intervals):
            raise Exception("No time intervals available for making a schedule!")

    #@typechecked
    def process_resources(self) -> None:

        # convert required resource data to pandas dataframes to get fixed content, avoiding additional queries
        # disallow use of any inactive resources
        
        tools_query = Tool.objects.filter(active=True).filter(object_type=0)
        #tool_serializer = ToolSerializer(tools_query, many=True)
        #tools: pd.core.frame.DataFrame = pd.DataFrame(list(tool_serializer.data))
        tools: pd.core.frame.DataFrame = pd.DataFrame(list(tools_query.values()))
     
        operators_query = Tool.objects.filter(active=True).filter(object_type=1)
        #operator_serializer = ToolSerializer(operators_query, many=True)        
        #operators: pd.core.frame.DataFrame = pd.DataFrame(list(operator_serializer.data))
        operators: pd.core.frame.DataFrame = pd.DataFrame(list(operators_query.values()))

        #tools['id'] = tools['id'].map(lambda x: uuid.UUID(x))  #tools['id'].apply(lambda x: uuid.UUID(x)) # id not correctly loaded as uuid
        #operators['id'] = operators['id'].map(lambda x: uuid.UUID(x)) # id not correctly loaded as uuid

        qualifications_query = ToolQualification.objects.order_by('id') 
        #qualification_serializer = ToolQualificationSerializer(qualifications_query, many=True)        
        #qualifications: pd.core.frame.DataFrame = pd.DataFrame(list(qualification_serializer.data)) # both ids correctly loaded as uuid
        qualifications: pd.core.frame.DataFrame = pd.DataFrame(list(qualifications_query.values('category_id_id','object_id_id','object_id__object_type'))) # both ids correctly loaded as uuid
        qualifications.rename(columns = {'category_id_id':'category_id','object_id_id':'object_id','object_id__object_type':'object_type'}, inplace = True)

        categories_query = ProcessCategory.objects.filter(active=True).order_by('id')
        #category_serializer = ProcessCategorySerializer(categories_query, many=True)        
        #categories: pd.core.frame.DataFrame = pd.DataFrame(list(category_serializer.data)) # id not correctly loaded as uuid; parent_id is correctly loaded
        categories: pd.core.frame.DataFrame = pd.DataFrame(list(categories_query.values()))
        categories.rename(columns = {'parent_id_id':'parent_id'}, inplace = True)

        # convert ids to uuid
        #categories['id'] = categories['id'].map(lambda x: uuid.UUID(x))
        
        # load items but filter out pre-existing schedule items for to-be-scheduled runsheets that are not user bookings
        # replace_existing is dealt with in the calling view or updater
        tool_query = ToolItem.objects.exclude(step_id__header_id__id__in=self.selected_ids, user_booking=False)
        tool_items_serializer = ToolItemSchedulingSerializer(tool_query, many=True)  
        wait_query = WaitItem.objects.exclude(step_id__header_id__id__in=self.selected_ids, user_booking=False)
        wait_items_serializer = WaitItemSchedulingSerializer(wait_query, many=True)  
        items: pd.core.frame.DataFrame = pd.DataFrame(list(chain(tool_items_serializer.data,wait_items_serializer.data)))
        #items: pd.core.frame.DataFrame = pd.DataFrame(list(chain(tool_query.values('object_id_id','block','object_id__object_type'),wait_query.values())))

        if len(items):
            #items['object_type'] = items['object_type'].fillna(items['object_id__object_type'])
            #items.drop(columns=['object_id__object_type'])
            items['object_type'] = items['object_type'].fillna(-1).astype(int)

            items.rename(columns = {'object_id_id':'object_id'}, inplace = True)

            items['start'] = items['start'].fillna(pd.Timestamp("19900101")).map(pd.to_datetime)
            items['stop'] = items['stop'].fillna(pd.Timestamp("19900101")).map(pd.to_datetime)

            # convert to frontend timezone
            items['start'] = items['start'].map(lambda x: datetime.fromtimestamp(x.timestamp(),ZoneInfo(self.timezone_frontend)))
            items['stop'] = items['stop'].map(lambda x: datetime.fromtimestamp(x.timestamp(),ZoneInfo(self.timezone_frontend)))          

        tool_ids: list[uuid.UUID] = []

        if len(tools):
            tool_ids = list(tools['id'])

        tool_load: pd.core.frame.DataFrame = pd.DataFrame(index=pd.DatetimeIndex(self.intervals), columns = tool_ids)
        tool_load = tool_load.fillna(0) # loads work for tools

        tool_load_max: pd.core.frame.DataFrame = pd.DataFrame(index=pd.DatetimeIndex(self.intervals), columns = tool_ids)
        tool_load_max = tool_load_max.fillna(1) # max load work for tools

        tool_lock: pd.core.frame.DataFrame = pd.DataFrame(columns=['lock']) # lock on resource for ongoing steps
        tool_lock['index'] = tool_ids
        tool_lock['lock'] = -1 # lock with step_index; -1 is unlocked

        operator_ids: list[uuid.UUID] = []

        if len(operators):
            operator_ids = list(operators['id'])

        operator_load: pd.core.frame.DataFrame = pd.DataFrame(index=pd.DatetimeIndex(self.intervals), columns = operator_ids)
        operator_load = operator_load.fillna(0) # loads work for operators

        operator_load_max: pd.core.frame.DataFrame = pd.DataFrame(index=pd.DatetimeIndex(self.intervals), columns = operator_ids)
        operator_load_max = operator_load_max.fillna(1) # max load work for operators

        operator_lock: pd.core.frame.DataFrame = pd.DataFrame(columns=['lock']) # lock on resource for ongoing steps
        operator_lock['index'] = operator_ids
        operator_lock['lock'] = -1 # lock with step_index; -1 is unlocked

        # process information about availability set within each resource
        tool_load_max = self.process_resource_availability(tools,tool_load_max)
        operator_load_max = self.process_resource_availability(operators,operator_load_max)

        # apply time restrictions from schedule settings to load_max
        # make dataframe with intervals and calculate which should be disabled
        intervals_df = pd.DataFrame(index=pd.DatetimeIndex(self.intervals))
        intervals_df['enabled'] = True
        intervals_df['isoweekday'] = intervals_df.index
        intervals_df['isoweekday'] = intervals_df['isoweekday'].map(datetime.isoweekday)-1
        intervals_df['isoweekday'] = intervals_df['isoweekday'].map(lambda x: self.week_day_flags[x])

        if self.business_block_enable:
            time_selection = intervals_df.between_time(self.start_time, self.end_time, inclusive="left")
            intervals_df.loc[~intervals_df.index.isin(time_selection.index),'enabled'] = False

        intervals_df['enabled'] = intervals_df['enabled'] & intervals_df['isoweekday']

        # apply disabled intervals to load_max dataframes
        tool_load_max.loc[intervals_df['enabled'] == False] = 0
        operator_load_max.loc[intervals_df['enabled'] == False] = 0

        # Alter max load according to scheduled items
        object_type: int = 0
        object_id: uuid.UUID
        start: datetime
        end: datetime

        for i,row in items.iterrows():

            object_type = row['object_type']
            object_id = row['object_id']
            start = row['start']
            end = row['stop']

            if start >= end: # sanity check
                continue

            if object_type == 0 and object_id in list(tool_load_max.keys()): # resource may not be active
                time_mask = (tool_load_max.index >= start) & (tool_load_max.index < end)
                tool_load_max.loc[time_mask,[object_id]] = 0

            if object_type == 1 and object_id in list(operator_load_max.keys()): # resource may not be active
                time_mask = (operator_load_max.index >= start) & (operator_load_max.index < end)
                operator_load_max.loc[time_mask,[object_id]] = 0

        # copy local variables to class global
        # drop index columns now that they are no longer needed        
        self.tool_load: pd.core.frame.DataFrame = tool_load
        self.tool_load_max: pd.core.frame.DataFrame = tool_load_max
        self.operator_load: pd.core.frame.DataFrame = operator_load
        self.operator_load_max: pd.core.frame.DataFrame = operator_load_max

        self.tool_load_np: npt.NDArray[np.bool_] = self.tool_load.reset_index().drop(columns=['index']).astype(bool).to_numpy()
        self.tool_load_max_np: npt.NDArray[np.bool_] = self.tool_load_max.reset_index().drop(columns=['index']).astype(bool).to_numpy()
        self.tool_ids: list[uuid.UUID] = tool_ids
        self.tool_ids_np: npt.NDArray[np.generic] = np.array(tool_ids)

        self.operator_load_np: npt.NDArray[np.bool_] = self.operator_load.reset_index().drop(columns=['index']).astype(bool).to_numpy()
        self.operator_load_max_np: npt.NDArray[np.bool_] = self.operator_load_max.reset_index().drop(columns=['index']).astype(bool).to_numpy()
        self.operator_ids: list[uuid.UUID] = operator_ids
        self.operator_ids_np: npt.NDArray[np.generic] = np.array(operator_ids)

        self.tool_lock: npt.NDArray[np.int16] = tool_lock.to_numpy()        
        self.operator_lock: npt.NDArray[np.int16] = operator_lock.to_numpy()

        self.intervals_df = intervals_df.drop(columns=['isoweekday'])

        self.categories: pd.core.frame.DataFrame = categories
        self.qualifications: pd.core.frame.DataFrame = qualifications

    #@typechecked
    def process_resource_availability(self,resources: pd.core.frame.DataFrame,resource_load_max: pd.core.frame.DataFrame) -> pd.core.frame.DataFrame:

        # apply weekday selection
        if len(resources):
            resources['week_day_flags'] = resources['week_days'].map(self.convert_weekdays)
            availability_set = resources['availability_set'] == True
            relevant_resources = resources[availability_set]

        index: int = 0
        if len(resources) and len(relevant_resources):

            resource_load_max['index'] = resource_load_max.index
            resource_load_max['isoweekday'] = resource_load_max['index'].map(datetime.isoweekday)-1
            resource_load_max = resource_load_max.drop(columns=['index'])

            while (not self.exit.is_set()): # loop over relevant resources

                resource_id = relevant_resources['id'].iat[index]
                week_day_flags = relevant_resources['week_day_flags'].iat[index]

                week_day_list = []
                for i, x in enumerate(week_day_flags):
                   if x == '1':
                        week_day_list.append(i)

                selected_days = resource_load_max['isoweekday'].isin(week_day_list)
                resource_load_max.loc[~selected_days,resource_id] = 0

                index += 1
                if index < len(relevant_resources):
                    continue

                break

            resource_load_max = resource_load_max.drop(columns=['isoweekday'])
        
        # apply business hours selection
        if len(resources):
            invalid_start_end = resources['start_time'] == resources['end_time']
            relevant_resources = resources[availability_set & ~invalid_start_end]        

        if not len(resources) or not len(relevant_resources):
            return resource_load_max

        index = 0            
        while (not self.exit.is_set()): # loop over relevant resources

            resource_id = relevant_resources['id'].iat[index]

            resource_start_time = relevant_resources['start_time'].iat[index]
            resource_end_time = relevant_resources['end_time'].iat[index]

            time_selection = resource_load_max.between_time(resource_start_time, resource_end_time, inclusive="left")
            resource_load_max.loc[~resource_load_max.index.isin(time_selection.index),resource_id] = 0

            index += 1
            if index < len(relevant_resources):
                continue

            break

        return resource_load_max

    #@typechecked
    def process_runsheets(self) -> None:

        # django queries for runsheets
        headers_query_orig = Header.objects.filter(id__in=self.selected_ids).all().values('id','name','prefix','code','priority','earliest_date','state')
        headers_query = pd.DataFrame(list(headers_query_orig)) # id correctly loaded as uuid

        groups_query_orig = Group.objects.filter(header_id__in=self.selected_ids).all().values('header_id','size')
        groups_query = pd.DataFrame(list(groups_query_orig))

        # get steps ordered by previous_id; runsheets will be mashed together but when filtering on header_id it will
        # give each runsheet in the correct step order
        steps_query_orig = Step.objects.filter(header_id__in=self.selected_ids).order_by('previous_id').all().values(
                'id','header_id','previous_id','process_category','tool','tool_needed',
                'operator','operator_needed','groups','selection_method','selected_groups',
                'time_fixed','time_per_batch','batch_size','same_day_needed','operator_stop',
                'start','stop','dependency','dependency_needed','time','time_delta','time_delta_sign',
                'chain','chain_needed')
        steps_query = pd.DataFrame(list(steps_query_orig))

        steps_query = steps_query.rename(columns={'id': 'step_id'})

        # create dataframe with all steps from all selected_ids in the same order as the selection
        # also calculate duration and resource requirement
        all_steps = pd.DataFrame()
        index: int = 0
        selected_id: uuid.UUID = uuid.UUID(int=0)

        while not self.exit.is_set() and len(self.selected_ids): # while shutdown function has not been called

            selected_id = self.selected_ids[index]
           
            # get header and groups and steps associated with header
            headers_match = headers_query['id'] == selected_id
            header = headers_query[headers_match].reset_index(drop=True)
            header = header.drop(columns=['id'])

            if not header['state'].iat[0] == HeaderState.ACTIVE: # do not add inactive runsheets
                index += 1

                if index >= len(self.selected_ids):
                    break
                else:
                    continue

            groups_match = groups_query['header_id'] == selected_id
            groups = groups_query[groups_match].reset_index(drop=True)
            groups = groups.drop(columns=['header_id'])

            steps_match = steps_query['header_id'] == selected_id
            steps = steps_query[steps_match].reset_index(drop=True)

            if header.empty or steps.empty: # allow groups.empty for waiting steps
                index += 1

                if index >= len(self.selected_ids):
                    break
                else:
                    continue

            # check and simplify need for resources and dependency
            steps['tool_needed'] = steps['tool'] & steps['tool_needed']
            steps['operator_needed'] = steps['operator'] & steps['operator_needed']
            steps['dependency_needed'] = steps['dependency'] & steps['dependency_needed']
            steps['chain_needed'] = steps['chain'] & steps['chain_needed']
            steps = steps.drop(columns=['tool','operator','dependency','chain'])

            # copy header information to each step
            no_steps = len(steps)
            steps = steps.join(header)
            steps['prefix'].values[:] = steps.at[0,'prefix']
            steps['code'].values[:] = steps.at[0,'code'].astype('int')
            steps['code'] = steps['code'].astype('int')
            steps['name'].values[:] = steps.at[0,'name']
            steps['priority'].values[:] = steps.at[0,'priority']
            steps['earliest_date'].values[:] = steps.at[0,'earliest_date']

            # re-arrange groups dataframe to have same format as steps dataframe
            no_groups = len(groups)
            groups = groups.T.reset_index()
            groups = groups.drop(columns=['index'])
 
            groups = pd.concat([groups]*len(steps),ignore_index=True)

            ### calculate sample batch size and drop columns afterwards ###

            # deal with group selectors 0 to 3

            # row selectors
            withoutgroupselection = steps['groups'] == False
            method_none = steps['selection_method'] == 0
            method_odd = steps['selection_method'] == 2
            method_even = steps['selection_method'] == 3

            groups.iloc[groups[withoutgroupselection].index,:] = 0 # all groups
            groups.iloc[groups[method_none].index,:] = 0 # all groups
            groups.iloc[groups[method_odd].index,::2] = 0 # set even groups to zero for odd_method
            groups.iloc[groups[method_even].index,1::2] = 0 # set odd groups to zero for even_method

            # deal with group selectors 4 and 5 - and ask every other method for its
            # flags too, so that this scheduler and `runsheets` share one implementation
            # (prompt 14 §5, defect C28).
            #
            # The rules live in `runsheets/group_selection.py::select_group_flags`, which
            # `GroupsWorker` - the stop path that freezes `Step.stop_groups` - calls as
            # well; the two had drifted apart on methods 0, 2 and 3. For *this* loop the
            # result is unchanged: methods 0-3 were already applied by the column masking
            # above, and asking for their flags only re-zeros columns that are already
            # zero. One case does change, and it is a crash rather than a behaviour: a
            # `selected_groups` bit at or beyond `no_groups` used to raise `IndexError`
            # here and kill the whole scheduling run (group_selection.py §5.2).
            flags_list: list[list[bool]] = [[] for _ in range(no_steps)]

            for i, row in steps.iterrows():

                i = cast(int, i)

                flags_list[i] = select_group_flags(row['selection_method'],
                                                   row['selected_groups'], no_groups)

            flags_df = pd.DataFrame(flags_list)
            groups[~flags_df] = 0

            # add column 'amount', copy data from groups and drop obsolete columns
            steps['amount'] = groups.sum(axis=1)

            ### calculate step duration and drop columns afterwards ###
            
            # add column duration and set to zero by default (meaning infinite)
            steps['duration'] = timedelta(minutes=0)
            # Prompt 10 §4 (defect C9's defensive half, to be coordinated with prompt 17):
            # `amount / 0` is `inf` and not `NaN`, so the `fillna(0)` on the next line never
            # catches a `batch_size = 0` row, and the step duration becomes nonsense
            # without a trace. `MinValueValidator(1)` in `resources/models.py` stops such
            # a row at write time and `resources/migrations/0002_integrity_repairs.py`
            # repairs the stored ones; a value that still cannot divide is read as 1 here.
            steps['batch_size'] = steps['batch_size'].where(steps['batch_size'] >= 1, other=1)
            steps['no_batches'] = steps['amount'] / steps['batch_size'] # can be NaN
            steps['no_batches'] = steps['no_batches'].fillna(0) # replace NaN for 0
            steps['no_batches'] = steps['no_batches'].map(np.ceil) # apply ceil

            # convert booleans to +1/-1 or 0/1
            steps['time_delta_sign'].replace({False: -1, True: 1}, inplace = True)
            steps['time'].replace({False: 0, True: 1}, inplace = True)
            
            steps['duration'] = steps['time_fixed'] + (steps['time_per_batch']*steps['no_batches']) +\
                (steps['time']*(steps['time_delta_sign']*steps['time_delta']))

            # set duration to zero if duration lower than zero
            withlowerthanzero = (steps['duration'] < timedelta(minutes=0))
            steps.loc[steps[withlowerthanzero].index,'duration'] = timedelta(minutes=0)

            # set duration to zero if groups selection enabled but no samples selected
            withgroupselection = (steps['groups'] == True) & (steps['amount'] == 0)
            steps.loc[steps[withgroupselection].index,'duration'] = timedelta(minutes=0)

            steps = steps.drop(columns=['time_fixed','time_per_batch','batch_size','time','time_delta','time_delta_sign',
                                        'no_batches','groups','selection_method','selected_groups'])

            # add steps from single runsheet to overall collection
            all_steps = pd.concat([all_steps,steps],ignore_index=True)

            # stop loop if all selected_ids are done
            index += 1
            if index >= len(self.selected_ids):
                break

        # exit if no steps to plan in
        # does not need to be an error so do not throw an exception
        if not len(all_steps):
            raise Exception('No steps available for scheduling!')

        # set end date of incompleted steps with duration of zero to far into the future
        # disables scheduling of subsequent steps
        zero_duration_steps_selector = all_steps['duration'] == timedelta(minutes=0)
        zero_duration_steps = all_steps[zero_duration_steps_selector]
        incomplete_steps_selector = zero_duration_steps['operator_stop'].str.len() == 0

        far_away_date = self.start_date + timedelta(days=365)
        far_away_date = far_away_date.replace(tzinfo=timezone.utc)
        all_steps.loc[zero_duration_steps[incomplete_steps_selector].index,'stop'] = far_away_date

        # set duration of stopped steps to zero, so they will be ignored
        stopped_steps_selector = all_steps['operator_stop'].str.len() > 0
        all_steps.loc[all_steps[stopped_steps_selector].index,'duration'] = timedelta(minutes=0)

        # round up to nearest 15 min interval
        all_steps['duration'] = all_steps['duration'].dt.ceil('15 min')

        # keeps track of how much is already scheduled
        all_steps['time_remaining'] = all_steps['duration']

        all_steps['tool_id'] = uuid.UUID(int=0) # ID of assigned resource
        all_steps['operator_id'] = uuid.UUID(int=0) # ID of assigned resource

        # get positions in category tree based on process_category and insert into all_steps
        all_steps['tree'] = all_steps['process_category'].map(self.get_category_tree)

        # get all qualified resources for each category tree
        all_steps['qualified_tools'] = all_steps['tree'].apply(lambda x: self.get_qualified_resources(x, 0))
        all_steps['qualified_operators'] = all_steps['tree'].apply(lambda x: self.get_qualified_resources(x, 1))

        # remove inactive resources
        all_steps['qualified_tools'] = all_steps['qualified_tools'].map(lambda x: [a for a in x if a in list(self.tool_load.keys())])
        all_steps['qualified_operators'] = all_steps['qualified_operators'].map(lambda x: [a for a in x if a in list(self.operator_load.keys())])

        # add column for temporary blocking
        all_steps['block'] = False

        # with strict prioritization, first only run first runsheet
        if self.strict_prioritization:
            _all_steps = all_steps.copy() # make copy of all_steps

            if len(all_steps):
                select_first_runsheet = all_steps['header_id'] == self.selected_ids[0]
                all_steps = all_steps[select_first_runsheet] # keep only first runsheet
                deselect_first_runsheet = _all_steps['header_id'] != self.selected_ids[0]
                _all_steps = _all_steps[deselect_first_runsheet] # remove first runsheet from copy

        self.all_steps = all_steps

        if self.strict_prioritization:
            self._all_steps = _all_steps

        self.all_steps_np = self.all_steps.to_numpy()

        self.step_columns: list[str] = list(self.all_steps.columns)

    """
#    @profile
    #@typechecked
    def process_step(self,interval_index: int):

        if self.enable_timer: exec_step = datetime.now(timezone.utc)

        # type hints
        tool_needed: bool
        tool_available: bool
        tool_id: uuid.UUID
        operator_needed: bool
        operator_available: bool
        operator_id: uuid.UUID
        wait_needed: bool
        wait_available: bool                
        chain_needed: bool
        tool_locked: npt.NDArray[np.int16]
        operator_locked: npt.NDArray[np.int16]
        _no_intervals_step: float
        no_intervals_step: int
        same_day_needed: bool
        is_same_day: bool
        previous_id: int
        current_step: bool

        #step_columns: list[str] = list(self.all_steps.columns)
        #step_values_array: np.ndarray = self.all_steps.values

        #for step_index, step in self.all_steps.iterrows(): # iterrows or iloc+squeeze is terrible here
        # putting all needed row elements into a dict for better readability is much slower as well
        # use iat and use it directly in the code for fast response
        # alternative is convert to numpy array; gives same speed so far

        #no_steps: int = len(self.all_steps)
        #for step_index in range(no_steps):

        for step_index, step_values in enumerate(self.all_steps.values):
        #for step_index, step_values in enumerate(step_values_array):

            # process step if not blocked
            #if self.all_steps['block'].iat[step_index]:
            if step_values[self.step_columns.index('block')]:
                continue

            # process step if not fully scheduled
            #if not self.all_steps['time_remaining'].iat[step_index] > timedelta(minutes=0):
            if not step_values[self.step_columns.index('time_remaining')] > timedelta(minutes=0):            
                continue

            # process step if interval is equal or after earliest_date       
            #if not self.all_steps['earliest_date'].iat[step_index] <= self.intervals[interval_index]:
            if not step_values[self.step_columns.index('earliest_date')] <= self.intervals[interval_index]:
                continue          

            #tool_needed = self.all_steps['tool_needed'].iat[step_index]
            tool_needed = step_values[self.step_columns.index('tool_needed')]
            tool_available = False
            tool_id = uuid.UUID(int=0)
            #operator_needed = self.all_steps['operator_needed'].iat[step_index]
            operator_needed = step_values[self.step_columns.index('operator_needed')]
            operator_available = False
            operator_id = uuid.UUID(int=0)

            wait_needed = not tool_needed and not operator_needed
            wait_available = False
                
            #chain_needed = self.all_steps['chain_needed'].iat[step_index]
            chain_needed = step_values[self.step_columns.index('chain_needed')]
                
            # disable chaining without strict prioritization
            if chain_needed and not self.strict_prioritization:
                chain_needed = False

            # all needed time intervals for step
            #no_intervals_step = np.int64(np.ceil(self.all_steps['time_remaining'].iat[step_index] / self.time_interval))
            _no_intervals_step = np.ceil(step_values[self.step_columns.index('time_remaining')] / self.time_interval).item()
            no_intervals_step = int(_no_intervals_step)

            if tool_needed:

                # check if a resource was locked for the step
                tool_locked = np.where(self.tool_lock[:,0] == step_index)[0] # all found indexes

                if tool_locked.size: # if numpy found a locked resource for step
                    tool_id = self.tool_lock[tool_locked[0],1]
                    tool_available = True
                else: # if no lock, search for a qualified resource

                    #qualified_resources = self.all_steps['qualified_tools'].iat[step_index]
                    qualified_resources = step_values[self.step_columns.index('qualified_tools')]

                    tool_available, tool_id = self.check_resource_availability(False,interval_index,step_index,no_intervals_step,qualified_resources)

                    # check chain requirements if appropriate
                    if tool_available and chain_needed:
                        tool_available = self.check_chain_availability(False,interval_index,step_index,no_intervals_step,tool_id)                                   

            # skip operator search if no tool available
            if operator_needed and (tool_needed == tool_available):

                # check if a resource was locked for the step
                operator_locked = np.where(self.operator_lock[:,0] == step_index)[0] # all found indexes

                if operator_locked.size: # if numpy found a locked resource for step
                    operator_id = self.operator_lock[operator_locked[0],1]
                    operator_available = True
                else: # if no lock, search for a qualified resource

                    #qualified_resources = self.all_steps['qualified_operators'].iat[step_index]
                    qualified_resources = step_values[self.step_columns.index('qualified_operators')]

                    operator_available, operator_id = self.check_resource_availability(True,interval_index,step_index,no_intervals_step,qualified_resources)

                    # check chain requirements if appropriate
                    if operator_available and chain_needed:
                        operator_available = self.check_chain_availability(True,interval_index,step_index,no_intervals_step,operator_id)                                                

            # Require same day processing or not, based on recipe option       
            #same_day_needed = self.all_steps['same_day_needed'].iat[step_index]        
            same_day_needed = step_values[self.step_columns.index('same_day_needed')]
            is_same_day = False

            # check if all needed intervals are on the same day and in case of business hours enabled, before the end_time
            if same_day_needed:
            
                is_same_day = True
            
                # if last_interval is beyond schedule period
                if (interval_index+no_intervals_step-1) >= len(self.intervals):
                    is_same_day = False
                else:
                    first_date = self.intervals[interval_index].date()
                    last_interval = self.intervals[interval_index+no_intervals_step-1]

                    if self.business_block_enable and last_interval.time() >= self.daily_end_time.time():
                        is_same_day = False
                
                    if last_interval.date() != first_date:
                        is_same_day = False                

            if wait_needed:
            
                wait_available = True

                if self.business_block_enable:

                    if self.intervals[interval_index].time() >= self.daily_end_time.time(): # exclude time intervals after end time
                        wait_available = False

                    if self.intervals[interval_index].time() < self.daily_start_time.time(): # exclude time intervals before start time
                        wait_available = False

                if not self.week_day_flags[self.intervals[interval_index].isoweekday()-1]: # exclude time intervals in de-selected week days
                    wait_available = False                                    

            # if next step in sheet needs to wait for present step then temporarily block remaining steps
            #if not self.all_steps['dependency_needed'].iat[step_index]:
            if not step_values[self.step_columns.index('dependency_needed')]:
                
                #steps_from_same_sheet = self.all_steps['header_id'] == self.all_steps['header_id'].iat[step_index]
                steps_from_same_sheet = self.all_steps['header_id'] == step_values[self.step_columns.index('header_id')]

                #last_step_in_sheet = self.all_steps[steps_from_same_sheet].index[-1]
                last_step_in_sheet = steps_from_same_sheet.index[-1]

                if step_index < last_step_in_sheet:
                    start = step_index + 1
                    stop = last_step_in_sheet + 1
                    self.all_steps['block'].iloc[start:stop].values[:] = True                                   

            # Only proceed if needed resources are available and same_day requirement fulfilled
            if ((tool_needed == tool_available) & (operator_needed == operator_available) & (same_day_needed == is_same_day)) & (wait_needed == wait_available):
                
                #previous_id = self.all_steps['previous_id'].iat[step_index]
                #current_step = self.all_steps['dependency_needed'].iat[step_index]
                previous_id = step_values[self.step_columns.index('previous_id')]
                current_step = step_values[self.step_columns.index('dependency_needed')]

                # Only proceed if dependencies are fulfilled
                if self.check_dependencies(interval_index,step_index,previous_id,current_step):
                    self.schedule_interval_for_step(interval_index,step_index,tool_needed,tool_id,operator_needed,operator_id)

                    # release any block on remaining steps
                    #steps_from_same_sheet = self.all_steps['header_id'] == self.all_steps['header_id'].iat[step_index]
                    steps_from_same_sheet = self.all_steps['header_id'] == step_values[self.step_columns.index('header_id')]
                    last_step_in_sheet = self.all_steps[steps_from_same_sheet].index[-1]
                    start = step_index + 1
                    stop = last_step_in_sheet + 1
                    self.all_steps['block'].iloc[start:stop].values[:] = False            

        if self.enable_timer: self.time_elapsed += datetime.now(timezone.utc) - exec_step                                     
    """

    #@typechecked
    def process_strict_prioritization(self) -> bool:

        if self.strict_prioritization:
            self.selected_id_index += 1
             
            if self.selected_id_index < len(self.selected_ids):
                self._all_steps = pd.concat([self._all_steps,self.all_steps],ignore_index=True) # copy newly made steps
                select_next_runsheet = self._all_steps['header_id'] == self.selected_ids[self.selected_id_index]
                self.all_steps = self._all_steps[select_next_runsheet] # keep only next runsheet
                self.all_steps_np = self.all_steps.to_numpy()
                deselect_next_runsheet = self._all_steps['header_id'] != self.selected_ids[self.selected_id_index]
                self._all_steps = self._all_steps[deselect_next_runsheet] # remove next runsheet from copy
                return True
            else:
                self._all_steps = pd.concat([self._all_steps,self.all_steps],ignore_index=True) # copy newly made steps
                return False

        return False

    """
    #@typechecked
    def check_resource_availability(self,resource_type: bool,interval_index: int,step_index: int,no_intervals_step: int, qualified_resources: list[uuid.UUID]) -> tuple[bool,uuid.UUID]:

        resource_available: bool = False
        resource_id: uuid.UUID = uuid.UUID(int=0)
        qualified_resources_np: npt.NDArray[np.generic] = np.array(qualified_resources)

        if not resource_type: # tool
            resource_load_np = self.tool_load_np
            resource_load_max_np = self.tool_load_max_np
            resources_ids_np = self.tool_ids_np
            resource_lock = self.tool_lock
            #qualified_resources_np = np.array(self.all_steps['qualified_tools'].iat[step_index])
        else: # operator
            resource_load_np = self.operator_load_np
            resource_load_max_np = self.operator_load_max_np
            resources_ids_np = self.operator_ids_np
            resource_lock = self.operator_lock
            #qualified_resources_np = np.array(self.all_steps['qualified_operators'].iat[step_index])

        if resource_load_max_np[interval_index].any():

            # make comparison to see if all needed intervals are available
            df1: npt.NDArray[np.bool_] = resource_load_np[interval_index:interval_index + no_intervals_step]
            df2: npt.NDArray[np.bool_] = resource_load_max_np[interval_index:interval_index + no_intervals_step]
            comparison_all: npt.NDArray[np.bool_] = (~df1 & df2).all(axis=0)

            available: npt.NDArray[np.generic] = resources_ids_np[comparison_all]
            available_and_qualified: npt.NDArray[np.generic] = np.intersect1d(available, qualified_resources_np)

            if len(available_and_qualified):
                first_index: uuid.UUID = available_and_qualified[0]

                resource_lock_index = np.where(resource_lock[:,1] == first_index)[0][0]
                lock: int = resource_lock[resource_lock_index,0]

                # also check if resource is unlocked or locked by same step
                if lock == -1 or lock == step_index:
                    resource_id = first_index                                      
                    resource_available = True 

        return resource_available, resource_id
    """

    """
    #@typechecked
    def check_chain_availability(self,resource_type: bool,interval_index: int,step_index: int,no_intervals_step:int,resource_id: uuid.UUID) -> bool:

        chain_available: bool = True

        if not resource_type: # tool
            resource_ids = self.tool_ids
            resource_load_np = self.tool_load_np
            resource_load_max_np = self.tool_load_max_np
            resource_ids_np = self.tool_ids_np
            resource_needed = 'tool_needed'
            qualified_resources = 'qualified_tools'
        else: # operator
            resource_ids = self.operator_ids
            resource_load_np = self.operator_load_np
            resource_load_max_np = self.operator_load_max_np
            resource_ids_np = self.operator_ids_np
            resource_needed = 'operator_needed'
            qualified_resources = 'qualified_operators'

        start_index: int = interval_index
        stop_index: int = start_index + no_intervals_step

        # place current step into copy of load dataframe
        resource_id_np = np.where(resource_ids == resource_id) # return type is tuple; cannot do cython type hint
        resource_load_np_copy: npt.NDArray[np.bool_] = resource_load_np.copy()
        resource_load_np_copy[start_index:stop_index,resource_id_np] = True

        # assess resource requirements of any other steps in chain

        intervals_length: int = len(self.intervals)

        for chain_index, chain_step in self.all_steps.iloc[step_index+1:].iterrows():

            chain_index = cast(int, chain_index) # convert hashable | None output from pandas to int

            # stop if runsheet had no more steps
            if chain_step['previous_id'] == 0:
                break

            _no_intervals_chain: float = np.ceil(chain_step['time_remaining'] / self.time_interval)
            no_intervals_chain: int = int(_no_intervals_chain)
            start_index = stop_index
            stop_index = start_index + no_intervals_chain

            if start_index > intervals_length or stop_index > intervals_length:
                chain_available = False
                break

            # first check if chain fails on same_day_needed
            if chain_step['same_day_needed']:

                is_same_day: bool = True

                # if stop_index is beyond schedule period
                if stop_index >= intervals_length:
                    is_same_day = False

                # if start_index is beyond schedule period
                elif start_index >= intervals_length:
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
            if chain_step[resource_needed]:

                qualified_resources_chain = chain_step[qualified_resources]
                qualified_resources_np_chain = np.array(qualified_resources_chain)

                df1 = resource_load_np_copy[start_index:stop_index]
                df2 = resource_load_max_np[start_index:stop_index]
                comparison_all = (~df1 & df2).all(axis=0)

                available = resource_ids_np[comparison_all]
                available_and_qualified = np.intersect1d(available, qualified_resources_np_chain)

                if len(available_and_qualified):
                    first_index: uuid.UUID = available_and_qualified[0]

                    # if resources available for chained step, place it in copy of load dataframe
                    resource = np.where(resource_ids == first_index)

                    resource_load_np_copy[start_index:stop_index,resource] = True
                else:                               
                    chain_available = False
                    break

            # stop if chained step has chain function disabled
            if not chain_step['chain_needed']:
                break

            chain_index += 1

        return chain_available
    """

    """
    #@typechecked
    def check_dependencies(self,interval_index: int,step_index: int, previous_id: int, current_step: bool) -> bool:
       
        dependencies_oke: bool = True # assume preceding steps have finished processing
                    
        if not previous_id == 0: # zero means first step, so no dependency
            previous_step = self.all_steps['dependency_needed'].iat[step_index-1]

            # if previous step is false then dependency is on previous step
            if not previous_step:

                # If previous job still has time remaining that has not been scheduled                 
                time_remaining = self.all_steps['time_remaining'].iat[step_index-1]
                        
                if time_remaining > timedelta(minutes=0):
                    dependencies_oke = False

                # if previous step has been fully scheduled, but end date is after start date of current step
                stop = self.all_steps['stop'].iat[step_index-1]

                if stop >= self.intervals[interval_index] + self.time_interval:
                    dependencies_oke = False
            # if current_step and previous is true then dependency is on previous step or
            # earlier step without dependence_needed or no dependency at all because there is no
            # earlier step without dependence_needed
            elif current_step:

                # previous steps in all_steps, possibly including other runsheets
                previous_steps = self.all_steps.iloc[0:step_index]

                # find last instance of a step with previous_id=0
                first_step_mask = previous_steps['previous_id'] == 0
                last_index: Hashable | None = previous_steps[first_step_mask].last_valid_index()

                # previous steps from current runsheet only
                if last_index is not None:
                    previous_steps = previous_steps.iloc[cast(int, last_index):]

                # find last instance with no dependence_needed
                false_mask = previous_steps['dependency_needed'] == False                            
                last_index = previous_steps[false_mask].last_valid_index()

                    # if last_index exists, dependency is last_index; otherwise no dependency
                if last_index is not None:
                    # If previous job still has time remaining that has not been scheduled                 
                    time_remaining = self.all_steps['time_remaining'].iat[cast(int, last_index)]
                        
                    if time_remaining > timedelta(minutes=0):
                        dependencies_oke = False

                    # if previous step has been fully scheduled, but end date is after start date of current step
                    stop = self.all_steps['stop'].iat[cast(int, last_index)]

                    if stop >= self.intervals[interval_index] + self.time_interval:
                        dependencies_oke = False

            # if not current_step but previous is true then dependency is on all previous steps
            # adjacent to current step with dependency_needed is true
            else:
                # previous steps in all_steps, possibly including other runsheets
                previous_steps = self.all_steps.iloc[0:step_index]
                previous_steps[::-1] # reverse dataframe

                # find last instance of a step with no dependence_needed
                first_step_mask = previous_steps['dependency_needed'] == False
                first_index: Hashable | None = previous_steps[first_step_mask].first_valid_index()

                # previous steps that current step is dependent on

                dependent_steps: pd.DataFrame = pd.DataFrame(columns=previous_steps.keys())

                if not first_index is None:
                    dependent_steps = previous_steps.iloc[cast(int, first_index)+1:]

                for i in range(len(dependent_steps)):
                    # If previous job still has time remaining that has not been scheduled                 
                    time_remaining = dependent_steps['time_remaining'].iloc[i]
                        
                    if time_remaining > timedelta(minutes=0):
                        dependencies_oke = False

                    # if previous step has been fully scheduled, but end date is after start date of current step
                    stop = dependent_steps['stop'].iloc[i]

                    if stop >= self.intervals[interval_index] + self.time_interval:
                        dependencies_oke = False

        return dependencies_oke
    """

    """
    #@typechecked
    def schedule_interval_for_step(self,interval_index: int,step_index: int,tool_needed: bool,tool_id: uuid.UUID,operator_needed: bool,operator_id: uuid.UUID):

        # view not available due to pandas shenanigans, so copy it; iat is faster than iloc here
        step = {}
        step['start'] = self.all_steps['start'].iat[step_index]
        step['stop'] = self.all_steps['stop'].iat[step_index]
        step['tool_id'] = self.all_steps['tool_id'].iat[step_index]
        step['operator_id'] = self.all_steps['operator_id'].iat[step_index]
        step['time_remaining'] = self.all_steps['time_remaining'].iat[step_index]
        step['duration'] = self.all_steps['duration'].iat[step_index]

        # Set start time if the job had not been scheduled yet
        #if self.all_steps['time_remaining'].iat[step_index] == self.all_steps['duration'].iat[step_index]:
        if step['time_remaining'] == step['duration']:

            # convert interval date to utc for storage in database
            timestamp = self.intervals[interval_index].timestamp()
            interval_date_utc = datetime.fromtimestamp(timestamp,timezone.utc)

            step['start'] = interval_date_utc

            # put locks on resources
            if tool_needed:
                tool_lock_index = np.where(self.tool_lock[:,1] == tool_id)[0][0]
                self.tool_lock[tool_lock_index,0] = step_index

            if operator_needed:
                operator_lock_index = np.where(self.operator_lock[:,1] == operator_id)[0][0]
                self.operator_lock[operator_lock_index,0] = step_index

        # Add resources needed for job to loading dataframe for current time interval
        if tool_needed:
            step['tool_id'] = tool_id
            index = self.tool_ids.index(tool_id)
            self.tool_load_np[interval_index][index] = True

        if operator_needed:
            step['operator_id'] = operator_id
            index = self.operator_ids.index(operator_id)
            self.operator_load_np[interval_index][index] = True

        # Reduce time_remaining for the time interval that was scheduled
        step['time_remaining'] = step['time_remaining'] - self.time_interval

        # If step has finished in current time interval then set end time
        if step['time_remaining'] == timedelta(minutes=0):

            # convert interval date to utc for storage in database
            timestamp = self.intervals[interval_index].timestamp()
            interval_date_utc = datetime.fromtimestamp(timestamp,timezone.utc)

            step['stop'] = interval_date_utc + self.time_interval

            # remove locks on resources for next time interval
            if tool_needed:
                tool_lock_index = np.where(self.tool_lock[:,1] == tool_id)[0][0]
                self.tool_lock[tool_lock_index,0] = -1

            if operator_needed:
                operator_lock_index = np.where(self.operator_lock[:,1] == operator_id)[0][0]
                self.operator_lock[operator_lock_index,0] = -1

        self.all_steps['start'].iat[step_index] = step['start']
        self.all_steps['stop'].iat[step_index] = step['stop']
        self.all_steps['tool_id'].iat[step_index] = step['tool_id']
        self.all_steps['operator_id'].iat[step_index] = step['operator_id']
        self.all_steps['time_remaining'].iat[step_index] = step['time_remaining']
    """

    # get list of category parents, if present
    #@typechecked
    def get_category_tree(self,category_name: str) -> list[uuid.UUID]:

        tree: list[uuid.UUID] = []
        df = self.categories.copy() # shorter notation
        
        # find id of category that was defined in the step
        category_search_result = df.loc[df['name'] == category_name,'id']

        if not len(category_search_result):
            return tree

        category_id = category_search_result.item()

        tree.append(category_id)

        index = 0
        while not self.exit.is_set():
            
            # value of parent_id for current category_id
            parent_id = df.loc[df['id'] == category_id,'parent_id'].item()

            # sanity check
            index += 1
            if index >= 100:
                break

            if parent_id: # if category has parent (not zero)
                tree.append(parent_id)
                category_id = parent_id
                continue
            else:
                break

        return tree

    # get list of resources qualified for elements in category tree
    #@typechecked
    def get_qualified_resources(self,tree: list[uuid.UUID], object_type: int) -> list[uuid.UUID]:

        qualified: list[uuid.UUID] = []

        if not len(self.qualifications):
            return qualified

        df = self.qualifications[self.qualifications['object_type'] == object_type] # shorter notation
      
        for branch in tree:

            if self.exit.is_set():
                break

            # get id of resource with requested qualification
            qualified_items = df.loc[df['category_id'] == branch,'object_id']

            if not qualified_items.empty: # if items present, add to list
                qualified.extend(qualified_items.tolist())

        return qualified

    #@typechecked
    def convert_weekdays(self,week_days: int) -> str:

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
