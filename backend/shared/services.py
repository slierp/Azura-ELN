"""The backup routes of the `profiles` domain (prompt 06 §2).

The mechanism lives in `shared/backup.py`. This module says only what a profile
backup *is*: one domain (`User`, dumped with `UserBackupSerializer`) plus the
`Message` rows a restore deletes before the users are written - `Message.to_user_id`
is a ForeignKey to `User`, and the workers' own comment said re-coupling it
"cannot be guaranteed". The eight classes below are what `shared/urls.py` imports;
their paths, verbs and response bodies are unchanged (§6.5), and the same is true
for the equivalents in `resources/services.py` and `runsheets/services.py`.
"""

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

from .models import BackupEventLog, BackupExternal, BackupInternal, Message, User
from .serializers import (
    BackupEventLogSerializer,
    BackupExternalSerializer,
    BackupInternalSerializer,
    UserBackupSerializer,
)

# scope -> the label used in log lines and the job-slot key
# archive_word -> the word in the archive names (`ext_bu_users.tar.gz`)
PROFILES_BACKUP = BackupService(
    BackupDescriptor(
        scope="profiles",
        archive_word="users",
        internal_model=BackupInternal,
        external_model=BackupExternal,
        event_model=BackupEventLog,
        internal_serializer=BackupInternalSerializer,
        external_serializer=BackupExternalSerializer,
        event_serializer=BackupEventLogSerializer,
        domains=(
            BackupDomain(
                file_field="users",
                model=User,
                serializer=UserBackupSerializer,
                integrity_ignore=("name", "email", "username"),
            ),
        ),
        pre_delete=(Message,),
    )
)


class BackupStatusView(StatusViewMixin, BackupAPIView):
    service = PROFILES_BACKUP


class CreateInternalBackupView(InternalBackupViewMixin, BackupAPIView):
    service = PROFILES_BACKUP


class CreateExternalBackupView(ExternalBackupCreateViewMixin, BackupAPIView):
    service = PROFILES_BACKUP


class ExternalBackupView(ExternalBackupViewMixin, BackupAPIView):
    """Mounted twice: `download-profiles-external-backup` GETs, `upload-…` PUTs."""

    service = PROFILES_BACKUP


class RestoreBackupView(RestoreBackupViewMixin, BackupAPIView):
    service = PROFILES_BACKUP


class GetBackupEventLog(GetBackupEventLogViewMixin, BackupAPIView):
    service = PROFILES_BACKUP


class ClearBackupEventLog(ClearBackupEventLogViewMixin, BackupAPIView):
    service = PROFILES_BACKUP
