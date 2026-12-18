from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status
from rest_framework.exceptions import APIException, ParseError, NotFound, AuthenticationFailed
import jwt
from django.core.exceptions import ValidationError
from django.db import transaction
from shared.views import check_authentication, check_authentication_staff, authentication_failed

# Prompt 17 §4.3: the prefix mapping behind prompt 12's prefix restriction;
# see the guard comments in GetScheduleCreationView / EditPriorityListView.
from shared.utils import get_prefix_list
from runsheets.models import Header, Step

# Prompt 12 s2: the scheduler's read of `Header.state` is what makes the value mean
# anything outside the runsheets app, so it names the state instead of spelling `1`.
from runsheets.enums import HeaderState
from runsheets.serializers import HeaderSerializer
from itertools import chain
from scheduling.models import (
    ScheduleCreationSettings,
    ToolItem,
    WaitItem,
    RecurringAutomaticUpdate,
    SchedulingEventLog,
    SchedulingPriorityItem,
    bump_schedule_last_update,
)
from shared.models import User
from scheduling.serializers import (
    ScheduleCreationSerializer,
    RecurringUpdateSerializer,
    SchedulingEventLogSerializer,
    SchedulingPriorityItemSerializer,
    ToolItemSerializer,
    WaitItemSerializer,
)
from scheduling.utils import WorkerProcess
from scheduling.services import UpdateProcess

# Prompt 15 §3: the fail-fast cross-process probe (defects C16, C17). The authority
# is the child-side lock in `WorkerProcess.run_scheduling`; this only spares the
# deployment the work of starting a child that would immediately skip the run.
from scheduling.locks import scheduler_run_in_progress
from resources.serializers import ToolSerializer
from resources.models import Tool
from django.core.paginator import Paginator, PageNotAnInteger, EmptyPage
from datetime import datetime, UTC
import logging
import uuid

# Prompt 17 §7: the bare `except:` families of this module, narrowed. Same
# vocabulary as `runsheets/views/_base.py` (prompt 12 §6) and
# `resources/views.py` (prompt 10 §5), so the three apps agree on what a guard
# can actually produce. A database outage is no longer reported as "log in
# again" or "not found"; it propagates as a 500. The narrowing was chosen so
# that **no status code changes for any input** - every pinned answer of
# `tests/test_scheduling_contract.py` (the anonymous wall, the ordinary-user
# and staff matrices, the ical-feed shapes) stays byte-for-byte; see
# docs/schedule-jobs.md §7 for the one class of change that does happen: a
# database error during a lookup now answers 500 instead of the route's
# 404/401 wording, which is the point of the exercise.

# `check_authentication` re-raises with a bare `raise`, so a session with no
# cookie reaches the view as `RuntimeError('No active exception to re-raise')`
# and an expired or undecodable token as a `jwt.PyJWTError` subclass. That is
# the whole set; the hand-built 401 of `authentication_failed()` stays the
# answer for all of them (shared/views.py:32-50).
AUTH_ERRORS = (jwt.PyJWTError, RuntimeError)

# An id lookup: only "this value cannot name a row" becomes the route's pinned
# 404. `DoesNotExist` is that, and so are the `ValidationError`/`ValueError`/
# `TypeError` Django raises when the value is not even a valid pk - the empty
# dict a bodyless request leaves behind, or `"A"` against a UUID column.
LOOKUP_ERRORS = (ValidationError, ValueError, TypeError)

logger = logging.getLogger("azura.scheduling")

# code for calendar feed
from django_ical.views import ICalFeed
from django.conf import settings
from urllib.parse import urlparse
from shared.models import Globals
from django.core.cache import cache

# Prompt 18 §1.1: the shared credential is compared in constant time.
from django.utils.crypto import constant_time_compare

# Prompt 18 §1.4: the cached credential is invalidated when the Globals row
# is written, so a rotation through `edit-globals` takes effect immediately.
from django.db.models.signals import post_delete, post_save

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
FEED_PASSWORD_CACHE_KEY = "feed_password"

# Prompt 18 §1.4: the read-through TTL. The old accessor queried the row on
# every read and refreshed the cache as a side effect - a calendar client
# polling the feed cost one Globals query per request, and the cached copy
# was never read back. Now the cache is the first read: a hit costs no query,
# a miss costs one and is stored for the TTL below. Rotation through
# `edit-globals` does not wait for the TTL - the receiver wired under the
# accessor deletes the key on every Globals write - so the TTL only bounds
# credential changes that bypass the ORM (direct SQL) and the staleness a
# cached copy can have in the per-process LocMemCache.
FEED_PASSWORD_CACHE_TTL_SECONDS = 30


def get_feed_password():
    """The iCal feed password, read through a short-TTL read-through cache.

    Cache hit -> the cached value, no query. Miss -> one `Globals` query, the
    value cached for `FEED_PASSWORD_CACHE_TTL_SECONDS`, and the value
    returned. An empty password is a legitimate cached value: `cache.get`
    answers `''` (not `None`) for it, so the fail-closed "feed is not
    enabled" branch in `EventFeed.__call__` is reached without a query while
    the value stays empty. Whatever the ORM raises on a miss (DoesNotExist,
    database errors) propagates to the caller unchanged, so the exception
    handling - and therefore every response body and status code - stays as
    it was.
    """
    cached = cache.get(FEED_PASSWORD_CACHE_KEY)
    if cached is not None:
        return cached

    globals_instance = Globals.objects.get(pk=1)
    cache.set(FEED_PASSWORD_CACHE_KEY, globals_instance.ical_password, FEED_PASSWORD_CACHE_TTL_SECONDS)
    return globals_instance.ical_password


def _invalidate_feed_password_cache(sender, **kwargs):
    """Prompt 18 §1.4: keep the cached credential in step with the row.

    `edit-globals` writes through the ORM, so a rotation - or a deletion of
    the row - drops the cached value immediately instead of leaving running
    processes accepting the old password "until restart" (S13's fourth
    complaint). Connected explicitly below rather than via stacked
    `@receiver` decorators, so exactly these two signals and this one sender
    are wired. A Globals write that happens before this module is imported (a
    management command that never loads the URLconf) is covered by the TTL.
    """
    cache.delete(FEED_PASSWORD_CACHE_KEY)


post_save.connect(_invalidate_feed_password_cache, sender=Globals)
post_delete.connect(_invalidate_feed_password_cache, sender=Globals)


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
        except AUTH_ERRORS:
            return authentication_failed(request)

        check_authentication_staff(payload)

        settings_serializer_data = {}

        try:
            settings_query = ScheduleCreationSettings.objects.get(pk=1)
            settings_serializer = ScheduleCreationSerializer(settings_query)
            settings_serializer_data = settings_serializer.data
        except ScheduleCreationSettings.DoesNotExist:
            # Prompt 17 §7: was a bare `except:` - a database outage was
            # reported as "no settings". Only the missing row is expected.
            pass

        # Prompt 18 §1.5: an empty `Globals.ical_password` (the column's
        # default) makes the iCal feed deny every request - fail-closed, the
        # safe reading, but it also means the feature is silently off. This
        # staff endpoint owns the schedule settings, so it is the natural
        # place to say so. Server-side log only: a client-visible warning
        # would be a response-shape change, which prompts/18 §0 gates behind
        # approval. A missing Globals row warns the same way; a database
        # error propagates, like the settings query above.
        try:
            feed_password = get_feed_password()
        except Globals.DoesNotExist:
            logger.warning("ical feed disabled: no Globals row (pk=1)")
        else:
            if not feed_password:
                logger.warning("ical feed disabled: Globals.ical_password is unset")

        # Prompt 17 §4.3: a restricted session may not read (or prioritise) a
        # sheet outside its prefix - placing one in the priority list would
        # leak its title or code through this endpoint's `priority_list`, and
        # the `headers` list below already carries code/prefix/name.
        # `get_prefix_list` maps the `acc` claim to the letters it selects,
        # the same mapping prompt 12's routes use through
        # `require_prefix_allowed` (`runsheets/views/_base.py:98`); `None`
        # means unrestricted. The category-level restriction of prompt 09 is a
        # separate mechanism, enforced on the runsheets read paths; the prefix
        # is the claim-based one this app can check without a category walk
        # (docs/schedule-jobs.md §4).
        prefix_list = get_prefix_list(payload["acc"]) if payload["res"] else None

        # get priority list headers
        priority_list_query = SchedulingPriorityItem.objects.order_by("order")
        if prefix_list is not None:
            priority_list_query = priority_list_query.filter(header_id__prefix__in=prefix_list)
        priority_list_data = list(priority_list_query.values_list("header_id", flat=True))

        # get active headers
        headers = Header.objects.filter(state=HeaderState.ACTIVE).order_by("activation_date")
        if prefix_list is not None:
            headers = headers.filter(prefix__in=prefix_list)

        # remove headers where all steps are completed
        headers_list = list(headers.values_list("id", flat=True))
        query = Step.objects.filter(header_id__in=headers_list).filter(operator_stop__length__lt=1)
        incomplete_steps = list(query.values_list("header_id", flat=True))
        headers = headers.filter(id__in=incomplete_steps)

        # sort by requested priority
        prioritized_headers = list(
            chain(headers.filter(priority=2), headers.filter(priority=1), headers.filter(priority=0))
        )

        # limit amount of results
        del prioritized_headers[50:]

        # run headers through serializer to get standard data format
        header_serializer = HeaderSerializer(prioritized_headers, many=True)
        header_data = header_serializer.data

        # limit included header information in case of runsheet access restrictions
        # do not do it in query because serializer will not digest it
        keys = ["id", "code", "prefix", "name", "priority", "activation_date"]

        for header in header_data:
            unwanted = set(header) - set(keys)
            for unwanted_key in unwanted:
                del header[unwanted_key]

        response = Response()
        response.status_code = 200
        response.data = {
            "settings": settings_serializer_data,
            "headers": header_data,
            "priority_list": priority_list_data,
        }

        return response


class EditPriorityListView(APIView):
    def put(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        check_authentication_staff(payload)

        selected_ids = []

        try:
            for _, request_id in enumerate(request.data["selected_ids"]):  # convert to uuid
                selected_ids.append(uuid.UUID(request_id))
        except (KeyError, TypeError, ValueError):
            # Prompt 17 §7: was a bare `except:` - the pinned 'Invalid input!'
            # now covers only the input shapes it can actually come from: a
            # missing key, a non-iterable body, a malformed UUID string.
            raise ParseError("Invalid input!") from None

        if not len(selected_ids):
            raise ParseError("No experiment sheets selected!")

        if not (len(set(selected_ids)) == len(selected_ids)):
            raise ParseError("Experiment sheet list contains duplicates! Only one instance allowed!")

        # Prompt 17 §4.3: a restricted session may not prioritise a sheet it
        # cannot see - the placement would then be readable back through
        # `get-schedule-creation-settings` (title, code, prefix). Same refusal
        # vocabulary and message as prompt 12's prefix guard
        # (`runsheets/views/_base.py::require_prefix_allowed`).
        prefix_list = get_prefix_list(payload["acc"]) if payload["res"] else None
        if prefix_list is not None and selected_ids:
            visible_ids = set(Header.objects.filter(prefix__in=prefix_list).values_list("id", flat=True))
            if any(selected_id not in visible_ids for selected_id in selected_ids):
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        # Prompt 17 §4/§7: delete + inserts are one logical operation. The old
        # code deleted the whole list first and inserted row by row; a failure
        # part-way (an invalid row, or - with migration 0002 - a unique-
        # constraint violation) left the user with an empty list and no way to
        # see which row failed. One transaction makes the replacement atomic;
        # the row-by-row serializer validation stays (it is the pinned refusal
        # shape).
        with transaction.atomic():
            SchedulingPriorityItem.objects.all().delete()

            # update any previous items in priority list or add new ones
            for index, selected_id in enumerate(selected_ids):
                form = {}
                form["header_id"] = selected_id
                form["order"] = index

                serializer = SchedulingPriorityItemSerializer(data=form)

                if serializer.is_valid():
                    serializer.save()
                else:
                    raise APIException(str(serializer.errors))

        return Response(status=status.HTTP_200_OK)


class CreateScheduleView(APIView):
    def put(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        check_authentication_staff(payload)

        worker = get_worker()

        if worker.is_alive():
            raise APIException("Work on schedule is already ongoing!")

        # Prompt 15 §3: a run may be going on in another uwsgi worker or in the mule;
        # the probe answers with the same shape as the in-process guard above, so the
        # frontend sees one "already ongoing" signal no matter where the work runs.
        if scheduler_run_in_progress():
            raise APIException("Work on schedule is already ongoing!")

        ### 1. try to save settings ###

        form_data = request.data

        form = {}  # only allow listed keys to be overwritten
        keys = [
            "start_time",
            "end_time",
            "week_days",
            "schedule_duration",
            "schedule_start_now",
            "schedule_start",
            "strict_prioritization",
            "business_block",
            "replace_existing",
        ]

        for key in keys:
            if key in form_data:
                form[key] = form_data[key]

        # Prompt 17 §5: the equal-bounds convention. `business_block=True` with
        # `start_time == end_time` would make `process_resources` disable every
        # interval - the scheduler would produce an empty schedule with no
        # error. The view already forces the block off for that combination;
        # `read_schedule_settings` agrees (`business_block_enable` requires
        # start_time != end_time). The convention is "equal bounds mean no
        # restriction", documented in docs/schedule-jobs.md §5.
        if form["start_time"] == form["end_time"]:
            form["business_block"] = False

        # Prompt 17 §7: the `locals()` trick around a bare `except:` is gone -
        # only the missing settings row is expected, and a database outage now
        # propagates instead of silently scheduling without saved settings.
        instance = ScheduleCreationSettings.objects.filter(pk=1).first()
        if instance is not None:
            serializer = ScheduleCreationSerializer(instance, data=form, partial=True)
        else:
            serializer = ScheduleCreationSerializer(data=form, partial=True)

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        ### 2. try to start scheduling work in the background ###

        # get priority list headers
        priority_list_query = SchedulingPriorityItem.objects.order_by("order")
        priority_headers_list = list(priority_list_query.values_list("header_id", flat=True))

        if not serializer.data["replace_existing"]:  # remove header_ids for scheduling if they should not be replaced
            delete_list = []
            for priority_id in priority_headers_list:
                tool_count = ToolItem.objects.filter(step_id__header_id=priority_id).filter(user_booking=False).count()
                wait_count = WaitItem.objects.filter(step_id__header_id=priority_id).filter(user_booking=False).count()

                if tool_count + wait_count:
                    delete_list.append(priority_id)

            for priority_id in delete_list:
                priority_headers_list.remove(priority_id)

        if not len(priority_headers_list):
            raise APIException("No experiment sheets available from priority list to add to the schedule!")

        form = {}
        form["selected_ids"] = priority_headers_list

        try:
            worker.__init__(form)
        except Exception:
            # Prompt 17 §7: was a bare `except:` - the pinned refusal stays,
            # but the cause is now in the log instead of nowhere.
            logger.exception("worker initialization failed")
            raise APIException("Schedule initialization was not successful!") from None

        try:
            worker.start()
        except Exception:
            logger.exception("worker start failed")
            raise APIException("Schedule work was not successful!") from None

        return Response(status=status.HTTP_200_OK)


class StopSignalView(APIView):
    def get(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        check_authentication_staff(payload)

        # Prompt 15 §3: the shutdown event only reaches a child this process
        # started - `self.exit` is an inherited mp.Event, so a run started in
        # another uwsgi worker cannot be signalled from here (prompt 17 §3:
        # the advisory lock is what fences the run across processes, and the
        # stop signal's consistency story is in docs/schedule-jobs.md §3).
        worker = get_worker()
        updater = get_updater()

        if worker.is_alive() or updater.is_alive():
            error = False
            try:
                worker.shutdown()
            except Exception:
                error = True
                logger.exception("could not signal the scheduler worker to stop")

            try:
                updater.shutdown()
            except Exception:
                error = True
                logger.exception("could not signal the schedule updater to stop")

            if error:
                raise APIException("Sending shutdown signal was not successful!")

        return Response(status=status.HTTP_200_OK)


class ClearScheduleView(APIView):
    def put(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        check_authentication_staff(payload)

        if get_worker().is_alive():
            raise APIException("Work on schedule is ongoing!")

        # Prompt 17 §3: a run in progress writes its items back in one
        # transaction at the end; clearing mid-run could delete rows the run
        # is about to write - or be overwritten by it. The in-process guard
        # above only sees this worker's child; the advisory lock sees the
        # whole deployment (fail-open probe, same shape as create-schedule).
        if scheduler_run_in_progress():
            raise APIException("Work on schedule is ongoing!")

        form = request.data
        clear_switch = form["clear_switch"]
        filter_date = datetime.now(UTC)

        if clear_switch == 0:  # clear all
            tool_items = ToolItem.objects.all()
            wait_items = WaitItem.objects.all()
        elif clear_switch == 1:  # clear items
            if form["clear_upcoming_items"]:
                if form["include_user_bookings"]:
                    tool_items = ToolItem.objects.filter(start__gte=filter_date)
                    wait_items = WaitItem.objects.filter(start__gte=filter_date)
                else:
                    tool_items = ToolItem.objects.filter(start__gte=filter_date).filter(user_booking=False)
                    wait_items = WaitItem.objects.filter(start__gte=filter_date).filter(user_booking=False)

            if form["clear_past_items"]:
                if form["include_user_bookings"]:
                    tool_items = ToolItem.objects.filter(stop__lte=filter_date)
                    wait_items = WaitItem.objects.filter(stop__lte=filter_date)
                else:
                    tool_items = ToolItem.objects.filter(stop__lte=filter_date).filter(user_booking=False)
                    wait_items = WaitItem.objects.filter(stop__lte=filter_date).filter(user_booking=False)

        elif clear_switch == 2:  # clear runsheet code items
            filter_code = form["clear_runsheet_code"]
            tool_items = ToolItem.objects.filter(step_id__header_id__code=filter_code)
            wait_items = WaitItem.objects.filter(step_id__header_id__code=filter_code)
        else:
            raise ParseError("Improper clear schedule command!")

        # Prompt 17 §2.3: the two DELETEs are one logical operation; wrapped so
        # a failure part-way cannot leave tools cleared and waits not. What
        # each `clear_switch` deletes is documented in docs/schedule-jobs.md
        # §2.3 - note that switches 0 and 2 delete user bookings too, by
        # design (the body's `include_user_bookings` flag only gates switch 1).
        with transaction.atomic():
            tool_items.delete()
            wait_items.delete()

        return Response(status=status.HTTP_200_OK)


class EditItemView(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        # only allow edit if user owns item or if controller
        try:
            item_id = request.data["id"]
            object_type = request.data["object_type"]

            if object_type == 0 or object_type == 1:
                item_instance = ToolItem.objects.get(id=item_id)
            elif object_type == 2:
                item_instance = WaitItem.objects.get(id=item_id)
        except (KeyError, ToolItem.DoesNotExist, WaitItem.DoesNotExist, *LOOKUP_ERRORS):
            # Prompt 17 §7: was a bare `except:` - a database outage was
            # reported as "not found". A missing key, a malformed id and a
            # missing row all keep the pinned 404; a database error propagates.
            # (The tuple is concatenated rather than nested: an except clause
            # cannot nest tuples, so `LOOKUP_ERRORS` stays the single source.)
            raise NotFound("Schedule item not found!") from None

        try:
            user_instance = User.objects.get(id=payload["id"])
        except User.DoesNotExist:
            raise NotFound("User not found!") from None

        # Prompt 18 §2.2: the old comparison `payload['id'] != item.user_id`
        # set the JWT's string claim against a UUID column, which Python
        # answers "unequal" for every input - so a non-staff user could not
        # edit even their own booking (fail-closed, but broken). Both sides
        # are normalised to strings now; the refusal status (DRF
        # AuthenticationFailed -> 403) and wording are unchanged. An item
        # with no owner is nobody's to edit unless staff.
        if not user_instance.is_staff:
            owner = item_instance.user_id
            if owner is None or str(owner) != str(payload["id"]):
                raise AuthenticationFailed("Not owner of item and not a controller!")

        # Prompt 18 §2.3: prefix restriction on the write path (same guard
        # and vocabulary as AddItemView).
        prefix_list = get_prefix_list(payload["acc"]) if payload["res"] else None
        if prefix_list is not None and item_instance.step_id.header_id.prefix not in prefix_list:
            raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        form = {}  # only allow listed keys to be overwritten
        keys = ["id", "start", "stop", "object_id"]

        for key in keys:
            if key in request.data:
                form[key] = request.data[key]

        if object_type == 0 or object_type == 1:
            serializer = ToolItemSerializer(item_instance, data=form, partial=True)
        elif object_type == 2:
            serializer = WaitItemSerializer(item_instance, data=form, partial=True)

        if serializer.is_valid():
            # Prompt 18 §2.4: validate the effective (post-edit) interval - a
            # body may carry only `object_id` (a move to another tool), in
            # which case the times are the instance's and the edit is fine
            # (today such a body crashes with a KeyError -> HTML 500). An
            # omitted bound falls back to the instance's; a body that ends up
            # without two real instants, or with a start that is not before
            # the stop, is the route's invalid-time refusal, not a crash.
            # (An explicit null bound never reaches here - the serializer
            # rejects it first, as it always did.)
            start = serializer.validated_data.get("start", item_instance.start)
            stop = serializer.validated_data.get("stop", item_instance.stop)
            if start is None or stop is None or start >= stop:
                raise APIException("Invalid start/stop times!")

            serializer.save()
            # Prompt 18 §2.7: see AddItemView.
            bump_schedule_last_update()
        else:
            raise APIException(str(serializer.errors))

        return Response(serializer.data, status=status.HTTP_200_OK)


class DeleteItemView(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        # only allow edit if user owns item or if controller
        try:
            item_id = request.data["id"]
            object_type = request.data["object_type"]

            if object_type == 0 or object_type == 1:
                item_instance = ToolItem.objects.get(id=item_id)
            elif object_type == 2:
                item_instance = WaitItem.objects.get(id=item_id)
        except (KeyError, ToolItem.DoesNotExist, WaitItem.DoesNotExist, *LOOKUP_ERRORS):
            # Prompt 17 §7: see EditItemView - same narrowing, same pinned 404.
            raise NotFound("Schedule item not found!") from None

        try:
            user_instance = User.objects.get(id=payload["id"])
        except User.DoesNotExist:
            raise NotFound("User not found!") from None

        # Prompt 18 §2.2: same string-vs-UUID fix and same refusal wording as
        # EditItemView; status codes preserved (403 for a non-owner).
        if not user_instance.is_staff:
            owner = item_instance.user_id
            if owner is None or str(owner) != str(payload["id"]):
                raise AuthenticationFailed("Not owner of item or controller!")

        # Prompt 18 §2.3: prefix restriction on the write path (same guard
        # and vocabulary as AddItemView).
        prefix_list = get_prefix_list(payload["acc"]) if payload["res"] else None
        if prefix_list is not None and item_instance.step_id.header_id.prefix not in prefix_list:
            raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        item_instance.delete()
        # Prompt 18 §2.7: see AddItemView.
        bump_schedule_last_update()

        return Response(status=status.HTTP_200_OK)


class AddItemView(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        try:
            user_instance = User.objects.get(id=payload["id"])
        except User.DoesNotExist:
            raise NotFound("User not found!") from None

        form = {}  # only allow listed keys to be added
        keys = ["start", "stop", "object_type", "object_id", "code", "user_booking", "previous_id"]

        for key in keys:
            if key in request.data:
                form[key] = request.data[key]

        if form["user_booking"]:
            form["user_id"] = payload["id"]
            form["user_booking"] = True
        elif user_instance.is_staff:
            # Prompt 18 §2: a staff non-user booking has no owner. The old
            # `form['user_id'] = 0` failed the serializer's UUID validation
            # (`0` is not a UUID), so this branch answered the route's
            # `APIException(str(serializer.errors))` 500 on every attempt -
            # staff could not make non-user bookings through this endpoint at
            # all. NULL is what the column means by "no owner" (the model
            # comment: "some items will have an owner, some will not").
            form["user_id"] = None
            form["user_booking"] = False
        else:
            raise ParseError("Not allowed to make non-user booking as non-controller!")

        step = Step.objects.filter(header_id__code=form["code"]).filter(previous_id=form["previous_id"]).first()

        try:
            form["step_id"] = step.id
        except (KeyError, AttributeError):
            # Prompt 17 §7: was a bare `except:` - a missing 'code' key in the
            # body and a missing step both keep the pinned 404; a database
            # error now propagates instead of answering "not found".
            raise NotFound("Experiment sheet and/or step not found!") from None

        # Prompt 18 §2.3: a restricted session may not book a step outside
        # its prefixes - the claim-based restriction prompts 12/17 enforce on
        # the read paths, applied here to the write path with the same
        # refusal vocabulary as `runsheets/views/_base.py::require_prefix_allowed`
        # (importing that module would pull the whole runsheets view package
        # in, so the guard is repeated - prompt 17's reason). The step's 404
        # above stays first. The category-level half stays deferred
        # (docs/schedule-jobs.md §8).
        prefix_list = get_prefix_list(payload["acc"]) if payload["res"] else None
        if prefix_list is not None and step.header_id.prefix not in prefix_list:
            raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        object_type = request.data["object_type"]

        if object_type == 0 or object_type == 1:
            serializer = ToolItemSerializer(data=form, partial=True)
        elif object_type == 2:
            serializer = WaitItemSerializer(data=form, partial=True)

        if serializer.is_valid():
            # Prompt 18 §2.4: `start`/`stop` are nullable on the model, but the
            # serializers reject an explicit null ("This field may not be
            # null.") - what used to crash was a body that *omits* a bound:
            # `validated_data['start']` raised KeyError -> HTML 500. Omitted
            # bounds are now the route's own invalid-time refusal. A row the
            # scheduler would silently skip (`start >= end`, the "sanity check"
            # in process_resources) is refused at write time instead.
            start = serializer.validated_data.get("start")
            stop = serializer.validated_data.get("stop")
            if start is None or stop is None or start >= stop:
                raise APIException("Invalid start/stop times!")

            serializer.save()
            # Prompt 18 §2.7: the `last_update` stamp the UI polls - one
            # statement, after the write (see models.py for why not signals).
            bump_schedule_last_update()
        else:
            raise APIException(str(serializer.errors))

        return Response(serializer.data, status=status.HTTP_200_OK)


class GetRecurringUpdateView(APIView):
    def get(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        check_authentication_staff(payload)

        try:
            instance = RecurringAutomaticUpdate.objects.get(pk=1)
            serializer = RecurringUpdateSerializer(instance)
        except RecurringAutomaticUpdate.DoesNotExist:
            # Prompt 17 §7: was a bare `except:` - the pinned empty 200 stays
            # for the missing row; a database outage now propagates.
            return Response(status=status.HTTP_200_OK)

        return Response(serializer.data, status=status.HTTP_200_OK)


class EditRecurringUpdateView(APIView):
    def put(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        check_authentication_staff(payload)

        # Prompt 17 §7: the `locals()` trick around a bare `except:` is gone -
        # only the missing row is expected; a database outage propagates.
        instance = RecurringAutomaticUpdate.objects.filter(pk=1).first()
        if instance is not None:
            serializer = RecurringUpdateSerializer(instance, data=request.data, partial=True)
        else:
            serializer = RecurringUpdateSerializer(data=request.data, partial=True)

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        return Response(status=status.HTTP_200_OK)


class UpdateScheduleView(APIView):
    def put(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        check_authentication_staff(payload)

        updater = get_updater()

        if get_worker().is_alive() or updater.is_alive():
            raise APIException("Work on schedule is already ongoing!")

        # Prompt 15 §3: the recurring mule or another worker may already be running
        # the update; same refusal shape as the in-process guard above.
        if scheduler_run_in_progress():
            raise APIException("Work on schedule is already ongoing!")

        form_data = request.data

        form = {}  # only allow listed keys to be used
        keys = ["update_now", "update_date", "include_ongoing", "update_clear_all"]

        for key in keys:
            if key in form_data:
                form[key] = form_data[key]

        form["clear_old"] = 0  # turn off clearing of old items
        form["clear_all"] = form["update_clear_all"]

        # date has different format because it does not pass through serializer like in create schedule
        if not form["update_now"]:
            form["update_date"] = form["update_date"].split(".")[0]
            form["update_date"] = datetime.strptime(form["update_date"], "%Y-%m-%dT%H:%M:%S")

        try:
            updater.__init__(form)
            updater.start()
        except Exception:
            # Prompt 17 §7: was a bare `except:` - the pinned refusal stays,
            # the cause goes to the log. (`update_now`/`update_date`/
            # `update_clear_all` KeyErrors above stay HTML 500, as pinned.)
            logger.exception("could not start the schedule update")
            raise APIException("Starting work on schedule update was not successful!") from None

        return Response(status=status.HTTP_200_OK)


class GetScheduleDataView(APIView):
    def get(self, request):

        try:
            check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        try:
            settings = ScheduleCreationSettings.objects.get(pk=1)
            setting_serializer = ScheduleCreationSerializer(settings)
        except ScheduleCreationSettings.DoesNotExist:
            raise APIException("No schedule created yet!") from None

        # Prompt 17 §7: the N+1 of prompt 15 (C4) - every serialised item walks
        # `step_id.header_id` (name/prefix/code) and, for tool items, `object_id`
        # (tool_name/area/object_type) through `AbstractItem`/`ToolItem`
        # properties. One JOIN per queryset replaces the per-row queries; the
        # response shape is unchanged (the contract test pins the keys).
        tool_items = ToolItem.objects.select_related("step_id__header_id", "object_id").order_by(
            "step_id__header_id__code"
        )
        tool_item_serializer = ToolItemSerializer(tool_items, many=True)

        wait_items = WaitItem.objects.select_related("step_id__header_id").order_by("step_id__header_id__code")
        wait_item_serializer = WaitItemSerializer(wait_items, many=True)

        time = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")

        tools = Tool.objects.filter(active=True).filter(object_type=0).order_by("name")
        tool_serializer = ToolSerializer(tools, many=True)

        operators = Tool.objects.filter(active=True).filter(object_type=1).order_by("name")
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
        except AUTH_ERRORS:
            return authentication_failed(request)

        page_number = request.data["page_number"]
        page_size = request.data["page_size"]

        events = SchedulingEventLog.objects.order_by("-last_event")

        paginator = Paginator(events, page_size)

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
        # Prompt 17 §7: the envelope `{'data', 'num_pages'}` is the same shape
        # runsheets uses (runsheets/views/headers.py:392), and the out-of-range
        # answer (last page) is preserved - pinned by
        # tests/test_scheduling_contract.py::test_get_event_log_data_with_pagination.
        response = Response({"data": event_serializer.data, "num_pages": paginator.num_pages})
        response.status = status.HTTP_200_OK

        return response


class ClearScheduleEventLog(APIView):
    def get(self, request):
        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        check_authentication_staff(payload)

        # Prompt 17 §7: the single DELETE is already atomic - no transaction
        # needed, and a run writing its error row cannot interleave *inside*
        # it; the row is either before the clear (gone) or after it (kept).
        # The race analysis is in docs/schedule-jobs.md §7.
        events = SchedulingEventLog.objects.all()
        events.delete()

        return Response(status=status.HTTP_200_OK)


class EventFeed(ICalFeed):
    # http://localhost:8000/api/ical-feed?password

    product_id = "AZURA ical feed"
    timezone = "UTC"
    file_name = "event.ics"

    def __call__(self, request, *args, **kwargs):
        self.request = request

        parse_result = urlparse(request.get_full_path())  # retrieve password from url query
        query_password = parse_result.query

        if not query_password:
            raise NotFound("No password entered!")

        try:  # lazy read - used to be a module-level query at import time (B7 / C33)
            ical_password = get_feed_password()
        except Globals.DoesNotExist:
            # Prompt 17 §7: was a bare `except:` - a database outage was
            # reported as "settings unavailable". Only the missing row is
            # expected; a database error now propagates as a 500 (the pinned
            # HTML-500 shape of this route is unchanged either way).
            raise NotFound("Calendar feed settings unavailable!") from None

        if not ical_password:
            raise NotFound("Calendar feed is not enabled!")

        # Prompt 18 §1.1: constant-time comparison of the shared secret
        # (S13). The arrival path - the entire query string, no `password=`
        # prefix stripped - and every refusal status above are the frozen
        # contract; only the comparison is new.
        if constant_time_compare(query_password, ical_password):
            return super().__call__(request, *args, **kwargs)

        raise AuthenticationFailed("Incorrect password!")

    def items(self):
        # Prompt 17 §7 (the N+1 prompt 15 quantified, completed on the feed):
        # every method below walks `step_id.header_id` (`prefix`/`code`/`name`)
        # and `step_id` (`previous_id`), and for tool items `object_id`
        # (`object_type`/`tool_name`/`area`) - three SELECTs per event without
        # the join, two querysets regardless of the event count with it. Same
        # fix as `GetScheduleDataView`; the feed's response is unchanged.
        return list(
            chain(
                ToolItem.objects.select_related("step_id__header_id", "object_id").order_by("-start"),
                WaitItem.objects.select_related("step_id__header_id").order_by("-start"),
            )
        )

    def item_guid(self, item):
        return f"{item.id}{settings.DOMAIN}"

    def item_title(self, item):

        if item.object_type < 2:
            return "{}".format(item.prefix + str(item.code) + " #" + str(item.previous_id + 1) + " " + item.tool_name)

        return "{}".format(item.prefix + str(item.code) + " #" + str(item.previous_id + 1) + " Wait")

    def item_description(self, item):
        return "Owner: " + item.name

    def item_start_datetime(self, item):
        return item.start

    def item_end_datetime(self, item):
        return item.stop

    def item_link(self, item):
        if settings.DOMAIN == "localhost:4200":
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
