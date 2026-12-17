"""The backup routes of the `resources` domain (prompt 06 §2).

One descriptor: five domains, dumped in the order the old worker dumped them,
because that order is load-bearing - `ProcessRecipe` and `ToolQualification` point
at `ProcessCategory`, and the id sequences of the two int-pk tables are reset right
after their own domain is written. `pre_delete` is what a restore empties before it
writes anything; `docs/backup-subsystem.md` §3 prints the full step list.
"""

from scheduling.models import ToolItem, WaitItem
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

from .models import (
    BackupEventLog,
    BackupExternal,
    BackupInternal,
    ProcessCategory,
    ProcessRecipe,
    SampleType,
    Tool,
    ToolQualification,
)
from .serializers import (
    BackupEventLogSerializer,
    BackupExternalSerializer,
    BackupInternalSerializer,
    ProcessCategorySerializer,
    ProcessRecipeSerializer,
    SampleTypeSerializer,
    ToolQualificationSerializer,
    ToolSerializer,
)

RESOURCES_BACKUP = BackupService(
    BackupDescriptor(
        scope="resources",
        archive_word="resources",
        internal_model=BackupInternal,
        external_model=BackupExternal,
        event_model=BackupEventLog,
        internal_serializer=BackupInternalSerializer,
        external_serializer=BackupExternalSerializer,
        event_serializer=BackupEventLogSerializer,
        domains=(
            BackupDomain(
                file_field="sampletypes", model=SampleType, serializer=SampleTypeSerializer, integrity_ignore=("name",)
            ),
            BackupDomain(
                file_field="categories",
                model=ProcessCategory,
                serializer=ProcessCategorySerializer,
                integrity_ignore=("name", "parent_id"),
            ),
            BackupDomain(
                file_field="recipes",
                model=ProcessRecipe,
                serializer=ProcessRecipeSerializer,
                pk_type=int,
                integrity_ignore=("category_id",),
                reset_sequences=(ProcessRecipe,),
            ),
            BackupDomain(file_field="tools", model=Tool, serializer=ToolSerializer, integrity_ignore=("name",)),
            BackupDomain(
                file_field="qualifications",
                model=ToolQualification,
                serializer=ToolQualificationSerializer,
                pk_type=int,
                integrity_ignore=("category_id", "object_id"),
                reset_sequences=(ToolQualification,),
            ),
        ),
        # Schedule entries reference tools; a restore rewrites the tool table, so the
        # old worker removed the couplings it could not guarantee to repair.
        pre_delete=(ToolItem, WaitItem),
    )
)


class BackupStatusView(StatusViewMixin, BackupAPIView):
    service = RESOURCES_BACKUP


class CreateInternalBackupView(InternalBackupViewMixin, BackupAPIView):
    service = RESOURCES_BACKUP


class CreateExternalBackupView(ExternalBackupCreateViewMixin, BackupAPIView):
    service = RESOURCES_BACKUP


class ExternalBackupView(ExternalBackupViewMixin, BackupAPIView):
    """Mounted twice: `download-resources-external-backup` GETs, `upload-…` PUTs."""

    service = RESOURCES_BACKUP


class RestoreBackupView(RestoreBackupViewMixin, BackupAPIView):
    service = RESOURCES_BACKUP


class GetBackupEventLog(GetBackupEventLogViewMixin, BackupAPIView):
    service = RESOURCES_BACKUP


class ClearBackupEventLog(ClearBackupEventLogViewMixin, BackupAPIView):
    service = RESOURCES_BACKUP
