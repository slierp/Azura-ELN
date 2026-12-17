import django
django.setup()
from django.conf import settings
import random
import signal
import sys

# Prompt 17 §7: this module swallowed its errors with bare `except:` and
# printed nothing. The mule has no HTTP surface to answer with, so every
# failure it survives now goes to the scheduler's logger ("azura.scheduling") -
# the same stream utils.py, services.py and locks.py use.
import logging

# Prompt 17 §6: `apscheduler.exceptions` does not exist in the pinned
# apscheduler==3.11.3 (`requirements.txt`) - that module is APScheduler 4.x.
# With the old import line this module could not be imported at all, so the uwsgi
# mule died at startup and the recurring update never fired (the silent failure
# docs/schedule-jobs.md §1.2 Q2 warns about, caused by code rather than by a
# misconfigured host). `JobLookupError` lives in `apscheduler.jobstores.base`
# in every 3.x release; `apscheduler.schedulers.base` re-exports it.
from apscheduler.jobstores.base import JobLookupError
from scheduling.models import RecurringAutomaticUpdate, SchedulingEventLog
from scheduling.services import UpdateProcess
from apscheduler.schedulers.background import BackgroundScheduler
import time
from datetime import datetime, timezone, timedelta

logger = logging.getLogger("azura.scheduling")

updater = UpdateProcess() # shared single worker for updating the schedule
check_missed_update = True

### Re-start recurring updater ###
def perform_update():

    if updater.is_alive():
        return

    try:
        django.db.connections.close_all() # child processes need to start new connections
        recur_instance = RecurringAutomaticUpdate.objects.get(pk=1)
    except RecurringAutomaticUpdate.DoesNotExist:
        return
    # Prompt 17 §7: was a bare `except:` - a database outage was silently
    # ignored here too; it now propagates to run()'s per-cycle guard, which
    # logs it and keeps the loop alive.

    form = {}    
    form['update_now'] = True
    form['include_ongoing'] = recur_instance.include_ongoing
    form['clear_all'] = recur_instance.clear_all
    form['clear_old'] = recur_instance.clear_old

    try:
        recur_instance.save() # update last_update field
        updater.__init__(form)
        updater.start()
    except Exception:
        logger.exception("mule could not start the recurring update")
        return

    # Prompt 17 §6: `last_run` is stamped only once the child is actually
    # running - it is the "ran" record the missed-update check reads, and a
    # failed start must not look like a run. (`recur_instance.save()` above
    # bumps the `auto_now` edit stamp; this is the separate one.)
    RecurringAutomaticUpdate.objects.filter(pk=1).update(last_run=datetime.now(timezone.utc))

# run update after unexpected delay but pretend the update time was as it was supposed to be
def perform_delayed_update(update_date):

    if updater.is_alive():
        return

    try:
        django.db.connections.close_all() # child processes need to start new connections
        recur_instance = RecurringAutomaticUpdate.objects.get(pk=1)
    except RecurringAutomaticUpdate.DoesNotExist:
        return

    form = {}    
    form['update_now'] = False
    form['update_date'] = update_date
    form['include_ongoing'] = recur_instance.include_ongoing
    form['clear_all'] = recur_instance.clear_all
    form['clear_old'] = recur_instance.clear_old

    try:
        recur_instance.save() # update last_update field
        updater.__init__(form)
        updater.start()
    except Exception:
        logger.exception("mule could not start the delayed recurring update")
        return

    # Prompt 17 §6: see perform_update - stamp only after a successful start.
    RecurringAutomaticUpdate.objects.filter(pk=1).update(last_run=datetime.now(timezone.utc))

def check_updates():

    try:
        django.db.connections.close_all() # child processes need to start new connections
        recur_instance = RecurringAutomaticUpdate.objects.get(pk=1)

        # cull scheduling logbook to within time limit
        time_limit = datetime.now(timezone.utc) - timedelta(days=14)
        SchedulingEventLog.objects.filter(last_event__lt=time_limit).delete()         
    except RecurringAutomaticUpdate.DoesNotExist:
        return

    try: # remove any previous job
        background_scheduler.remove_job('perform_update')
    except JobLookupError:
        pass

    if not recur_instance.enable:
        return

    # Prompt 17 §6: week_days=0 is the model default - an admin who enables
    # the recurring update without setting days must get a logged no-op, not
    # an unexpected full clear. The old code built day_of_week='' and
    # apscheduler's CronTrigger raised ValueError; that propagated out of
    # check_updates() and killed run()'s only loop (uwsgi respawned the mule -
    # an unbounded restart loop with no record). Values above 127 carry bits
    # past Sunday: the day_names index below raises IndexError on them
    # (week_days=128 measured). Both shapes now return before any job is
    # scheduled; the job removed above stays removed, so a bad mask schedules
    # nothing until an admin fixes it - no unexpected clear either way.
    if recur_instance.week_days == 0:
        logger.warning("recurring update enabled with week_days=0; no days selected - skipping")
        return

    if recur_instance.week_days > 127:
        logger.error("recurring update week_days=%r is out of range (0-127) - skipping",
                     recur_instance.week_days)
        return

    # convert binary number representing week days to list of booleans
    binary_list = bin(recur_instance.week_days)
    reverse_list = binary_list[-1:1:-1]
    # Prompt 17 §6: pad to the full seven-day cycle. The missed-update check
    # below indexes `reverse_list[update_today.weekday()]`, and a mask shorter
    # than seven characters (the default week_days=31 gives five) raised
    # IndexError on any Saturday or Sunday check - the feature died silently
    # on weekends.
    reverse_list = reverse_list.ljust(7, '0')

    week_days = ''
    day_names = ['mon','tue','wed','thu','fri','sat','sun'] # apscheduler has sunday = 0 so switch to names
    for i,x in enumerate(reverse_list):

        if not x == '1':
            continue
        
        if len(week_days):
            week_days += ','

        week_days += day_names[i]

    if hasattr(settings,'DELAY_SEED'):
        random.seed(settings.DELAY_SEED)

    random_delay = random.randint(0,59)

    # add job with unique delay for each node, so they don't run all at the same time
    background_scheduler.add_job(perform_update, 'cron', id='perform_update', replace_existing=True,
                        coalesce=True,max_instances=1,day_of_week=week_days,hour=recur_instance.update_time.hour,
                        minute=0,second=random_delay)

    # for a single time after start-up, check if update was missed on the same day due to power-down
    global check_missed_update

    if not check_missed_update:
        return

    check_missed_update = False

    # check if update was supposed to happen earlier today and if not done, do it now
    now = datetime.now(timezone.utc)

    # insert time when update should have been done
    update_today = now.replace(hour=recur_instance.update_time.hour,minute=0,second=random_delay,microsecond=0,tzinfo=timezone.utc)

    # Prompt 17 §6: `reverse_list` holds one **character** per day, so the mask
    # test is a comparison with '1'. The old `if not reverse_list[...]:` was
    # dead code - `'0'` is a non-empty string, hence truthy - so "no update
    # planned today" never returned and the catch-up below ran on days the mask
    # excludes: an update enabled for Mon-Fri (week_days=31, `'1111100'`) still
    # asked "was today's update missed?" every Saturday and Sunday.
    if reverse_list[update_today.weekday()] != '1': # if no update planned today then leave
        return

    # Prompt 17 §6: and only a moment that has already passed can have been
    # missed. `check_updates()` runs at mule start and then every three hours,
    # so this path is reached on every boot and deploy; when the boot is
    # *earlier* than today's planned time, `last_ran` (the previous run) is by
    # definition more than ten minutes before `update_today`, and the old code
    # fired a "delayed" update hours early. Worse, it fired with `update_date`
    # in the future, which makes `run_update` count items that have not
    # finished yet as "should be finished" and reschedule their sheets.
    if update_today > now:
        return

    # Prompt 17 §6: read the "ran" stamp, falling back to the edit stamp for a
    # row that has never run (rows written before `last_run` existed keep
    # today's semantics until the first run stamps it).
    last_ran = recur_instance.last_run or recur_instance.last_update
    time_diff = last_ran - update_today

    # do update if last update delay is longer than 10 minutes
    if time_diff.total_seconds() < -600:
        time.sleep(random_delay)
        perform_delayed_update(update_today)

def run():

    while True:    
        # Prompt 17 §6/§7: `check_updates()` used to be called bare. Anything
        # unexpected - a database outage, the old week_days=0 CronTrigger
        # ValueError - propagated out of run() and uwsgi respawned the mule:
        # an unbounded restart loop with no record. Each cycle is now fenced;
        # an unexpected failure is logged and the loop keeps going.
        try:
            check_updates()
        except Exception:
            logger.exception("mule check_updates failed; continuing")

        time.sleep(10800) # check settings every three hours

# start background scheduler running in memory
background_scheduler_settings = {
    'apscheduler.job_defaults.coalesce': 'true',
    'apscheduler.job_defaults.max_instances': '1',
    'apscheduler.timezone': 'UTC',
}
background_scheduler = BackgroundScheduler(background_scheduler_settings)
background_scheduler.start()


# Prompt 15 §3: uwsgi stops and reloads mules with SIGTERM/SIGINT (`die-on-term`
# and `worker-reload-mercy` in uwsgi/uwsgi.ini). Without a handler the mule dies
# on the default disposition and any `UpdateProcess` child it had forked is
# orphaned - it keeps scheduling with no one left to stop it. The handler below
# asks the child to stop cooperatively (the `exit` event its loops poll), gives
# it a short window to finish the interval it is in, shuts the in-memory
# apscheduler down, and only then exits. A child that ignores the event is
# orphaned anyway - cooperative stop is the only stop this design has - but the
# normal path now terminates cleanly instead of leaking.
def _shutdown_mule(signum, frame):
    try:
        updater.shutdown() # sets the exit event the child polls
    except Exception:
        pass

    try:
        if updater.is_alive():
            updater.join(timeout=5) # cooperative; the child checks the event per interval
    except Exception:
        pass

    try:
        background_scheduler.shutdown(wait=False)
    except Exception:
        pass

    sys.exit(0)


signal.signal(signal.SIGTERM, _shutdown_mule)
signal.signal(signal.SIGINT, _shutdown_mule)

# command only needed when running mule as a script for testing
#check_updates()
