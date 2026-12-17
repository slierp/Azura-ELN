from django.urls import path
from .views import (
    CreateHeaderView,
    CreateRandomHeadersView,
    GetHeadersView,
    UpdateSingleHeader,
    EditHeader,
    DeleteHeader,
    ReassignHeader,
)
from .views import AddGroupView, EditGroupsView, GetRunsheetData
from .views import AddStepView, EditStepView, StartStopStepView, DeleteStep, MoveStepView, CancelStartView
from .views import AddNoteView, DeleteNoteView, GetUtilizationData, DeleteGroupView
from .services import (
    CreateInternalBackupView,
    BackupStatusView,
    RestoreBackupView,
    CreateExternalBackupView,
    ExternalBackupView,
    GetBackupEventLog,
    ClearBackupEventLog,
)

urlpatterns = [
    path("create-header", CreateHeaderView.as_view()),
    path("create-random-headers", CreateRandomHeadersView.as_view()),
    path("get-headers", GetHeadersView.as_view()),
    path("update-header", UpdateSingleHeader.as_view()),
    path("edit-header", EditHeader.as_view()),
    path("delete-header", DeleteHeader.as_view()),
    path("add-group", AddGroupView.as_view()),
    path("edit-groups", EditGroupsView.as_view()),
    path("delete-group", DeleteGroupView.as_view()),
    path("add-step", AddStepView.as_view()),
    path("edit-step", EditStepView.as_view()),
    path("startstop-step", StartStopStepView.as_view()),
    path("cancelstart-step", CancelStartView.as_view()),
    path("add-note", AddNoteView.as_view()),
    path("delete-note", DeleteNoteView.as_view()),
    path("delete-step", DeleteStep.as_view()),
    path("move-step", MoveStepView.as_view()),
    path("get-runsheet-data", GetRunsheetData.as_view()),
    path("reassign-header", ReassignHeader.as_view()),
    path("get-utilization-data", GetUtilizationData.as_view()),
    path("get-runsheets-backup-status", BackupStatusView.as_view()),
    path("create-runsheets-internal-backup", CreateInternalBackupView.as_view()),
    path("create-runsheets-external-backup", CreateExternalBackupView.as_view()),
    path("download-runsheets-external-backup", ExternalBackupView.as_view()),
    path("upload-runsheets-external-backup", ExternalBackupView.as_view()),
    path("restore-runsheets-backup", RestoreBackupView.as_view()),
    path("get-runsheets-backup-event-log-data", GetBackupEventLog.as_view()),
    path("clear-runsheets-backup-event-log-data", ClearBackupEventLog.as_view()),
]
