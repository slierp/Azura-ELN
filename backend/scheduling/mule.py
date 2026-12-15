import django
django.setup()
from django.conf import settings
import random
import signal
import sys

from scheduling.models import RecurringAutomaticUpdate, SchedulingEventLog
from scheduling.services import UpdateProcess
from apscheduler.schedulers.background import BackgroundScheduler
import time
from datetime import datetime, timezone, timedelta

updater = UpdateProcess() # shared single worker for updating the schedule
check_missed_update = True

### Re-start recurring updater ###
def perform_update():

    if updater.is_alive():
        return

    try:
        django.db.connections.close_all() # child processes need to start new connections
        recur_instance = RecurringAutomaticUpdate.objects.get(pk=1)
    except:
        return

    form = {}    
    form['update_now'] = True
    form['include_ongoing'] = recur_instance.include_ongoing
    form['clear_all'] = recur_instance.clear_all
    form['clear_old'] = recur_instance.clear_old

    try:
        recur_instance.save() # update last_update field
        updater.__init__(form)
        updater.start()
    except:
        pass  

# run update after unexpected delay but pretend the update time was as it was supposed to be
def perform_delayed_update(update_date):

    if updater.is_alive():
        return

    try:
        django.db.connections.close_all() # child processes need to start new connections
        recur_instance = RecurringAutomaticUpdate.objects.get(pk=1)
    except:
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
    except:
        pass

def check_updates():

    try:
        django.db.connections.close_all() # child processes need to start new connections
        recur_instance = RecurringAutomaticUpdate.objects.get(pk=1)

        # cull scheduling logbook to within time limit
        time_limit = datetime.now(timezone.utc) - timedelta(days=14)
        SchedulingEventLog.objects.filter(last_event__lt=time_limit).delete()         
    except:
        return

    try: # remove any previous job
        background_scheduler.remove_job('perform_update')
    except:
        pass

    if not recur_instance.enable:
        return

    # convert binary number representing week days to list of booleans
    binary_list = bin(recur_instance.week_days)
    reverse_list = binary_list[-1:1:-1]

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

    if not reverse_list[update_today.weekday()]: # if no update planned today then leave
        return

    time_diff = recur_instance.last_update - update_today

    # do update if last update delay is longer than 10 minutes
    if time_diff.total_seconds() < -600:
        time.sleep(random_delay)
        perform_delayed_update(update_today)

def run():

    while True:    
        check_updates()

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
