"""The backup subsystem - one implementation for `shared`, `resources` and `runsheets`.

Prompt 06 (§2) replaced three copies of the same skeleton - 24 view classes, three
`BackupRestoreProcess` subclasses and three crypto/restore mixins - with this module
plus one **descriptor** per app. What differs between the apps is data, not code:
which models to dump, which serializers dump them, which archive file names they use,
which tables a restore empties before it writes, and which id sequences it has to
reset afterwards. Each app's `services.py` now builds one `BackupDescriptor` and
subclasses the verb mixins below, so all 24 routes keep their exact path, verb and
response body (§2, §6.5).

The nine backup tables are **kept** (§2 asks which layout was chosen and why):
`BackupInternal`'s FileField set *is* the domain contract (`users` vs five fields vs
three), all nine tables are live with rows and six migration histories, and merging
them would be a data migration over production data rather than a refactor. See
`docs/backup-subsystem.md` §1 for the reasoning.

What this module guarantees, per finding in prompt 06:

* §1.1 `extract_archive()` validates every tar member before extracting (allow-list
  `ext_bu_*.encrypted`, no path separators, no `..`, regular files only) and calls
  `extractall(..., filter="data")` into a `TemporaryDirectory`, never the CWD.
* §1.2 payloads are written as JSON (`int_bu_<field>.json`); `pickle` survives in
  exactly one function, `legacy_pickle_loads()`, behind `BACKUP_ALLOW_LEGACY_PICKLE`
  (default true) and with a warning on every read.
* §1.3 key material goes through `fernet_keys()`: `urlsafe_b64encode` over exactly 32
  raw bytes (so a rotated 32-byte key cannot raise `ValueError` on first use), with
  `BACKUP_ENCRYPTION_KEY_VERSIONS` giving a zero-downtime rotation path.
* §3.1 an archive is replaced write-first: `transaction.atomic()` around the save, the
  previous file deleted only after the new one is committed.
* §3.2 every scratch file lives in a `TemporaryDirectory`.
* §3.3 `advisory_job_slot()` (a PostgreSQL advisory lock keyed by app) makes only one
  backup or restore per app run at a time, and the restore child acquires it, so the
  parent's refusal and the child's refusal come from the same source of truth.
* §3.4 `perform_restore()` runs the destructive steps and the writes in one
  `transaction.atomic()`; `destructive_steps()` lists them for the operator.
* §3.5 `BackupAPIView.authorize()` answers 401 only for credential-shaped failures;
  `DatabaseError` / `InterfaceError` propagate as the failure they are.
"""

import base64
import hashlib
import json
import logging
import multiprocessing as mp
import os
import pickle
import re
import tarfile
import tempfile
import uuid
from contextlib import contextmanager
from dataclasses import dataclass

import django
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.files.base import File
from django.core.files.storage import default_storage
from django.core.management.color import no_style
from django.db import connection, connections, transaction
from django.db.utils import DatabaseError, InterfaceError
from django.http import FileResponse
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import APIView

from . import mp_start
from .views import authentication_failed, check_authentication, check_authentication_superuser

logger = logging.getLogger("azura")

# A member of an external archive must be one of the names this subsystem writes
# (§1.1). Anything else - `../evil`, `/etc/cron.d/x`, a symlink, a fifo - is refused
# before a byte is extracted.
ENCRYPTED_MEMBER = re.compile(r"^ext_bu_[a-z][a-z_]*\.encrypted$")


class BackupArchiveError(Exception):
    """A backup archive is missing, unreadable, rejected by the member allow-list,
    or its payload cannot be deserialised. Surfaced as HTTP 500 with the message the
    views already used to raise (`No existing backup found!`, `Files are missing!`,
    `File decryption failed!`, `Backup file integrity check failed! ...`)."""


class BackupBusy(Exception):
    """Another backup or restore holds this app's job slot (§3.3). The view layer
    turns it into the frozen 500 `Work on backup restore is already ongoing!`."""


class BackupIntegrityError(BackupArchiveError):
    """The payload failed the per-domain integrity check; the ignore-list of each
    domain is what makes a uniqueness complaint survivable (§1.2 keeps it as it was)."""


@dataclass(frozen=True)
class BackupDomain:
    """One table dumped into one archive file inside the app's archives."""

    file_field: str  # FileField on this app's BackupInternal
    model: type  # the model dumped into that file
    serializer: type  # ModelSerializer used both ways
    pk_type: type = uuid.UUID  # UUID pks, or int for recipe-like models
    integrity_ignore: tuple[str, ...] = ()  # error keys a restore may survive
    reset_sequences: tuple[type, ...] = ()  # id sequences to reset after this domain


@dataclass(frozen=True)
class BackupDescriptor:
    """The per-app wiring: passed to `BackupService` and to `BackupRestoreProcess`."""

    scope: str  # 'profiles' | 'resources' | 'runsheets' - lock + log label
    archive_word: str  # 'users' | 'resources' | 'sheets' - archive file-name word
    internal_model: type
    external_model: type
    event_model: type
    internal_serializer: type
    external_serializer: type
    event_serializer: type
    domains: tuple[BackupDomain, ...]
    pre_delete: tuple[type, ...] = ()  # emptied before any row is written (§3.4 inventory)


# ----------------------------------------------------------------------------------
# §1.3 - Fernet key material, and key versioning
# ----------------------------------------------------------------------------------


def _fernet_key_bytes(value) -> bytes:
    """Exactly 32 raw bytes of the configured integer, *url-safe* base64 encoded.

    §1.3 trap 1: `Fernet()` accepts only the url-safe alphabet. A rotated key is
    normally a full 32-byte value, and standard `base64.b64encode` of those same bytes
    can contain `+` or `/` - the old derivation (`base64.b64encode(key.to_bytes(32,
    'big'))`, shared/assistant.py:24) then raised
    `ValueError: Fernet key must be 32 url-safe base64-encoded bytes` on first use,
    in production, the day an operator rotated the key. For the historical key (a ~50
    bit integer, prompts/00-CONTEXT.md S11) the two encodings coincide - it can only
    ever have worked that way, since the key is constructed on every backup - which
    is why switching to `urlsafe_b64encode` keeps existing archives readable.
    """
    return base64.urlsafe_b64encode(int(value).to_bytes(32, "big"))


def fernet_keys() -> list[bytes]:
    """Key candidates, current first.

    `BACKUP_ENCRYPTION_KEY` is the version used for writing;
    `BACKUP_ENCRYPTION_KEY_VERSIONS` (env `AZURA_BACKUP_ENCRYPTION_KEY_VERSIONS`,
    comma-separated) are older versions still worth trying on read. That is the
    zero-downtime rotation path written up in `docs/backup-rotation.md`: publish the
    new key *plus* the old one in the list, re-encrypt the archives, then shrink the
    list back to the new key alone.
    """
    keys = [_fernet_key_bytes(settings.BACKUP_ENCRYPTION_KEY)]
    for value in settings.BACKUP_ENCRYPTION_KEY_VERSIONS:
        candidate = _fernet_key_bytes(value)
        if candidate not in keys:
            keys.append(candidate)
    return keys


def encrypt_file(source: str, target: str) -> None:
    """Encrypts with the current version only (§1.3: reading is lenient, writing is not)."""
    fernet = Fernet(fernet_keys()[0])
    with open(source, "rb") as handle:
        content = handle.read()
    with open(target, "wb") as handle:
        handle.write(fernet.encrypt(content))


def decrypt_file(source: str, target: str) -> int:
    """Decrypts with the first key version that works; returns which one (0 = current).

    The log line carries the *index*, never key material, so the no-credentials-in-logs
    rule from prompts/05 §3.8 keeps holding.
    """
    with open(source, "rb") as handle:
        content = handle.read()
    keys = fernet_keys()
    for index, key in enumerate(keys):
        try:
            plain = Fernet(key).decrypt(content)
        except InvalidToken:
            continue
        with open(target, "wb") as handle:
            handle.write(plain)
        if index:
            logger.info("backup event=archive_decrypted_with_previous_key index=%s", index)
        return index
    logger.info("backup event=archive_decrypt_failed candidates=%s", len(keys))
    raise BackupArchiveError("File decryption failed!")


# ----------------------------------------------------------------------------------
# §1.1 - archives in and out; §1.2 - payload encoding
# ----------------------------------------------------------------------------------


def write_payload(path: str, data: list) -> None:
    """JSON, the replacement for `pickle.dump` (§1.2).

    `serializer.data` is already JSON-compatible, which is the whole argument behind
    §1.2: pickle bought nothing and left an RCE primitive in the restore path.

    `default=str` (prompt 21 §2, defect F14) covers the one class of value `.data` does
    **not** hand back as a JSON primitive: relational fields. DRF's
    `PrimaryKeyRelatedField` deliberately returns the model key object, so a UUID foreign
    key (e.g. `Group.header_id`, `ProcessRecipe.category_id`) reaches the encoder as a raw
    `uuid.UUID`, which the stdlib refuses with `TypeError: Object of type UUID is not JSON
    serializable` - the F14 500. `str(UUID)` writes the canonical hyphenated form, and every
    consumer of the payload parses that text back: `_check_integrity` and `_restore_domain`
    feed it to the same DRF `Serializer` (which re-resolves the key through
    `to_internal_value`), and `domain.pk_type(...)` re-casts the integer pks. The backup
    serializers stay `fields = "__all__"` - that is what makes the archive complete, and
    `_restore_domain` reads `item["id"]` / `item["parent_id"]` by name. Nothing about the
    on-disk format changes: it was always intended to be JSON, and this makes it JSON.
    """
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, default=str)


def legacy_pickle_loads(content: bytes) -> list:
    """§1.2: the ONLY place a pickle is deserialised in this repository.

    Reachable only from `read_payload()`, only after the archive passed the member
    allow-list of `extract_archive()`, only when the payload is not JSON, and only
    while `BACKUP_ALLOW_LEGACY_PICKLE` is true. Unpickling executes code, so this
    setting exists to be turned off; `docs/backup-rotation.md` §4 is the procedure.
    """
    return pickle.loads(content)


def read_payload(content: bytes, source_name: str = "") -> list:
    """Decide the payload format by magic, then parse it.

    Suffixes cannot be trusted here: an external archive member is named
    `ext_bu_<field>.encrypted` in old and new archives alike, so the inner format
    has to be recognised from the bytes. A JSON payload starts with `[` or `{`; a
    pickle frame starts with the byte 0x80.
    """
    if content[:1] in (b"[", b"{"):
        return json.loads(content.decode("utf-8"))

    if not settings.BACKUP_ALLOW_LEGACY_PICKLE:
        raise BackupArchiveError("Backup payload is not JSON and legacy pickle archives are disabled!")

    logger.warning("backup event=legacy_pickle_payload_read source=%s", source_name or "payload")
    return legacy_pickle_loads(content)


def write_archive(workdir: str, encrypted_names: tuple[str, ...], archive_name: str) -> str:
    """The tar.gz of the encrypted domain files; same names as before (§6.5)."""
    archive_path = os.path.join(workdir, archive_name)
    with tarfile.open(archive_path, "w:gz") as tar:
        for name in encrypted_names:
            # `arcname` is explicit now that the files no longer sit in the CWD: the
            # member name has to stay bare, because `extract_archive()` rejects any
            # name containing a path separator.
            tar.add(os.path.join(workdir, name), arcname=name)
    return archive_path


def extract_archive(archive_path: str, workdir: str, expected_names: tuple[str, ...]) -> None:
    """§1.1: validate every member, then extract with an explicit `filter="data"`.

    Python 3.12 and older defaulted `extractall` to `fully_trusted`, so the old
    `tar.extractall()` (shared/assistant.py:234, resources/assistant.py:97,
    runsheets/assistant.py:97) wrote whatever path the archive named, anywhere the
    uwsgi user could write. Measured on this host (Python 3.14.4) the default is now the
    safe one - the same call with no filter argument raises
    `tarfile.OutsideDestinationError: '../evil.txt' would be extracted to
    '/tmp/probe-tar-.../evil.txt', which is outside the destination` - so the local
    interpreter already refuses, while a deployment still on 3.12 or older does not.
    Two belts are fitted on purpose: the member allow-list, which also catches what the
    `data` filter lets through (an allow-listed *name* that is a symlink or a fifo), and
    `filter="data"` itself, so the behaviour cannot depend on the interpreter's default.
    """
    rejected: list[str] = []
    accepted: list[tarfile.TarInfo] = []

    with tarfile.open(archive_path, "r:*") as tar:
        for member in tar:
            name = member.name
            if not member.isfile():
                # symlinks, hardlinks, directories, fifos, char/block devices
                rejected.append(f"{name or '<empty>'}:not-a-regular-file")
                continue
            if (
                name in ("", ".", "..")
                or os.path.isabs(name)
                or name != os.path.basename(name)
                or ".." in name.split("/")
            ):
                rejected.append(f"{name}:path")
                continue
            if not ENCRYPTED_MEMBER.match(name):
                rejected.append(f"{name}:not-allow-listed")
                continue
            accepted.append(member)

        if rejected:
            logger.error("backup event=archive_member_rejected detail=%s", ",".join(rejected))
            raise BackupArchiveError("Backup archive member rejected! " + ", ".join(rejected))

        if sum(member.size for member in accepted) > settings.BACKUP_MAX_UNCOMPENDED_BYTES:
            # A 50 Mb upload can hide gigabytes; the serializer limit on the archive
            # is not a limit on what it expands to.
            raise BackupArchiveError("Backup archive expands beyond the configured limit!")

        tar.extractall(workdir, members=accepted, filter="data")

    extracted = {member.name for member in accepted}
    if [name for name in expected_names if name not in extracted]:
        raise BackupArchiveError("Files are missing!")


# ----------------------------------------------------------------------------------
# §3.3 - one job slot per app, across processes
# ----------------------------------------------------------------------------------


def _job_lock_key(scope: str) -> int:
    """Stable 63-bit advisory-lock key for one app's job slot.

    `hash()` is salted per process, so the key would differ between uwsgi workers and
    between a worker and the restore child; a digest does not. The key is kept below
    2**63 so both 32-bit halves are representable the way PostgreSQL stores them.
    """
    digest = hashlib.blake2b(f"azura-backup-{scope}".encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big") >> 1


@contextmanager
def advisory_job_slot(scope: str):
    """Take the app's job slot, or refuse.

    §3.3 asked for a mutual-exclusion lock (`select_for_update()` on the backup row,
    or the cache). A PostgreSQL advisory lock is the variant used here because it
    (a) does not need the pk=1 rows to pre-exist in both tables, (b) does not block
    the loser - it answers immediately, which is what the frozen
    `Work on backup restore is already ongoing!` response needs, and (c) disappears
    with the session that held it, so a killed worker cannot leave a stale "busy"
    flag behind the way a `multiprocessing` singleton or a cache key can. The lock
    is per app (`profiles` / `resources` / `runsheets`), so the three domains stay
    independent while internal/external/upload/restore of one domain serialise.
    """
    key = _job_lock_key(scope)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [key])
        acquired = bool(cursor.fetchone()[0])
    if not acquired:
        raise BackupBusy(f"the {scope} backup job slot is held by another session")
    try:
        yield key
    finally:
        # Not transactional by design: an advisory lock belongs to the session, so it
        # is released explicitly (and by the session ending, whichever comes first).
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [key])
            cursor.fetchone()


def job_is_running(scope: str) -> bool:
    """Is the job slot currently held - by anyone, including this session?

    Read from `pg_locks` instead of probing with `pg_try_advisory_lock`, because
    advisory locks *stack* inside the session that holds them: a probe would answer
    "free" in exactly the case that matters (a restore started from this same worker
    process). PostgreSQL 16 and newer report an advisory lock's 64-bit key as the
    unsigned pair `classid` (high half) / `objid` (low half) - verified against the
    server this checkout runs, PostgreSQL 18.6: `pg_try_advisory_lock(123456789012)`
    shows up as classid=28, objid=3197704724. Older servers spelled the same pair
    `objid`/`objqry` as *signed* int4, so on a pre-16 deployment this predicate has
    to be re-written accordingly (the lock itself, taken by `pg_try_advisory_lock`,
    is unaffected).
    """
    key = _job_lock_key(scope)
    high = key >> 32
    low = key & 0xFFFFFFFF
    with connection.cursor() as cursor:
        cursor.execute(
            "select count(*) "
            "from pg_locks locked "
            "join pg_database db on db.oid = locked.database "
            "where locked.locktype = 'advisory' "
            "and db.datname = current_database() "
            "and locked.classid = %s "
            "and locked.objid = %s",
            [high, low],
        )
        holders = cursor.fetchone()[0]
    return bool(holders)


# ----------------------------------------------------------------------------------
# The service: one implementation, parameterised by the app descriptor
# ----------------------------------------------------------------------------------


class BackupService:
    """What the 24 backup views do, once.

    A view is a thin wrapper: authenticate, then call one method of one of these
    (§2). Nothing here knows whether it is running for `profiles`, `resources` or
    `runsheets`; the descriptor says.
    """

    def __init__(self, descriptor: BackupDescriptor):
        self.descriptor = descriptor

    # -- naming (kept byte-for-byte as before, apart from the .pickle -> .json switch)
    @property
    def scope(self) -> str:
        return self.descriptor.scope

    def internal_name(self, domain: BackupDomain) -> str:
        return f"int_bu_{domain.file_field}.json"

    def encrypted_name(self, domain: BackupDomain) -> str:
        return f"ext_bu_{domain.file_field}.encrypted"

    def archive_name(self) -> str:
        return f"ext_bu_{self.descriptor.archive_word}.tar.gz"

    # -- the single pk=1 row of each table -------------------------------------------------
    def _row(self, model: type) -> object:
        """pk=1 of one backup table, created when missing - as the views always did.

        The `except:` around the old `objects.get(pk=1)` also swallowed database errors
        and then tried to create the row (§3.5). Only `DoesNotExist` is handled now;
        a connection failure propagates and answers 500 as the failure it is.
        """
        try:
            return model.objects.get(pk=1)
        except model.DoesNotExist:
            serializer = (
                self.descriptor.internal_serializer
                if model is self.descriptor.internal_model
                else self.descriptor.external_serializer
            )
            creator = serializer(data={}, partial=True)
            if not creator.is_valid():
                raise BackupArchiveError("Existing backup row cannot be created!") from None
            # `pk=1` is passed explicitly. The code this replaces called `save()` bare,
            # which only lands on pk=1 while the table is still empty: a sequence that
            # has advanced (an earlier row, a rolled-back transaction) puts the new row
            # on pk=2 and the `objects.get(pk=1)` on the next line then fails.
            creator.save(pk=1)
            return model.objects.get(pk=1)

    def _row_or_none(self, model: type) -> object | None:
        try:
            return model.objects.get(pk=1)
        except model.DoesNotExist:
            return None

    # -- the state machine the status endpoint can report (§3.3) --------------------
    def job_state(self) -> str:
        return "running" if job_is_running(self.scope) else "idle"

    def status(self) -> dict:
        """`{"internal": {"last_update": ...}, "external": {"last_update": ...}}`.

        A missing row still yields `""`, which is the measured behaviour
        (docs/api/shared.md §6). The extra `state` key is behind
        `BACKUP_STATUS_INCLUDES_STATE` because adding a response field is a wire
        change the operator has to opt into.
        """
        payload = {"internal": {"last_update": ""}, "external": {"last_update": ""}}

        for key, model, serializer in (
            ("internal", self.descriptor.internal_model, self.descriptor.internal_serializer),
            ("external", self.descriptor.external_model, self.descriptor.external_serializer),
        ):
            instance = self._row_or_none(model)
            if instance is None:
                continue
            payload[key]["last_update"] = serializer(instance).data["last_update"]

        if settings.BACKUP_STATUS_INCLUDES_STATE:
            payload["state"] = self.job_state()
        return payload

    # -- write-first archive replacement (§3.1) ----------------------------------
    def _discard(self, previous_name: str) -> None:
        """Delete a superseded archive. Best effort, and only ever called after the
        replacement is committed - the whole point of §3.1.
        """
        try:
            default_storage.delete(previous_name)
        except Exception as error:
            logger.warning(
                "backup scope=%s event=previous_archive_delete_failed detail=%s", self.scope, type(error).__name__
            )

    def _replace_archive(self, instance: object, field_name: str, temp_path: str, archive_name: str) -> bool:
        """Store a freshly written archive, keeping the previous one until replaced.

        §3.1: the old code ran `instance.<field>.delete()` *before* `serializer.save()`,
        so a disk error, a validation edge or an interrupted request left the operator
        with no archive at all and no warning. The write (Django's `FileField.pre_save`
        commits the assigned file to storage) and the row update now happen inside one
        `transaction.atomic()`; the previous storage file is removed only after the new
        name is committed.
        """
        previous_name = getattr(instance, field_name).name
        serializer_class = (
            self.descriptor.internal_serializer if field_name != "backup" else self.descriptor.external_serializer
        )

        with open(temp_path, "rb") as handle:
            form = {field_name: File(file=handle, name=archive_name)}
            serializer = serializer_class(instance, data=form, partial=True)
            if not serializer.is_valid():
                # The per-app size limits stay in those serializers (§6.5 keeps the
                # wire behaviour identical); the old code failed this one silently.
                logger.warning(
                    "backup scope=%s event=archive_rejected_by_serializer field=%s detail=%s",
                    self.scope,
                    field_name,
                    serializer.errors,
                )
                return False
            with transaction.atomic():
                serializer.save()

        current_name = getattr(instance, field_name).name
        if previous_name and previous_name != current_name:
            self._discard(previous_name)
        return True

    # -- the mutating operations, each inside the app's job slot (§3.3) ------------
    def create_internal(self) -> str:
        """Dump every domain of this app into its own JSON archive.

        Prompt 21 §3 splits this into two phases so a failure cannot leave the operator
        with an archive set that describes no point in time:

        * **Phase 1 - serialise.** Every domain is dumped into the temp directory first.
          Serialisation is the part that can raise for *data* reasons (a serializer that
          rejects a row, an unserialisable value); doing all of it before touching storage
          means such a failure costs nothing - no archive has been replaced and the
          `BackupInternal` row has not advanced.
        * **Phase 2 - replace.** The stored archives are replaced, with all the row updates
          inside one `transaction.atomic()` (each `_replace_archive` keeps its own per-file
          `atomic()` as a savepoint). Storage writes are **not** transactional and a file
          already written cannot be rolled back, so the invariant this holds is the one that
          matters: the `BackupInternal` row never advances to describe a partially replaced
          set. If phase 2 fails, the row keeps its old `last_update`, the failure is logged,
          and the error propagates - the response is an error, not a success.

        The job slot still wraps the whole operation (§3.3), not just part of it.
        """
        with (
            advisory_job_slot(self.scope),
            tempfile.TemporaryDirectory(prefix=f"azura-backup-{self.scope}-internal-") as workdir,
        ):
            instance = self._row(self.descriptor.internal_model)

            # Phase 1: serialise every domain into the temp directory before any storage is
            # touched, so a data-shaped failure replaces nothing (§3).
            staged: list[tuple[BackupDomain, str]] = []
            for domain in self.descriptor.domains:
                payload = domain.serializer(domain.model.objects.order_by("id"), many=True).data
                temp_path = os.path.join(workdir, self.internal_name(domain))
                write_payload(temp_path, payload)
                staged.append((domain, temp_path))

            # Phase 2: replace the archives. One transaction over all row updates, so the
            # row never describes a partially replaced set (§3). The storage files themselves
            # are not transactional; a failed phase 2 logs and re-raises rather than letting
            # the row advance.
            try:
                with transaction.atomic():
                    for domain, temp_path in staged:
                        self._replace_archive(instance, domain.file_field, temp_path, self.internal_name(domain))
            except Exception as replacement_failure:
                logger.warning(
                    "backup scope=%s event=internal_archive_replacement_failed detail=%s",
                    self.scope,
                    type(replacement_failure).__name__,
                )
                raise

            instance = self._row_or_none(self.descriptor.internal_model)
            if instance is None:
                raise BackupArchiveError("No existing backup found!")
            return self.descriptor.internal_serializer(instance).data["last_update"]

    def create_external(self) -> str:
        """Encrypt the internal archives and store them as one tar.gz."""
        with (
            advisory_job_slot(self.scope),
            tempfile.TemporaryDirectory(prefix=f"azura-backup-{self.scope}-external-") as workdir,
        ):
            source = self._row_or_none(self.descriptor.internal_model)
            if source is None:
                raise APIException("No existing backup found to copy!")

            encrypted_names = tuple(self.encrypted_name(d) for d in self.descriptor.domains)
            for domain, encrypted in zip(self.descriptor.domains, encrypted_names, strict=True):
                archive_file = getattr(source, domain.file_field)
                if not archive_file.name:
                    # Nothing was ever dumped for this domain: the same message the
                    # view already uses for a missing backup.
                    raise APIException("No existing backup found!")
                encrypt_file(archive_file.path, os.path.join(workdir, encrypted))

            archive_path = write_archive(workdir, encrypted_names, self.archive_name())
            self._row(self.descriptor.external_model)
            self._replace_archive(
                self._row_or_none(self.descriptor.external_model), "backup", archive_path, self.archive_name()
            )

            instance = self._row_or_none(self.descriptor.external_model)
            if instance is None:
                raise APIException("No existing backup found!")
            return self.descriptor.external_serializer(instance).data["last_update"]

    def download(self) -> FileResponse:
        """GET on `download-*-external-backup` - and on `upload-*`: one view, §6.5."""
        instance = self._row_or_none(self.descriptor.external_model)
        if instance is None or not instance.backup.name:
            raise APIException("No existing backup found!")
        try:
            archive_path = instance.backup.path
        except (ValueError, NotImplementedError) as missing_file:
            # The row exists but its file does not; same answer the view gave before.
            raise APIException("No existing backup found!") from missing_file

        # in production, fileresponse should transfer to uwsgi filewrapper, which is
        # more efficient than django. The path now comes from the storage instead of a
        # hand-made `os.path.join(settings.MEDIA_ROOT, filename)`; under the default
        # `FileSystemStorage` + `upload_to='backups'` the two are the same string.
        return FileResponse(open(archive_path, "rb"))

    def upload(self, data) -> str:
        """PUT on `upload-*-external-backup` - and on `download-*`: one view, §6.5."""
        with advisory_job_slot(self.scope):
            instance = self._row(self.descriptor.external_model)
            serializer = self.descriptor.external_serializer(instance, data=data)
            if not serializer.is_valid():
                raise APIException(str(serializer.errors))

            previous_name = instance.backup.name
            with transaction.atomic():
                serializer.save()
            # §3.1: `PUT {"junk": 1}` is measured to answer 200 (every field of these
            # serializers is optional). It used to delete the stored archive before
            # saving anything back; now nothing is replaced, so the archive survives
            # and the response body is unchanged.
            if previous_name and previous_name != instance.backup.name:
                self._discard(previous_name)
            return serializer.data["last_update"]

    # -- the event log endpoints ----------------------------------------------------
    def event_logs(self) -> list:
        events = self.descriptor.event_model.objects.order_by("-last_event")
        return self.descriptor.event_serializer(events, many=True).data

    def clear_event_logs(self) -> None:
        self.descriptor.event_model.objects.all().delete()

    def log_event(self, message: str) -> None:
        """One row in this app's `BackupEventLog`, which is what the frontend reads."""
        serializer = self.descriptor.event_serializer(data={"message": message}, partial=True)
        if serializer.is_valid():
            serializer.save()
        else:
            logger.warning("backup scope=%s event=log_write_failed detail=%s", self.scope, serializer.errors)

    # -- restore: the per-domain port of the old `RestoreBackupMixin.restore` ------
    def _check_integrity(self, domain: BackupDomain, payload: list) -> None:
        """The per-domain check, with the same ignore-lists as the three workers.

        A uniqueness complaint about e.g. `name` is survivable because the restore
        overwrites existing rows; anything else means the archive is not trustworthy.
        The per-domain ignore-lists and the frozen message are unchanged; the one thing
        that had to be corrected is which object the loop iterates (see the comment below)
        - that is a contract decision, because the code it replaces crashed instead of
        answering `Backup file integrity check failed!`.
        """
        serializer = domain.serializer(data=payload, many=True)
        if serializer.is_valid():
            return

        # This DRF keys a list serializer's per-item errors **by index** (`{0: {...}}`);
        # older DRF returned the same item dicts as a list. The three workers all wrote
        # `for error in list(serializer.errors): if len(error):`, which under the installed
        # DRF iterates the integer keys and dies on `len(error)` - i.e. the integrity
        # check could not have reported anything but a crash. Reading the values keeps the
        # check's intent (per-item error dicts) and works with both shapes.
        item_errors = serializer.errors.values() if isinstance(serializer.errors, dict) else serializer.errors
        for error in item_errors:
            if len(error) and not any(key in error for key in domain.integrity_ignore):
                raise BackupIntegrityError("Backup file integrity check failed! " + str(error))

    def _restore_domain(self, domain: BackupDomain, payload: list) -> None:
        """One domain of the archive written back to the database.

        Existing rows are overwritten, new rows are created under the primary key the
        archive carries, self-referencing categories get their parent re-attached in a
        second pass, and rows that exist here but not in the archive are deleted
        ("re-coupling cannot be guaranteed" is the comment the workers carried).
        """
        model = domain.model
        to_be_added_pks = [domain.pk_type(item["id"]) for item in payload]
        existing_pks = [row["id"] for row in model.objects.filter(id__in=to_be_added_pks).values("id")]
        new_pks = [pk for pk in to_be_added_pks if pk not in existing_pks]

        child_categories: list[list] = []
        unsuccessful_save: list = []

        # keeping the archive order is load-bearing: ProcessCategory self-references
        for index, pk in enumerate(to_be_added_pks):
            if pk in existing_pks:  # overwrite existing items
                instance = model.objects.get(id=pk)
                serializer = domain.serializer(instance, data=payload[index], partial=True)
                if serializer.is_valid():
                    serializer.save()
                else:  # do not except, in order to retain as many objects as possible
                    unsuccessful_save.append(pk)
                    logger.warning(
                        "backup scope=%s event=restore_row_rejected detail=%s", self.scope, serializer.errors
                    )
            elif pk in new_pks:  # create with the original pk stored in the backup
                del payload[index]["id"]  # the serializer will not save an explicit id

                if "username" in payload[index] and "email" in payload[index]:  # User fix
                    payload[index]["username"] = payload[index]["email"]

                if "parent_id" in payload[index]:  # category with a parent not created yet
                    parent_id = payload[index]["parent_id"]
                    if parent_id in to_be_added_pks[index:]:
                        child_categories.append([pk, parent_id])
                        payload[index]["parent_id"] = None

                serializer = domain.serializer(data=payload[index], partial=True)
                if serializer.is_valid():
                    serializer.save(id=pk)
                else:
                    unsuccessful_save.append(pk)
                    logger.warning(
                        "backup scope=%s event=restore_row_rejected detail=%s", self.scope, serializer.errors
                    )

        for child_pk, parent_pk in child_categories:  # re-assign parent_ids
            child = model.objects.get(id=child_pk)
            child.parent_id = model.objects.get(id=parent_pk)
            child.save()

        added_pks: list = []
        if unsuccessful_save:
            for pk in new_pks:
                if pk not in unsuccessful_save:
                    added_pks.append(pk)
            self.log_event("Error: Save was unsuccessful for one or more objects")
        else:
            added_pks = new_pks

        # §3.4: this prune sat in `try/except: pass`. A failure here now aborts the
        # restore and rolls the whole app back, instead of leaving a half-restored
        # database behind silently.
        model.objects.exclude(id__in=existing_pks).exclude(id__in=added_pks).all().delete()

        if not unsuccessful_save:
            self.log_event("Backup restore of one table finished")

    def _reset_sequences(self, models: tuple[type, ...]) -> None:
        """§3.4: sequences of the int-pk domains, as the workers did.

        `sequence_reset_sql` is not transactional in PostgreSQL (a rolled-back restore
        can leave a sequence advanced); that is harmless - the next insert gets an
        unused id, it does not collide with a restored one.
        """
        sequence_sql = connection.ops.sequence_reset_sql(no_style(), list(models))
        with connection.cursor() as cursor:
            for sql in sequence_sql:
                cursor.execute(sql)

    def _read_payloads(self, internal: bool) -> dict[str, list]:
        """Read and integrity-check every domain before a single row is touched (§3.4).

        §3.2: the extracted files live in a `TemporaryDirectory`. The old code deleted
        `temp*.pickle` / `ext_bu_*.encrypted` from the process CWD with a `glob` sweep,
        which removed *another* request's files mid-flight and failed outright when the
        CWD was read-only.
        """
        payloads: dict[str, list] = {}

        if internal:
            source = self._row_or_none(self.descriptor.internal_model)
            if source is None:
                raise BackupArchiveError("No backup found!")
            for domain in self.descriptor.domains:
                archive_file = getattr(source, domain.file_field)
                if not archive_file.name:
                    raise BackupArchiveError("No backup found!")
                try:
                    with archive_file.open("rb") as handle:
                        content = handle.read()
                except (OSError, ValueError, NotImplementedError) as unreadable_file:
                    raise BackupArchiveError("No backup found!") from unreadable_file
                payloads[domain.file_field] = read_payload(content, archive_file.name)
        else:
            source = self._row_or_none(self.descriptor.external_model)
            if source is None or not source.backup.name:
                raise BackupArchiveError("No backup found!")

            expected = tuple(self.encrypted_name(d) for d in self.descriptor.domains)
            with tempfile.TemporaryDirectory(prefix=f"azura-backup-{self.scope}-restore-") as workdir:
                try:
                    archive_path = source.backup.path
                except (ValueError, NotImplementedError) as missing_archive:
                    raise BackupArchiveError("No backup found!") from missing_archive

                extract_archive(archive_path, workdir, expected)
                for domain, encrypted in zip(self.descriptor.domains, expected, strict=True):
                    encrypted_path = os.path.join(workdir, encrypted)
                    plain_name = encrypted[: -len(".encrypted")] + ".payload"
                    decrypt_file(encrypted_path, os.path.join(workdir, plain_name))
                    with open(os.path.join(workdir, plain_name), "rb") as handle:
                        content = handle.read()
                    payloads[domain.file_field] = read_payload(content, encrypted)

        for domain in self.descriptor.domains:
            self._check_integrity(domain, payloads[domain.file_field])
        return payloads

    def destructive_steps(self) -> list[str]:
        """§3.4: every destructive step a restore performs for this app, in order.

        `docs/backup-subsystem.md` prints the three lists this returns, so an operator
        can see what a restore costs before running one. A restore only ever *adds*
        event-log rows; emptying that table is the operator's own
        `clear-<domain>-backup-event-log-data` route, never a side effect of a restore.
        """
        steps = [f"delete every row of {model._meta.label}" for model in self.descriptor.pre_delete]
        for domain in self.descriptor.domains:
            steps.append(f"overwrite rows of {domain.model._meta.label} the archive carries")
            steps.append(f"delete rows of {domain.model._meta.label} the archive does not carry")
            for model in domain.reset_sequences:
                steps.append(f"reset the id sequence of {model._meta.label}")
        return steps

    def perform_restore(self, internal: bool) -> None:
        """The whole restore of one app, inside one transaction (§3.4).

        This is what `BackupRestoreProcess.run()` executes in the child process;
        calling it directly is the documented synchronous path (a management command,
        or a test). The HTTP route keeps the fire-and-forget worker because that is
        what the frozen 200 response of `restore-*-backup` means today.
        """
        kind = "internal" if internal else "external"
        self.log_event(f"Backup restore from {kind} backup file started")

        payloads = self._read_payloads(internal)

        with transaction.atomic():
            for model in self.descriptor.pre_delete:
                model.objects.all().delete()
            for domain in self.descriptor.domains:
                self._restore_domain(domain, payloads[domain.file_field])
                if domain.reset_sequences:
                    self._reset_sequences(domain.reset_sequences)

        self.log_event(f"Backup restore from {kind} backup file finished")
        logger.info("backup scope=%s event=restore_finished kind=%s", self.scope, kind)

    def start_restore(self, internal) -> None:
        """Start the restore worker: same order, same four frozen messages as before.

        §3.3: the old guard was `backuprestoreworker.is_alive()` on a module-level
        singleton each app created at import time and the view then re-`__init__`ed -
        invisible to the other uwsgi workers and shared between the three apps.
        `job_is_running` asks PostgreSQL, so the answer is the same in every process.
        """
        if job_is_running(self.scope):
            raise APIException("Work on backup restore is already ongoing!")

        if not isinstance(internal, bool):  # sanity check, unchanged
            raise APIException("Backup type input error!")

        # Reap finished children before spawning: `_cleanup()` joins the exited
        # processes multiprocessing still tracks, which the never-joined singleton
        # turned into zombies in every uwsgi worker.
        mp.active_children()

        try:
            process = BackupRestoreProcess(self.descriptor, internal)
        except Exception as initialization_failure:
            raise APIException("Backup restore initialization was not successful!") from initialization_failure

        try:
            process.start()
        except Exception as start_failure:
            raise APIException("Backup restore was not successful!") from start_failure


# ----------------------------------------------------------------------------------
# §3.3 - one restore worker, for all three apps
# ----------------------------------------------------------------------------------


class BackupRestoreProcess(mp.Process):
    """The restore worker.

    Three subclasses used to carry the whole restore body each; what differed was
    the domain wiring, which the descriptor now supplies (§2). A fresh instance is
    created per request instead of re-`__init__`ing a module-level singleton, and the
    child takes the job slot itself - so the parent's refusal and the child's refusal
    come from one source of truth, and two restores can never interleave even if the
    parent's check loses the race.
    """

    def __init__(self, descriptor: BackupDescriptor, internal: bool):
        mp.Process.__init__(self)
        self.exit = mp.Event()
        self.name = "BackupRestoreProcess"
        self.descriptor = descriptor
        self.internal = internal

    def start(self) -> None:
        # Python 3.14 default `forkserver` pickles this object and re-imports the module in
        # a cold child, where `from .views import ...` above needs an app registry that is
        # not loaded yet - so `run()`'s `django.setup()` is never reached and the restore
        # died with "Backup restore was not successful!". Pinning `fork` keeps the child on
        # the parent's loaded registry; `docker/lib/sitecustomize.py` does the same at
        # interpreter start-up inside the container. See shared/mp_start.py.
        mp_start.ensure_fork_start_method()
        mp.Process.start(self)

    def shutdown(self) -> None:
        self.exit.set()

    def run(self) -> None:
        # prompts/02 §6.1: bootstrap per child process, inside run() - spawn- and
        # forkserver-safe as well as fork-safe.
        django.setup()
        connections.close_all()  # child processes need to start new connections

        service = BackupService(self.descriptor)
        try:
            with advisory_job_slot(self.descriptor.scope):
                service.perform_restore(self.internal)
        except BackupBusy:
            logger.warning("backup scope=%s event=restore_refused reason=job_slot_held", self.descriptor.scope)
            service.log_event("Work on backup restore is already ongoing!")
        except Exception as error_message:
            # The event log is what the frontend reads; the traceback is what the
            # operator reads. Both stay, so a failed restore is not silent (§3.3).
            logger.exception("backup scope=%s event=restore_failed", self.descriptor.scope)
            service.log_event("Error: " + str(error_message))


# ----------------------------------------------------------------------------------
# The 24 routes: one base class, one verb mixin per operation (§2, §6.5)
# ----------------------------------------------------------------------------------


class BackupAPIView(APIView):
    """Authentication plus the service handle, shared by the backup views of all
    three apps.

    §3.5: "not allowed" and "failed" stop being the same answer. A credential that
    is missing, expired, undecodable or lacks the superuser claim keeps exactly the
    response the frontend sees today (HTTP 401 with `authentication_failed`'s cookie
    clearing, or HTTP 403 from `check_authentication_superuser`). A database failure
    is no longer reported as an authentication failure: `DatabaseError` /
    `InterfaceError` propagate and answer DRF's 500. That is the deliberate
    contract decision listed in the prompt 06 report - a DB outage said "log out and
    in again", which sent operators to the wrong place.
    """

    service: BackupService  # set by each per-app view subclass

    def authorize(self, request) -> bool:
        """True when the session is authenticated and the claim says superuser."""
        try:
            payload = check_authentication(request)
        except (DatabaseError, InterfaceError):
            logger.exception("backup scope=%s event=authentication_query_failed", self.service.scope)
            raise
        except Exception as error:
            # Broad on purpose: `check_authentication` re-raises whatever it caught,
            # and with no cookie present it executes a bare `raise` (RuntimeError).
            # The reason class is logged; no token material is (prompts/05 §3.8).
            logger.info(
                "backup scope=%s event=authentication_rejected detail=%s", self.service.scope, type(error).__name__
            )
            return False

        check_authentication_superuser(payload)  # HTTP 403, unchanged
        return True


class StatusViewMixin:
    """GET `get-<domain>-backup-status` -> `{"internal": {...}, "external": {...}}`."""

    def get(self, request):
        if not self.authorize(request):
            return authentication_failed(request)
        return Response(self.service.status())


class InternalBackupViewMixin:
    """GET `create-<domain>-internal-backup` -> `{"last_update": "..."}`.

    A GET that writes, as `docs/api/shared.md` §4 records; re-verbing it is not
    prompt 06's to do (§6.5 keeps paths and verbs).
    """

    def get(self, request):
        if not self.authorize(request):
            return authentication_failed(request)
        return Response({"last_update": self.service.create_internal()})


class ExternalBackupCreateViewMixin:
    """GET `create-<domain>-external-backup` -> `{"last_update": "..."}`."""

    def get(self, request):
        if not self.authorize(request):
            return authentication_failed(request)
        return Response({"last_update": self.service.create_external()})


class ExternalBackupViewMixin:
    """GET downloads, PUT uploads - one class mounted on two paths, as before (§4)."""

    def get(self, request):
        if not self.authorize(request):
            return authentication_failed(request)
        return self.service.download()

    def put(self, request):
        if not self.authorize(request):
            return authentication_failed(request)
        return Response({"last_update": self.service.upload(request.data)})


class RestoreBackupViewMixin:
    """PUT `restore-<domain>-backup` -> `{}`; the body IS the `internal` boolean."""

    def put(self, request):
        if not self.authorize(request):
            return authentication_failed(request)
        self.service.start_restore(request.data)
        return Response()


class GetBackupEventLogViewMixin:
    """GET `get-<domain>-backup-event-log-data` -> the list of event rows."""

    def get(self, request):
        if not self.authorize(request):
            return authentication_failed(request)
        return Response(self.service.event_logs())


class ClearBackupEventLogViewMixin:
    """GET `clear-<domain>-backup-event-log-data` -> `{}`; a GET that deletes rows."""

    def get(self, request):
        if not self.authorize(request):
            return authentication_failed(request)
        self.service.clear_event_logs()
        return Response()
