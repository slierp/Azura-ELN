from django.urls import path
from .views import GetScheduleCreationView, EditPriorityListView
from .views import CreateScheduleView, ClearScheduleView, StopSignalView, EditItemView
from .views import DeleteItemView, AddItemView, GetRecurringUpdateView, EditRecurringUpdateView, UpdateScheduleView
from .views import GetScheduleDataView, GetScheduleEventLog, ClearScheduleEventLog, EventFeed
from django.conf import settings

urlpatterns = [
    path('get-schedule-creation-settings', GetScheduleCreationView.as_view()),
    path('edit-priority-list', EditPriorityListView.as_view()),
    path('create-schedule', CreateScheduleView.as_view()),
    path('stop-signal-scheduling', StopSignalView.as_view()),
    path('clear-schedule', ClearScheduleView.as_view()),
    path('edit-schedule-item', EditItemView.as_view()),
    path('delete-schedule-item', DeleteItemView.as_view()),
    path('add-schedule-item', AddItemView.as_view()),
    path('get-recurring-update', GetRecurringUpdateView.as_view()),
    path('edit-recurring-update', EditRecurringUpdateView.as_view()),
    path('update-schedule', UpdateScheduleView.as_view()),
    path('get-schedule-data', GetScheduleDataView.as_view()),
    path('get-event-log-data', GetScheduleEventLog.as_view()),
    path('clear-event-log-data', ClearScheduleEventLog.as_view()), 
    path('ical-feed', EventFeed()),      
]