"""The backup routes of the `runsheets` domain (prompt 06 §2).

Three domains in the order the old worker used them; `Group` and `Step` have int
primary keys, so their sequences are reset after their own domain is written.
`pre_delete` mirrors what the worker cleared first: the schedule's priority entries
and tool/wait items reference headers, groups and steps, and a restore rewrites
those tables.
"""

from scheduling.models import SchedulingPriorityItem, ToolItem, WaitItem
from shared.backup import (
    BackupAPIView,
    BackupDescriptor,
    BackupDomain,
    BackupService,
    ClearBackupEventLogViewMixin,
    ExternalBackupCreateViewMixin,
    ExternalBackupViewMixin,
    GetBackupEventLogViewMixin,
    InternalBackupViewMixin,
    RestoreBackupViewMixin,
    StatusViewMixin,
)

from .models import BackupEventLog, BackupExternal, BackupInternal, Group, Header, Step
from .serializers import (
    BackupEventLogSerializer,
    BackupExternalSerializer,
    BackupInternalSerializer,
    GroupBackupSerializer,
    HeaderCreationSerializer,
    StepBackupSerializer,
)

RUNSHEETS_BACKUP = BackupService(
    BackupDescriptor(
        scope="runsheets",
        archive_word="sheets",
        internal_model=BackupInternal,
        external_model=BackupExternal,
        event_model=BackupEventLog,
        internal_serializer=BackupInternalSerializer,
        external_serializer=BackupExternalSerializer,
        event_serializer=BackupEventLogSerializer,
        domains=(
            BackupDomain(
                file_field="headers", model=Header, serializer=HeaderCreationSerializer, integrity_ignore=("code",)
            ),
            BackupDomain(
                file_field="groups",
                model=Group,
                serializer=GroupBackupSerializer,
                pk_type=int,
                integrity_ignore=("header_id",),
                reset_sequences=(Group,),
            ),
            BackupDomain(
                file_field="steps",
                model=Step,
                serializer=StepBackupSerializer,
                pk_type=int,
                integrity_ignore=("header_id",),
                reset_sequences=(Step,),
            ),
        ),
        pre_delete=(SchedulingPriorityItem, ToolItem, WaitItem),
    )
)


class BackupStatusView(StatusViewMixin, BackupAPIView):
    service = RUNSHEETS_BACKUP


class CreateInternalBackupView(InternalBackupViewMixin, BackupAPIView):
    service = RUNSHEETS_BACKUP


class CreateExternalBackupView(ExternalBackupCreateViewMixin, BackupAPIView):
    service = RUNSHEETS_BACKUP


class ExternalBackupView(ExternalBackupViewMixin, BackupAPIView):
    """Mounted twice: `download-runsheets-external-backup` GETs, `upload-…` PUTs."""

    service = RUNSHEETS_BACKUP


class RestoreBackupView(RestoreBackupViewMixin, BackupAPIView):
    service = RUNSHEETS_BACKUP


class GetBackupEventLog(GetBackupEventLogViewMixin, BackupAPIView):
    service = RUNSHEETS_BACKUP


class ClearBackupEventLog(ClearBackupEventLogViewMixin, BackupAPIView):
    service = RUNSHEETS_BACKUP
