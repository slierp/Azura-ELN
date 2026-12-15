from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status
from rest_framework.exceptions import APIException, ParseError, NotFound, AuthenticationFailed
from shared.views import check_authentication, check_authentication_staff, authentication_failed
from runsheets.models import Header, Step

# Prompt 12 s2: the scheduler's read of `Header.state` is what makes the value mean
# anything outside the runsheets app, so it names the state instead of spelling `1`.
from runsheets.enums import HeaderState
from runsheets.serializers import HeaderSerializer
from itertools import chain
from scheduling.models import ScheduleCreationSettings, ToolItem, WaitItem, RecurringAutomaticUpdate, SchedulingEventLog, SchedulingPriorityItem
from shared.models import User
from scheduling.serializers import ScheduleCreationSerializer, RecurringUpdateSerializer,\
   SchedulingEventLogSerializer, SchedulingPriorityItemSerializer, ToolItemSerializer, WaitItemSerializer
from scheduling.utils import WorkerProcess
from scheduling.services import UpdateProcess
# Prompt 15 §3: the fail-fast cross-process probe (defects C16, C17). The authority
# is the child-side lock in `WorkerProcess.run_scheduling`; this only spares the
# deployment the work of starting a child that would immediately skip the run.
from scheduling.locks import scheduler_run_in_progress
from resources.serializers import ToolSerializer
from resources.models import Tool
from django.core.paginator import Paginator, PageNotAnInteger, EmptyPage
from datetime import datetime, timezone
import uuid

# code for calendar feed
from django_ical.views import ICalFeed
from django.conf import settings
from urllib.parse import urlparse
from shared.models import Globals
from django.core.cache import cache

# B7 / C33 fix (prompts/02-phase-1-settings.md SS6.2): this module used to run
#   try:
#       globals_instance = Globals.objects.get(pk=1)
#       cache.set('feed_password', globals_instance.ical_password)
#   except:
#       pass
# at import time. Consequences: a database hit before the app was ready (hidden by the
# bare except, so it failed silently), one extra query per imported module per uwsgi
# worker, and a feed password frozen at process start - rotating it needed a restart.
# The cached value was never even read back: EventFeed.__call__ queried the DB itself.
# It is now read on demand through the accessor below, which keeps the cache warm.
FEED_PASSWORD_CACHE_KEY = 'feed_password'


def get_feed_password():
    """Read the iCal feed password from the single Globals row, on demand (no import I/O).

    Refreshes the cache key on every read, so anything that later wants the cached value
    without a query can use cache.get(FEED_PASSWORD_CACHE_KEY). Whatever the ORM raises
    (DoesNotExist, database errors) propagates to the caller unchanged, so the exception
    handling - and therefore every response body and status code - stays as it was.
    """
    globals_instance = Globals.objects.get(pk=1)
    cache.set(FEED_PASSWORD_CACHE_KEY, globals_instance.ical_password)
    return globals_instance.ical_password


# Prompt 15 §2/§3 (defects C16, C17, C33): `worker` and `updater` used to be plain
# module-level singletons, constructed at import of this module - which happens in
# every uwsgi worker and in the mule. Construction performs no I/O (mp.Process
# __init__ + an Event), so this is not a startup hazard, but a module global has
# three costs the accessors below remove: the instance existed before the first
# request could justify it, nothing stopped a second process from starting its own
# copy of the same work (now fenced by the advisory lock in `scheduling/locks.py`,
# probed here before a child is started), and the identity of "the" worker was
# spread across every view as a bare name. One instance per process, created on
# first use, reached through `get_worker()` / `get_updater()`.
import threading

_worker_singleton: WorkerProcess | None = None
_updater_singleton: UpdateProcess | None = None
_singleton_lock = threading.Lock()


def get_worker() -> WorkerProcess:
    """The one `WorkerProcess` this process is allowed to start.

    Refuses to create a second instance: the first call builds it, every later
    call returns the same object, and the `is_alive()` guards in the views plus
    the cross-process lock mean a run that is already going on anywhere in the
    deployment cannot be started again beside it.
    """
    global _worker_singleton
    with _singleton_lock:
        if _worker_singleton is None:
            _worker_singleton = WorkerProcess()
        return _worker_singleton


def get_updater() -> UpdateProcess:
    """The one `UpdateProcess` this process is allowed to start (see `get_worker`)."""
    global _updater_singleton
    with _singleton_lock:
        if _updater_singleton is None:
            _updater_singleton = UpdateProcess()
        return _updater_singleton

class GetScheduleCreationView(APIView):

    def get(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        settings_serializer_data = {}

        try:
            settings_query = ScheduleCreationSettings.objects.get(pk=1)
            settings_serializer = ScheduleCreationSerializer(settings_query)
            settings_serializer_data = settings_serializer.data
        except:
            pass

        # get priority list headers
        priority_list_query = SchedulingPriorityItem.objects.order_by('order')
        priority_list_data = list(priority_list_query.values_list('header_id', flat=True))

        # get active headers
        headers = Header.objects.filter(state=HeaderState.ACTIVE).order_by('activation_date')

        # remove headers where all steps are completed
        headers_list = list(headers.values_list('id', flat=True))
        query = Step.objects.filter(header_id__in=headers_list).filter(operator_stop__length__lt=1)
        incomplete_steps = list(query.values_list('header_id', flat=True))
        headers = headers.filter(id__in=incomplete_steps)

        # sort by requested priority
        prioritized_headers = list(chain(headers.filter(priority=2), headers.filter(priority=1), headers.filter(priority=0)))

        # limit amount of results
        del prioritized_headers[50:]

        # run headers through serializer to get standard data format
        header_serializer = HeaderSerializer(prioritized_headers, many=True) 
        header_data = header_serializer.data

        # limit included header information in case of runsheet access restrictions
        # do not do it in query because serializer will not digest it
        keys = ['id','code','prefix','name','priority','activation_date']

        for header in header_data:
            unwanted = set(header) - set(keys)
            for unwanted_key in unwanted: del header[unwanted_key]

        response = Response()
        response.status_code = 200
        response.data = {
            "settings": settings_serializer_data,
            "headers": header_data,
            "priority_list": priority_list_data
        }

        return response

class EditPriorityListView(APIView):

    def put(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        selected_ids = []

        try:
            for index, request_id in enumerate(request.data['selected_ids']): # convert to uuid
                selected_ids.append(uuid.UUID(request_id))
        except:
            raise ParseError('Invalid input!')

        if not len(selected_ids):
            raise ParseError('No experiment sheets selected!')   

        if not (len(set(selected_ids)) == len(selected_ids)):
            raise ParseError('Experiment sheet list contains duplicates! Only one instance allowed!') 

        SchedulingPriorityItem.objects.all().delete()

        # update any previous items in priority list or add new ones
        for index, selected_id in enumerate(selected_ids):

            form = {}
            form['header_id'] = selected_id
            form['order'] = index
                
            serializer = SchedulingPriorityItemSerializer(data=form)
            
            if serializer.is_valid():
                serializer.save()
            else:
                raise APIException(str(serializer.errors))

        return Response(status=status.HTTP_200_OK)

class CreateScheduleView(APIView):

    def put(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        worker = get_worker()

        if worker.is_alive():
            raise APIException('Work on schedule is already ongoing!')

        # Prompt 15 §3: a run may be going on in another uwsgi worker or in the mule;
        # the probe answers with the same shape as the in-process guard above, so the
        # frontend sees one "already ongoing" signal no matter where the work runs.
        if scheduler_run_in_progress():
            raise APIException('Work on schedule is already ongoing!')
        
        ### 1. try to save settings ###

        form_data = request.data

        form = {} # only allow listed keys to be overwritten
        keys = ['start_time','end_time','week_days','schedule_duration','schedule_start_now',\
            'schedule_start','strict_prioritization','business_block','replace_existing']

        for key in keys:
            if key in form_data:
                form[key] = form_data[key]

        if form['start_time'] == form['end_time']:
            form['business_block'] = False;
 
        try:
            instance = ScheduleCreationSettings.objects.get(pk=1)
        except:
            pass

        if 'instance' in locals():
            serializer = ScheduleCreationSerializer(instance, data=form, partial=True)
        else:
            serializer = ScheduleCreationSerializer(data=form, partial=True)
        
        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        ### 2. try to start scheduling work in the background ###

        # get priority list headers
        priority_list_query = SchedulingPriorityItem.objects.order_by('order')
        priority_headers_list = list(priority_list_query.values_list('header_id', flat=True))

        if not serializer.data['replace_existing']: # remove header_ids for scheduling if they should not be replaced
            
            delete_list = []
            for priority_id in priority_headers_list:
                tool_count = ToolItem.objects.filter(step_id__header_id=priority_id).filter(user_booking=False).count()
                wait_count = WaitItem.objects.filter(step_id__header_id=priority_id).filter(user_booking=False).count()

                if tool_count + wait_count:
                    delete_list.append(priority_id)

            for priority_id in delete_list:
                priority_headers_list.remove(priority_id)

        if not len(priority_headers_list):
            raise APIException('No experiment sheets available from priority list to add to the schedule!')

        form = {}
        form['selected_ids'] = priority_headers_list

        try:
            worker.__init__(form)
        except:
            raise APIException('Schedule initialization was not successful!')
        
        try:
            worker.start()
        except:
            raise APIException('Schedule work was not successful!')
            
        return Response(status=status.HTTP_200_OK)

class StopSignalView(APIView):

    def get(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        # Prompt 15 §3: the shutdown event only reaches a child this process
        # started - `self.exit` is an inherited mp.Event, so a run started in
        # another uwsgi worker cannot be signalled from here (reported for
        # prompts 16/17; the advisory lock is what fences the run, not this).
        worker = get_worker()
        updater = get_updater()

        if worker.is_alive() or updater.is_alive():
            error = False
            try:
                worker.shutdown()
            except:
                error = True
                pass

            try:
                updater.shutdown()
            except:
                error = True
                pass

            if error:
                raise APIException('Sending shutdown signal was not successful!')

        return Response(status=status.HTTP_200_OK)

class ClearScheduleView(APIView):

    def put(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        if get_worker().is_alive():
            raise APIException('Work on schedule is ongoing!')

        form = request.data
        clear_switch = form['clear_switch']
        filter_date = datetime.now(timezone.utc)

        if clear_switch == 0: # clear all
            tool_items = ToolItem.objects.all()
            wait_items = WaitItem.objects.all()
        elif clear_switch == 1: # clear items
            if form['clear_upcoming_items']:
                if form['include_user_bookings']:
                    tool_items = ToolItem.objects.filter(start__gte=filter_date)
                    wait_items = WaitItem.objects.filter(start__gte=filter_date)
                else:
                    tool_items = ToolItem.objects.filter(start__gte=filter_date).filter(user_booking=False)
                    wait_items = WaitItem.objects.filter(start__gte=filter_date).filter(user_booking=False)

            if form['clear_past_items']:
                if form['include_user_bookings']:
                    tool_items = ToolItem.objects.filter(stop__lte=filter_date)
                    wait_items = WaitItem.objects.filter(stop__lte=filter_date)
                else:
                    tool_items = ToolItem.objects.filter(stop__lte=filter_date).filter(user_booking=False)
                    wait_items = WaitItem.objects.filter(stop__lte=filter_date).filter(user_booking=False)

        elif clear_switch == 2: # clear runsheet code items
            filter_code = form['clear_runsheet_code']
            tool_items = ToolItem.objects.filter(step_id__header_id__code=filter_code)
            wait_items = WaitItem.objects.filter(step_id__header_id__code=filter_code)
        else:
            raise ParseError('Improper clear schedule command!')

        tool_items.delete()
        wait_items.delete()

        return Response(status=status.HTTP_200_OK)

class EditItemView(APIView):

    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        # only allow edit if user owns item or if controller
        try:
            item_id = request.data['id']
            object_type = request.data['object_type']

            if object_type == 0 or object_type == 1:
                item_instance = ToolItem.objects.get(id=item_id)
            elif object_type == 2:
                item_instance = WaitItem.objects.get(id=item_id)
        except:
            raise NotFound('Schedule item not found!')

        try:
            user_instance = User.objects.get(id=payload['id'])
        except:
            raise NotFound('User not found!')

        if not getattr(user_instance,'is_staff'):
            if payload['id'] != getattr(item_instance,'user_id'):
                raise AuthenticationFailed('Not owner of item and not a controller!')

        form = {} # only allow listed keys to be overwritten
        keys = ['id','start','stop','object_id']

        for key in keys:
            if key in request.data:
                form[key] = request.data[key]

        if object_type == 0 or object_type == 1:
            serializer = ToolItemSerializer(item_instance, data=form, partial=True)
        elif object_type == 2:
            serializer = WaitItemSerializer(item_instance, data=form, partial=True)
        
        if serializer.is_valid():
            if serializer.validated_data['start'] >= serializer.validated_data['stop']:
                raise APIException('Invalid start/stop times!')

            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        return Response(serializer.data, status=status.HTTP_200_OK)

class DeleteItemView(APIView):

    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        # only allow edit if user owns item or if controller
        try:
            item_id = request.data['id']
            object_type = request.data['object_type']

            if object_type == 0 or object_type == 1:
                item_instance = ToolItem.objects.get(id=item_id)
            elif object_type == 2:
                item_instance = WaitItem.objects.get(id=item_id)
        except:
            raise NotFound('Schedule item not found!')

        try:
            user_instance = User.objects.get(id=payload['id'])
        except:
            raise NotFound('User not found!')

        if not getattr(user_instance,'is_staff'):
            if payload['id'] != getattr(item_instance,'user_id'):
                raise AuthenticationFailed('Not owner of item or controller!')

        item_instance.delete()

        return Response(status=status.HTTP_200_OK)

class AddItemView(APIView):

    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        try:
            user_instance = User.objects.get(id=payload['id'])
        except:
            raise NotFound('User not found!')     

        form = {} # only allow listed keys to be added
        keys = ['start','stop','object_type','object_id','code','user_booking','previous_id']

        for key in keys:
            if key in request.data:
                form[key] = request.data[key]       

        if form['user_booking']:
            form['user_id'] = payload['id']
            form['user_booking'] = True
        elif getattr(user_instance,'is_staff'):
            form['user_id'] = 0
            form['user_booking'] = False
        else:
            raise ParseError('Not allowed to make non-user booking as non-controller!')

        step = Step.objects.filter(header_id__code=form['code']).filter(previous_id=form['previous_id']).first()
        
        try:
            form['step_id'] = step.id
        except:
            raise NotFound('Experiment sheet and/or step not found!')

        object_type = request.data['object_type']

        if object_type == 0 or object_type == 1:
            serializer = ToolItemSerializer(data=form, partial=True)
        elif object_type == 2:
            serializer = WaitItemSerializer(data=form, partial=True)

        if serializer.is_valid():
            if serializer.validated_data['start'] >= serializer.validated_data['stop']:
                raise APIException('Invalid start/stop times!')

            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        return Response(serializer.data, status=status.HTTP_200_OK)

class GetRecurringUpdateView(APIView):

    def get(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        try:
            instance = RecurringAutomaticUpdate.objects.get(pk=1)
            serializer = RecurringUpdateSerializer(instance)
        except:
            return Response(status=status.HTTP_200_OK)

        return Response(serializer.data, status=status.HTTP_200_OK)

class EditRecurringUpdateView(APIView):

    def put(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        try:
            instance = RecurringAutomaticUpdate.objects.get(pk=1)
        except:
            pass

        if 'instance' in locals():
            serializer = RecurringUpdateSerializer(instance, data=request.data, partial=True)
        else:
            serializer = RecurringUpdateSerializer(data=request.data, partial=True)

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        return Response(status=status.HTTP_200_OK)

class UpdateScheduleView(APIView):

    def put(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        updater = get_updater()

        if get_worker().is_alive() or updater.is_alive():
            raise APIException('Work on schedule is already ongoing!')

        # Prompt 15 §3: the recurring mule or another worker may already be running
        # the update; same refusal shape as the in-process guard above.
        if scheduler_run_in_progress():
            raise APIException('Work on schedule is already ongoing!')

        form_data = request.data

        form = {} # only allow listed keys to be used
        keys = ['update_now','update_date','include_ongoing','update_clear_all']

        for key in keys:
            if key in form_data:
                form[key] = form_data[key]    

        form['clear_old'] = 0 # turn off clearing of old items
        form['clear_all'] = form['update_clear_all']

        # date has different format because it does not pass through serializer like in create schedule
        if not form['update_now']:
            form['update_date'] = form['update_date'].split('.')[0]
            form['update_date'] = datetime.strptime(form['update_date'], '%Y-%m-%dT%H:%M:%S')

        try:
            updater.__init__(form)
            updater.start()
        except:
            raise APIException('Starting work on schedule update was not successful!')

        return Response(status=status.HTTP_200_OK)

class GetScheduleDataView(APIView):

    def get(self, request):

        try:
            check_authentication(request)
        except:
            return authentication_failed(request)

        try:
            settings = ScheduleCreationSettings.objects.get(pk=1)
            setting_serializer = ScheduleCreationSerializer(settings)
        except:
            raise APIException("No schedule created yet!")

        tool_items = ToolItem.objects.order_by('step_id__header_id__code')
        tool_item_serializer = ToolItemSerializer(tool_items, many=True)

        wait_items = WaitItem.objects.order_by('step_id__header_id__code')
        wait_item_serializer = WaitItemSerializer(wait_items, many=True)

        time = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        tools = Tool.objects.filter(active=True).filter(object_type=0).order_by('name')
        tool_serializer = ToolSerializer(tools, many=True)

        operators = Tool.objects.filter(active=True).filter(object_type=1).order_by('name')
        operator_serializer = ToolSerializer(operators, many=True)

        response = Response()
        response.status_code = 200
        response.data = {
            "settings": setting_serializer.data,
            "time": time,
            "items": tool_item_serializer.data + wait_item_serializer.data,
            "tools": tool_serializer.data,
            "operators": operator_serializer.data,
        }

        return response

class GetScheduleEventLog(APIView):

    def put(self, request):
        try:
            check_authentication(request)
        except:
            return authentication_failed(request)

        page_number = request.data['page_number']
        page_size = request.data['page_size']

        events = SchedulingEventLog.objects.order_by('-last_event')

        paginator = Paginator(events,page_size)

        try:
            events_page = paginator.page(page_number)
        except PageNotAnInteger:
            # If page is not an integer, deliver first page.
            events_page = paginator.page(1)
        except EmptyPage:
            # If page is out of range, deliver last page of results.
            events_page = paginator.page(paginator.num_pages)

        event_serializer = SchedulingEventLogSerializer(events_page, many=True)

        # add headers and page number information into response
        response = Response({'data': event_serializer.data,'num_pages': paginator.num_pages})
        response.status = status.HTTP_200_OK

        return response

class ClearScheduleEventLog(APIView):

    def get(self, request):
        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_staff(payload)

        events = SchedulingEventLog.objects.all()
        events.delete()

        return Response(status=status.HTTP_200_OK)
    
class EventFeed(ICalFeed):

    # http://localhost:8000/api/ical-feed?password

    product_id = 'AZURA ical feed'
    timezone = 'UTC'
    file_name = "event.ics"

    def __call__(self, request, *args, **kwargs):
        self.request = request

        parse_result = urlparse(request.get_full_path()) # retrieve password from url query
        query_password = parse_result.query

        if not query_password:
            raise NotFound('No password entered!')

        try: # lazy read - used to be a module-level query at import time (B7 / C33)
            ical_password = get_feed_password()
        except:
            raise NotFound('Calendar feed settings unavailable!')

        if not ical_password:
            raise NotFound('Calendar feed is not enabled!')

        if query_password == ical_password:
            return super(EventFeed, self).__call__(request, *args, **kwargs)
        
        raise AuthenticationFailed('Incorrect password!')

    def items(self):
        return list(chain(ToolItem.objects.all().order_by('-start'),WaitItem.objects.all().order_by('-start')))

    def item_guid(self, item):
        return "{}{}".format(item.id, settings.DOMAIN)

    def item_title(self, item):

        if item.object_type < 2:
            return "{}".format(item.prefix + str(item.code) + " #" + str(item.previous_id+1) + " " + item.tool_name)
        
        return "{}".format(item.prefix + str(item.code) + " #" + str(item.previous_id+1) + " Wait")

    def item_description(self, item):
        return "Owner: " + item.name

    def item_start_datetime(self, item):
        return item.start

    def item_end_datetime(self, item):
        return item.stop

    def item_link(self, item):
        if settings.DOMAIN == 'localhost:4200':
            return "http://" + settings.DOMAIN + "/experiments/sheet/" + str(item.code) + "/."
        
        return "https://" + settings.DOMAIN + "/en/experiments/sheet/" + str(item.code) + "/."    
    
    def item_location(self, item):
        if item.object_type < 2:
            return item.area 
        
        return ""        
           

    def item_class(self, item):
        if item.user_booking:
            return "User booking"
        
        return ""