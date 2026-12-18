"""Prompt 06 (Phase 3c) backup suite (prompts/06-sub-shared-backup.md, DoD items 1-6).

What is asserted here, in the order of the report it belongs to:

* **the 24 routes** - all three apps mount the same 8 view classes; unauthenticated
  behaviour is compared against the frozen body the 350-row matrix captured for
  `shared`, and the verb sets are read out of the classes themselves;
* **§1.1** - two hostile archive fixtures (a path member and a symlink member) are
  refused, and the process CWD is proven untouched by every backup path;
* **§1.2** - payloads are JSON, a legacy pickle still restores, and with the switch
  off the pickle reader is unreachable;
* **§1.3** - key derivation survives a full 32-byte key that the old derivation could
  not, and key versioning gives a zero-downtime rotation;
* **§3.1/§3.2/§3.3/§3.4/§3.5** - write-first archive replacement, temporary scratch
  directories, one job slot per app (including the cross-session case), an all-or-nothing
  restore, and a database failure that is no longer answered as HTTP 401;
* the descriptor inventories `docs/backup-subsystem.md` prints.

Every test overrides `MEDIA_ROOT` into its own `tmp_path`, so nothing in here writes
into `files/backups/` of the checkout, and each backup path is checked for CWD
leftovers with a directory snapshot taken before the call.
"""

import io
import json
import os
import pickle
import re
import tarfile
import uuid
from pathlib import Path

import pytest
from django.conf import settings
from django.test import Client
from datetime import UTC, datetime

API = "/api/"

# `docs/api/shared.md` §4 and the frozen 401 body of `authentication_failed`.
AUTH_FAILED_BODY = '{"detail":["Login credentials expired or not accepted! Please log out and in again!"]}'

WORDS = {"profiles": "profiles", "resources": "resources", "runsheets": "runsheets"}

PATHS = {
    "status": "get-{word}-backup-status",
    "internal": "create-{word}-internal-backup",
    "external": "create-{word}-external-backup",
    "download": "download-{word}-external-backup",
    "upload": "upload-{word}-external-backup",
    "restore": "restore-{word}-backup",
    "log": "get-{word}-backup-event-log-data",
    "clear": "clear-{word}-backup-event-log-data",
}

# Verbs implemented per view class - writing GETs and download/upload-by-verb are
# quirks of the frozen API, not something prompt 06 may fix (§6.5).
VERBS = {
    "status": ("GET",),
    "internal": ("GET",),
    "external": ("GET",),
    "download": ("GET", "PUT"),
    "upload": ("GET", "PUT"),
    "restore": ("PUT",),
    "log": ("GET",),
    "clear": ("GET",),
}


def cookie_header_for(user, **claim_overrides):
    """The access cookie, minted the way `LoginMixin.make_jwt` does (prompts/05 §3.4).

    Returned as the `Client(headers=...)` mapping the test client takes - a list of
    pairs is not accepted (`HttpHeaders.to_wsgi_names` wants `.items()`), which is
    the same shape tests/test_shared_auth.py::cookie_header settled on.
    """
    import jwt

    from datetime import datetime, timedelta

    payload = {
        "id": str(user.id),
        "tag": user.name,
        "exp": (datetime.now(UTC) + timedelta(hours=8)).timestamp(),
        "stf": user.is_staff,
        "spr": user.is_superuser,
        "res": user.restrict_access,
        "acc": user.runsheet_access,
    }
    payload.update(claim_overrides)
    return {"Cookie": f"{settings.HTTP_ONLY_COOKIE}=" + jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")}


def client_for(user, **claim_overrides):
    """One client per cookie state; `headers=` is the supported spelling (see
    tests/test_shared_auth.py::cookie_header)."""
    return Client(headers=cookie_header_for(user, **claim_overrides), raise_request_exception=False)


def anonymous_client():
    return Client(raise_request_exception=False)


def call(client, verb, path, body=None):
    """Verb-exact request, JSON body only where the verb takes one."""
    method = getattr(client, verb.lower())
    if verb == "GET":
        return method(API + path)
    if body is None:
        return method(API + path, data=b"{}", content_type="application/json")
    if isinstance(body, (dict, list, bool)):
        return method(API + path, data=json.dumps(body), content_type="application/json")
    return method(API + path, data=body, content_type="text/plain")


def cwd_snapshot():
    return sorted(os.listdir("."))


def detail_of(response):
    return json.loads(response.content.decode()).get("detail", "")


@pytest.fixture
def media_root(tmp_path, settings):
    """Every archive of the test must land under tmp_path, never in the checkout."""
    root = tmp_path / "media"
    root.mkdir()
    settings.MEDIA_ROOT = root
    return root


@pytest.fixture
def super_user():
    """A plain superuser row; the backup views only need the `spr` claim plus a session."""
    from shared.models import User

    return User.objects.create(
        name="boss",
        email="boss@example.com",
        username="boss@example.com",
        password="unused",
        is_superuser=True,
        is_staff=True,
        is_active=True,
    )


VIEW_NAMES = {
    "status": "BackupStatusView",
    "internal": "CreateInternalBackupView",
    "external": "CreateExternalBackupView",
    "download": "ExternalBackupView",
    "upload": "ExternalBackupView",
    "restore": "RestoreBackupView",
    "log": "GetBackupEventLog",
    "clear": "ClearBackupEventLog",
}


@pytest.mark.django_db
@pytest.mark.parametrize("word", sorted(WORDS))
@pytest.mark.parametrize("route", sorted(PATHS))
def test_all_24_backup_routes_keep_their_frozen_anonymous_answers(word, route):
    """Same 8 classes, same paths, same verbs, same bodies - three times over.

    `AUTH_FAILED_BODY` is byte-for-byte what the 350-row matrix captured for the
    shared app (tests/fixtures/shared_unauthenticated_matrix.json); the other two apps
    were never probed, so this file measures their 401 for the first time - and it must
    match, since the code they run is now the same code.
    """
    client = anonymous_client()
    path = PATHS[route].format(word=word)

    for verb in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        response = call(client, verb, path, body={"junk": "junk"})
        if verb in VERBS[route]:
            assert response.status_code == 401, f"{path} {verb}: {response.content[:120]}"
            assert response.content.decode() == AUTH_FAILED_BODY, f"{path} {verb}"
        else:
            assert response.status_code == 405, f"{path} {verb}: {response.content[:120]}"
            assert "not allowed" in response.content.decode(), path


def test_the_three_apps_mount_the_same_view_set_and_verb_set():
    """§6.5: 24 routes still, and no verb moved onto a different view.

    The verbs are read out of the classes, not out of `urls.py`: a verb that drifted
    back onto a view would be caught even if its path stayed where it was.
    """
    import resources.services
    import runsheets.services
    import shared.services
    from shared.backup import BackupAPIView

    modules = {"profiles": shared.services, "resources": resources.services, "runsheets": runsheets.services}
    for word, module in modules.items():
        for route, verbs in VERBS.items():
            view = getattr(module, VIEW_NAMES[route])
            assert issubclass(view, BackupAPIView), f"{module.__name__}.{VIEW_NAMES[route]}"
            present = tuple(verb.upper() for verb in ("get", "put", "post", "patch", "delete") if hasattr(view, verb))
            assert present == verbs, f"{word} {route}: {present} != {verbs}"


def test_the_per_app_descriptors_match_the_tables_they_replaced():
    """The consolidation is only correct if each descriptor names its own app's wiring."""
    from resources.services import RESOURCES_BACKUP
    from runsheets.services import RUNSHEETS_BACKUP
    from shared.services import PROFILES_BACKUP

    assert [d.file_field for d in PROFILES_BACKUP.descriptor.domains] == ["users"]
    assert [d.file_field for d in RESOURCES_BACKUP.descriptor.domains] == [
        "sampletypes",
        "categories",
        "recipes",
        "tools",
        "qualifications",
    ]
    assert [d.file_field for d in RUNSHEETS_BACKUP.descriptor.domains] == ["headers", "groups", "steps"]

    int_domains = {d.file_field for d in RESOURCES_BACKUP.descriptor.domains if d.pk_type is int}
    assert int_domains == {"recipes", "qualifications"}
    int_domains = {d.file_field for d in RUNSHEETS_BACKUP.descriptor.domains if d.pk_type is int}
    assert int_domains == {"groups", "steps"}

    assert [
        PROFILES_BACKUP.descriptor.archive_word,
        RESOURCES_BACKUP.descriptor.archive_word,
        RUNSHEETS_BACKUP.descriptor.archive_word,
    ] == ["users", "resources", "sheets"]


@pytest.mark.django_db
def test_internal_backup_then_external_download_upload_restore(media_root, super_user):
    """The §4 round trip: create -> external -> download -> upload -> restore.

    `perform_restore()` is the synchronous path of the restore (the HTTP route starts
    a worker process, which a test must not do against the scratch database); everything
    up to it goes through the URLs.
    """
    from django.core.files.storage import default_storage
    from django.core.files.uploadedfile import SimpleUploadedFile

    from shared.models import BackupExternal, BackupInternal, BackupEventLog, User
    from shared.services import PROFILES_BACKUP

    client = client_for(super_user)
    before = cwd_snapshot()

    def create_backup(word):
        response = call(client, "GET", PATHS["internal"].format(word=word))
        assert response.status_code == 200, response.content[:200]
        return json.loads(response.content)["last_update"]

    first = create_backup("profiles")
    internal = BackupInternal.objects.get(pk=1)
    assert internal.users.name == "backups/int_bu_users.json"
    assert default_storage.exists(internal.users.name), "§3.1: the archive is written first"
    payload = json.loads(internal.users.read().decode("utf-8"))
    assert [item["email"] for item in payload] == ["boss@example.com"]

    # A second creation replaces the archive: the new file is committed, and only then
    # does the file it replaced disappear. (`last_update` has minute resolution - the
    # serializer's format - so two runs inside one minute compare equal; the file names
    # are the observable part.)
    previous_name = internal.users.name
    second = create_backup("profiles")
    assert second >= first
    internal.refresh_from_db()
    assert internal.users.name != previous_name
    assert default_storage.exists(internal.users.name)
    assert not default_storage.exists(previous_name), "§3.1: the old file went only after the new one was in"

    response = call(client, "GET", PATHS["external"].format(word="profiles"))
    assert response.status_code == 200, response.content[:200]
    assert set(json.loads(response.content)) == {"last_update"}
    external = BackupExternal.objects.get(pk=1)
    assert external.backup.name == "backups/ext_bu_users.tar.gz"
    with tarfile.open(default_storage.path(external.backup.name), "r:gz") as tar:
        assert tar.getnames() == ["ext_bu_users.encrypted"]

    response = call(client, "GET", PATHS["download"].format(word="profiles"))
    assert response.status_code == 200
    downloaded = b"".join(response.streaming_content)
    with open(default_storage.path(external.backup.name), "rb") as handle:
        stored = handle.read()
    assert downloaded == stored, "download must return the stored archive byte for byte"

    # The upload is what the frontend does: the same archive, PUT back as multipart.
    # `Client.put`'s default `content_type` is `application/octet-stream`, which DRF
    # rejects with 415 - `MULTIPART_CONTENT` has to be passed explicitly for a data
    # dict that carries a file.
    from django.test.client import MULTIPART_CONTENT

    uploaded = client.put(
        API + PATHS["upload"].format(word="profiles"),
        data={"backup": SimpleUploadedFile("ext_bu_users.tar.gz", downloaded)},
        content_type=MULTIPART_CONTENT,
    )
    assert uploaded.status_code == 200, uploaded.content[:200]
    assert set(json.loads(uploaded.content)) == {"last_update"}
    external.refresh_from_db()
    assert default_storage.exists(external.backup.name), "the uploaded archive is stored"

    # One more user that the archive never carried: a restore must remove it again.
    # `User.name` is a 4-character field, hence the short name.
    User.objects.create(
        name="stra",
        email="stray@example.com",
        username="stray@example.com",
        password="unused",
        is_superuser=False,
        is_staff=False,
        is_active=True,
    )
    PROFILES_BACKUP.perform_restore(internal=False)

    assert User.objects.filter(email="boss@example.com").exists()
    assert not User.objects.filter(email="stray@example.com").exists(), "§3.4: prune runs again"
    messages = [event.message for event in BackupEventLog.objects.order_by("id")]
    assert "Backup restore from external backup file started" in messages
    assert "Backup restore of one table finished" in messages
    assert "Backup restore from external backup file finished" in messages

    assert cwd_snapshot() == before, "§3.2: no backup path may write into the process CWD"


# ---------------------------------------------------------------------------------
# H2 (prompts/23 §3) - the restore path under the unique `openid` constraint
# ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_H2_restore_of_a_duplicate_openid_archive_resolves_the_duplicates(media_root, super_user):
    """prompts/23 §3: a pre-migration archive (two rows, one openid) restores cleanly.

    Before `shared/migrations/0003` the database could hold two users with one
    openid, and an archive taken from such a database carries that duplication.
    The constraint makes the column unique, so the question §3 asks is what a
    restore of such an archive does now. Measured answer: nothing breaks —
    `UserBackupSerializer` makes `openid` read-only (DRF's `editable=False`
    handling; verified: `read_only=True`, `validators=[]`, `required=False`), so
    the archive *carries* openid but never *writes* it. Both rows are new here,
    each takes the model's fresh `uuid.uuid4` default, and the duplicate is
    resolved at restore time instead of being carried across it.
    """
    from shared.models import BackupEventLog, BackupInternal, User
    from shared.services import PROFILES_BACKUP

    client = client_for(super_user)

    arc = User.objects.create(
        name="arc1", email="arc@example.com", username="arc@example.com", password="unused", is_active=True
    )
    twin = User.objects.create(
        name="twn1", email="twin@example.com", username="twin@example.com", password="unused", is_active=True
    )
    assert call(client, "GET", PATHS["internal"].format(word="profiles")).status_code == 200

    # The archive really does carry openid (serialized, never deserialized).
    internal = BackupInternal.objects.get(pk=1)
    payload = json.loads(internal.users.read().decode("utf-8"))
    by_email = {item["email"]: item for item in payload}
    assert by_email["arc@example.com"]["openid"] == str(arc.openid)

    # Simulate the pre-migration state in the archive: both rows carry one openid.
    # The live database cannot hold this after 0003 - only the archive can.
    shared = str(arc.openid)
    by_email["arc@example.com"]["openid"] = shared
    by_email["twin@example.com"]["openid"] = shared
    from django.core.files.base import ContentFile

    internal.users = ContentFile(json.dumps(payload).encode("utf-8"), name=internal.users.name)
    internal.save()

    # Both archived pks are gone, so both rows are restored as new rows.
    User.objects.filter(pk__in=[arc.pk, twin.pk]).delete()
    PROFILES_BACKUP.perform_restore(internal=True)

    messages = [event.message for event in BackupEventLog.objects.order_by("id")]
    assert "Backup restore of one table finished" in messages
    assert "Backup restore from internal backup file finished" in messages
    assert not [message for message in messages if message.startswith("Error:")], messages

    restored_arc = User.objects.get(pk=arc.pk)
    restored_twin = User.objects.get(pk=twin.pk)
    assert restored_arc.openid != shared and restored_twin.openid != shared, "new rows take the fresh default"
    assert restored_arc.openid != restored_twin.openid, "the duplicate is resolved at restore time"


@pytest.mark.django_db
def test_H2_restore_into_a_database_holding_another_user_with_the_archived_openid(media_root, super_user):
    """prompts/23 §3: the collision the prompt names, and why it cannot fire.

    "Restoring a profile archive into a database that already holds another user
    with that openid." Constructed for real: the archived user is deleted and a
    *different* user (different pk) is created holding the archived openid - legal
    under the constraint, because only one row holds it at a time. The restore
    then re-creates the archived row at its archived pk: `openid` is read-only, so
    the new row takes a fresh default and never touches the squatter's value; the
    squatter is pruned (§3.4, rows the archive does not carry). No IntegrityError,
    no "Error:" in the event log, the restore finishes.

    The HTTP route's shape for failures that do exist is unchanged:
    `BackupRestoreProcess.run` catches everything and logs "Error: ..." plus a
    traceback - a logged, survivable failure, never an unhandled 500. No contract
    change was needed, because openid cannot produce a failure on this path.
    """
    from shared.models import BackupEventLog, User
    from shared.services import PROFILES_BACKUP

    client = client_for(super_user)

    archived = User.objects.create(
        name="arc2", email="arc2@example.com", username="arc2@example.com", password="unused", is_active=True
    )
    archived_openid = archived.openid
    assert call(client, "GET", PATHS["internal"].format(word="profiles")).status_code == 200

    # The archived user is gone; a different user now holds that openid.
    User.objects.filter(pk=archived.pk).delete()
    squatter = User.objects.create(
        name="sqw1",
        email="sqw@example.com",
        username="sqw@example.com",
        password="unused",
        is_active=True,
        openid=archived_openid,
    )

    PROFILES_BACKUP.perform_restore(internal=True)

    messages = [event.message for event in BackupEventLog.objects.order_by("id")]
    assert "Backup restore of one table finished" in messages
    assert not [message for message in messages if message.startswith("Error:")], messages

    restored = User.objects.get(pk=archived.pk)
    assert restored.email == "arc2@example.com"
    assert restored.openid != archived_openid, "the restored row takes a fresh default, never the squatter's"
    assert not User.objects.filter(pk=squatter.pk).exists(), "§3.4: the squatter is pruned"


# ---------------------------------------------------------------------------------
# §1.1 - tar members of a client-supplied archive
# ---------------------------------------------------------------------------------


def make_archive(path, members):
    """Build an archive whose members the caller dictates.

    A member is `(name, kind, payload)`; `kind` is the classification
    `extract_archive` has to refuse or accept.
    """
    with tarfile.open(str(path), "w:gz") as tar:
        for name, kind, payload in members:
            info = tarfile.TarInfo(name)
            if kind == "file":
                info.size = len(payload)
                with io.BytesIO(payload) as handle:
                    tar.addfile(info, handle)
            else:
                info.type = {"link": tarfile.SYMTYPE, "dir": tarfile.DIRTYPE}[kind]
                if kind == "link":
                    info.linkname = payload
                tar.addfile(info)
    return str(path)


def workdir_of(tmp_path):
    made = tmp_path / "work"
    made.mkdir()
    return str(made)


@pytest.mark.parametrize(
    "member,reason",
    [
        ("../evil.txt", "path"),
        ("../../evil.txt", "path"),
        ("/etc/cron.d/evil", "path"),
        ("ext_bu_../users.encrypted", "path"),
        # Any name below a directory is refused as a path problem, before the allow-list
        # is consulted: this subsystem only ever writes bare names.
        ("deep/inside/evil.txt", "path"),
        ("ext_bu_users.evil", "not-allow-listed"),
    ],
)
def test_hostile_member_names_are_refused_before_extraction(tmp_path, member, reason):
    """The §4 fixture set: a `../evil` member, an absolute-path member and more.

    Under Python 3.12's default (`fully_trusted`) each of these wrote a file wherever
    the uwsgi user could write - the source tree, `~/.ssh/authorized_keys`, a module
    uwsgi imports. Nothing is written at all now: the allow-list runs first.
    """
    from shared.backup import BackupArchiveError, extract_archive

    archive = make_archive(tmp_path / "ext_bu_users.tar.gz", [(member, "file", b"payload")])
    workdir = workdir_of(tmp_path)

    with pytest.raises(BackupArchiveError) as caught:
        extract_archive(archive, workdir, ("ext_bu_users.encrypted",))

    assert reason in str(caught.value), str(caught.value)
    assert os.listdir(workdir) == [], "not one byte may be extracted before the check passes"
    assert not (tmp_path / "evil.txt").exists()
    assert not (tmp_path.parent / "evil.txt").exists()
    assert not Path("/etc/cron.d/evil").exists()


@pytest.mark.parametrize("kind", ["link", "dir"])
def test_symlink_and_directory_members_are_refused(tmp_path, kind):
    """A symlink member is the other half of the §1.1 write primitive: its *name* can
    be allow-listed, and it still writes through to whatever target it names.
    """
    from shared.backup import BackupArchiveError, extract_archive

    sentinel = tmp_path / "sentinel.txt"
    sentinel.write_bytes(b"must survive")
    target = str(sentinel) if kind == "link" else "must survive"
    archive = make_archive(tmp_path / "ext_bu_users.tar.gz", [("ext_bu_users.encrypted", kind, target)])

    with pytest.raises(BackupArchiveError) as caught:
        extract_archive(archive, workdir_of(tmp_path), ("ext_bu_users.encrypted",))

    assert "not-a-regular-file" in str(caught.value), str(caught.value)
    assert sentinel.read_bytes() == b"must survive"


def test_a_well_formed_archive_extracts_only_into_the_directory_it_is_given(tmp_path):
    """The same code on a good archive: the files land in the temp directory, and the
    process CWD is untouched - which is what the old `tar.extractall()` could not say.
    """
    from shared.backup import extract_archive

    archive = make_archive(tmp_path / "ext_bu_users.tar.gz", [("ext_bu_users.encrypted", "file", b"payload")])
    workdir = workdir_of(tmp_path)
    before = cwd_snapshot()

    extract_archive(archive, workdir, ("ext_bu_users.encrypted",))

    assert os.listdir(workdir) == ["ext_bu_users.encrypted"]
    with open(os.path.join(workdir, "ext_bu_users.encrypted"), "rb") as handle:
        assert handle.read() == b"payload"
    assert cwd_snapshot() == before, "§3.2: extraction may not write into the CWD"


def test_members_that_the_descriptor_expects_have_to_be_present(tmp_path):
    """An archive that passes the allow-list but lacks a domain's file: the frozen
    answer is the one the views already gave, `Files are missing!`."""
    from shared.backup import BackupArchiveError, extract_archive

    archive = make_archive(tmp_path / "ext_bu_users.tar.gz", [("ext_bu_categories.encrypted", "file", b"payload")])

    with pytest.raises(BackupArchiveError) as caught:
        extract_archive(archive, workdir_of(tmp_path), ("ext_bu_users.encrypted",))

    assert str(caught.value) == "Files are missing!"


def test_an_archive_that_expands_beyond_the_limit_is_refused(tmp_path, settings):
    """§1.1: the serializer's size limit applies to the upload, not to what it inflates
    to. The member sizes are summed before extraction, so a small bomb stops here."""
    from shared.backup import BackupArchiveError, extract_archive

    settings.BACKUP_MAX_UNCOMPENDED_BYTES = 64
    archive = make_archive(tmp_path / "ext_bu_users.tar.gz", [("ext_bu_users.encrypted", "file", b"x" * 4096)])

    with pytest.raises(BackupArchiveError) as caught:
        extract_archive(archive, workdir_of(tmp_path), ("ext_bu_users.encrypted",))

    assert "beyond the configured limit" in str(caught.value), str(caught.value)


# ---------------------------------------------------------------------------------
# §1.2 - payload encoding; the one place a pickle is still deserialised
# ---------------------------------------------------------------------------------


@pytest.fixture
def azura_log():
    """Records of the project's `azura` logger, which does not propagate to pytest.

    The legacy pickle path has to be loud: an archive read through it is a deployment
    that has not finished migrating, and `docs/backup-rotation.md` §4 tells the operator
    what to do about it.
    """
    import logging

    from shared import backup as backup_module

    records = []

    class Collector(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    handler = Collector(level=logging.DEBUG)
    backup_module.logger.addHandler(handler)
    try:
        yield records
    finally:
        backup_module.logger.removeHandler(handler)


def test_a_payload_written_by_a_backup_is_json(tmp_path):
    """§1.2: the payload of an internal archive is JSON, on disk and when read back."""
    from shared.backup import read_payload, write_payload

    payload = [{"id": "3b1d2f6c-0000-4000-8000-000000000001", "email": "boss@example.com"}]
    path = str(tmp_path / "int_bu_users.json")
    write_payload(path, payload)

    with open(path, "rb") as handle:
        raw = handle.read()
    assert raw[:1] == b"[", "the file starts with JSON, not with a pickle frame byte"
    assert json.loads(raw.decode("utf-8")) == payload
    assert read_payload(raw, "int_bu_users.json") == payload


def test_a_legacy_pickle_payload_still_restores_and_says_so(settings, azura_log):
    """Default on: an archive written by the old code is readable, one warning per read."""
    from shared.backup import read_payload

    settings.BACKUP_ALLOW_LEGACY_PICKLE = True
    payload = [{"id": "3b1d2f6c-0000-4000-8000-000000000001", "email": "boss@example.com"}]
    body = pickle.dumps(payload)

    assert read_payload(body, "ext_bu_users.encrypted") == payload
    assert any("legacy_pickle_payload_read" in line for line in azura_log), azura_log
    assert "ext_bu_users.encrypted" in "".join(azura_log), "the warning names the source"


def test_the_legacy_switch_off_makes_a_pickle_archive_unreadable(settings):
    """The other half of the switch: after the last legacy archive is replaced, the
    operator sets `AZURA_BACKUP_ALLOW_LEGACY_PICKLE=false` and this becomes an error."""
    from shared.backup import BackupArchiveError, read_payload

    settings.BACKUP_ALLOW_LEGACY_PICKLE = False
    body = pickle.dumps([{"id": "x", "email": "boss@example.com"}])

    with pytest.raises(BackupArchiveError) as caught:
        read_payload(body, "ext_bu_users.encrypted")

    assert "legacy pickle archives are disabled" in str(caught.value), str(caught.value)
    # A JSON payload is unaffected by the switch.
    assert read_payload(b'[{"email": "boss@example.com"}]', "int_bu_users.json") == [{"email": "boss@example.com"}]


def deserialisers_in(source_path):
    """Count the dangerous deserialisation calls a file performs, from its AST.

    A text grep cannot answer this question, because the docstrings in `shared/backup.py`
    quote the old code they replaced (`tar.extractall()`, `pickle.load`). Only the
    syntax tree knows what the module actually calls.
    """
    import ast

    tree = ast.parse(Path(source_path).read_text(encoding="utf-8"))
    pickles, unfiltered = [], []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            attribute = getattr(node.func, "attr", None)
            holder = getattr(node.func, "value", None)
            if attribute in ("load", "loads") and getattr(holder, "id", "") == "pickle":
                pickles.append(node)
            if attribute == "extractall" and "filter" not in {keyword.arg for keyword in node.keywords}:
                unfiltered.append(node)
    return pickles, unfiltered


def test_the_gated_reader_is_the_only_deserialiser_left():
    """The DoD grep, as a test: one `pickle.loads`, inside the explicitly named function,
    and no `extractall` without an explicit `filter="data"` anywhere in the apps."""
    import inspect

    from shared import backup

    pickles, unfiltered = deserialisers_in("shared/backup.py")
    assert len(pickles) == 1, pickles
    assert not unfiltered

    # The single call is reachable only through the setting-gated, warning-emitting path.
    assert "pickle.loads(content)" in inspect.getsource(backup.legacy_pickle_loads)
    assert "settings.BACKUP_ALLOW_LEGACY_PICKLE" in inspect.getsource(backup.read_payload)
    assert 'tar.extractall(workdir, members=accepted, filter="data")' in inspect.getsource(backup.extract_archive)

    for app in ("shared", "resources", "runsheets", "scheduling", "backend"):
        for path in Path(app).rglob("*.py"):
            found, bad = deserialisers_in(str(path))
            if path.name != "backup.py":
                assert found == [], f"{path}: a pickle load outside shared/backup.py"
            assert not bad, f"{path}: extractall without filter='data'"


# ---------------------------------------------------------------------------------
# §1.3 - key material and key versioning
# ---------------------------------------------------------------------------------


def test_a_full_32_byte_key_still_produces_a_usable_fernet_key():
    """§1.3 trap 1, measured: the naive derivation is not a key at all.

    `base64.b64encode` of those 32 raw bytes is `+//+/QAA...`; `Fernet()` demands the
    url-safe alphabet and raises `ValueError: Fernet key must be 32 url-safe
    base64-encoded bytes` - in production, the day an operator rotates the key.
    """
    import base64

    from cryptography.fernet import Fernet

    from shared.backup import _fernet_key_bytes

    value = int.from_bytes(b"\xfb\xff\xfe\xfd" + b"\x00" * 28, "big")
    key = _fernet_key_bytes(value)
    assert len(key) == 44 and b"+" not in key and b"/" not in key
    Fernet(key)

    with pytest.raises(ValueError):
        Fernet(base64.b64encode(value.to_bytes(32, "big")))

    # A historical key is a ~50-bit integer (prompts/00-CONTEXT.md S11): both encodings
    # coincide for values small enough that their base64 carries no `+` or `/`, which is
    # why switching to url-safe invalidates no archive that exists today.
    #
    # The value below is **synthetic** and only its *shape* matters: 0x2a bytes make the
    # 6-bit groups 10 and 42, so neither `+` nor `/` can appear. The digits of the real
    # retired key are deliberately not carried in any tracked file -
    # `tests/test_settings.py::test_legacy_secret_literals_are_not_in_tracked_source`
    # fails for a file that holds them, and the guard's own file keeps its copy base64-encoded
    # for the same reason (see `_LEGACY_SECRETS_B64`). Where the real value IS pinned:
    # `tests/test_settings.py::test_backup_encryption_key_is_never_rotated_by_accident` reads
    # it out of the untracked `backend/settings_local.py`. Whenever such a v1-shaped key is
    # configured on this machine, the same claim is re-checked against it here.
    historical = int.from_bytes(b"\x2a" * 6, "big")  # 46 bits: the width class v1's 50 sits in
    assert _fernet_key_bytes(historical) == base64.b64encode(historical.to_bytes(32, "big"))

    retired = int(getattr(settings, "BACKUP_ENCRYPTION_KEY", 0) or 0)
    if 0 < retired < 2**64:  # a v1-shaped key from settings_local.py / the env var
        assert _fernet_key_bytes(retired) == base64.b64encode(retired.to_bytes(32, "big"))


def test_an_archive_written_with_a_previous_key_version_still_decrypts(tmp_path, settings):
    """The zero-downtime rotation of `docs/backup-rotation.md` §1-§3.

    v1 wrote the archive; v2 became current and v1 is listed in
    `BACKUP_ENCRYPTION_KEY_VERSIONS`. Decrypting reports which candidate worked (an
    index, never key material), and dropping the version from the list is what makes
    the archive unreadable again.
    """
    from shared.backup import BackupArchiveError, _fernet_key_bytes, decrypt_file, encrypt_file, fernet_keys

    # Neither key here is the production one: the retired key's digits may not sit in a
    # tracked file (see test_legacy_secret_literals_are_not_in_tracked_source in
    # tests/test_settings.py), and the rotation mechanics below depend only on the *shapes* -
    # a v1 in the width class archives written today fall in (46 bits here, v1's was 50,
    # prompts/00-CONTEXT.md S11), and a full 32-byte v2 as a rotated key would be.
    v1 = int.from_bytes(b"\x2a" * 6, "big")
    v2 = int.from_bytes(b"\x11" * 32, "big")

    settings.BACKUP_ENCRYPTION_KEY = v1
    settings.BACKUP_ENCRYPTION_KEY_VERSIONS = []
    plain = tmp_path / "int_bu_users.json"
    plain.write_text('[{"email": "boss@example.com"}]')
    encrypted = tmp_path / "ext_bu_users.encrypted"
    encrypt_file(str(plain), str(encrypted))

    settings.BACKUP_ENCRYPTION_KEY = v2
    settings.BACKUP_ENCRYPTION_KEY_VERSIONS = [v1]
    assert fernet_keys() == [_fernet_key_bytes(v2), _fernet_key_bytes(v1)]

    out = tmp_path / "ext_bu_users.payload"
    assert decrypt_file(str(encrypted), str(out)) == 1, "index 1: a previous version worked"
    assert out.read_text() == plain.read_text()

    # Writing never uses an old version: re-encrypting now produces an archive v1 cannot
    # open, which is what lets the list shrink back to one entry afterwards.
    encrypt_file(str(out), str(encrypted))
    assert decrypt_file(str(encrypted), str(out)) == 0

    # Dropping v1 from the list is what finally retires it: an archive still written
    # with v1 stops being readable - the reason the runbook re-encrypts before shrinking.
    settings.BACKUP_ENCRYPTION_KEY = v1  # the writer is still on v1...
    encrypt_file(str(plain), str(encrypted))
    settings.BACKUP_ENCRYPTION_KEY = v2  # ... the reader is on v2 alone
    settings.BACKUP_ENCRYPTION_KEY_VERSIONS = []
    with pytest.raises(BackupArchiveError) as caught:
        decrypt_file(str(encrypted), str(out))
    assert str(caught.value) == "File decryption failed!"


# ---------------------------------------------------------------------------------
# §3.1 - an archive is replaced, never deleted first
# ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_a_failing_write_leaves_the_previous_archive_intact(media_root, super_user, monkeypatch):
    """The §3.1 regression test, with failure injection: the disk refuses, and the
    archive the operator already had must still be there.

    The code this replaces deleted the file *before* writing the new one, so a disk
    error, a validation edge or an interrupted request left no backup at all and no
    warning. This test fails against that order and passes against the new one.
    """
    from django.core.files.storage import FileSystemStorage

    from shared.models import BackupInternal

    client = client_for(super_user)
    assert call(client, "GET", PATHS["internal"].format(word="profiles")).status_code == 200
    stored = BackupInternal.objects.get(pk=1).users.name
    assert FileSystemStorage().exists(stored)

    def disk_full(self, name, content):
        raise OSError("disk full")

    monkeypatch.setattr(FileSystemStorage, "save", disk_full)
    response = call(client, "GET", PATHS["internal"].format(word="profiles"))
    assert response.status_code == 500, response.content[:200]

    assert BackupInternal.objects.get(pk=1).users.name == stored
    assert FileSystemStorage().exists(stored), "§3.1: a failed replacement destroys nothing"


@pytest.mark.django_db
def test_a_put_that_carries_no_archive_keeps_the_stored_one(media_root, super_user):
    """`PUT {"junk": 1}` on the upload route answers 200 with `last_update` - every
    field of these serializers is optional, which is measured behaviour (§6.5). It used
    to delete the stored archive on its way to saving nothing back.
    """
    from django.core.files.storage import default_storage

    from shared.models import BackupExternal

    client = client_for(super_user)
    # The external archive is made from the internal one, so an internal backup has to
    # exist first; without it the route answers the frozen 500 `No existing backup found
    # to copy!` (asserted two tests below).
    assert call(client, "GET", PATHS["internal"].format(word="profiles")).status_code == 200
    assert call(client, "GET", PATHS["external"].format(word="profiles")).status_code == 200
    stored = BackupExternal.objects.get(pk=1).backup.name
    assert default_storage.exists(stored)

    response = call(client, "PUT", PATHS["upload"].format(word="profiles"), {"junk": 1})
    assert response.status_code == 200, response.content[:200]
    assert set(json.loads(response.content)) == {"last_update"}

    assert BackupExternal.objects.get(pk=1).backup.name == stored
    assert default_storage.exists(stored), "§3.1: nothing was replaced, so nothing was removed"


@pytest.mark.django_db
def test_the_external_route_refuses_to_invent_an_archive(media_root, super_user):
    """`create-*-external-backup` with nothing to copy: the frozen 500 pair, unchanged.

    `APIException` is not a `BackupArchiveError`, so the answer stays DRF's 500 with
    exactly the message the frontend was shown before - this is what `Response` shape
    preservation means for the mutating GETs (§6.5).
    """
    client = client_for(super_user)

    response = call(client, "GET", PATHS["external"].format(word="profiles"))
    assert response.status_code == 500, response.content[:200]
    assert detail_of(response) == "No existing backup found to copy!"

    # An internal row with no file behind it is the same refusal class as before.
    assert call(client, "GET", PATHS["internal"].format(word="profiles")).status_code == 200
    from shared.models import BackupInternal

    BackupInternal.objects.update(users=None)
    response = call(client, "GET", PATHS["external"].format(word="profiles"))
    assert response.status_code == 500, response.content[:200]
    assert detail_of(response) == "No existing backup found!"


# ---------------------------------------------------------------------------------
# Prompt 21 (F14) - a UUID foreign key is the one value `serializer.data` does not
# hand back as a JSON primitive. The encoder, the ordering of `create_internal`, and
# the round trips a domain that carries one has to survive.
# ---------------------------------------------------------------------------------


def make_sheet(header_code=210, owner="opn"):
    """The smallest runsheets domain that carries a UUID foreign key: one `Header`, one
    `Group` and one `Step`. `Group.header_id` / `Step.header_id` are `ForeignKey`s to the
    UUID-pk `Header`, so the groups/steps archives hold a raw `uuid.UUID` in `.data` - the
    F14 trigger. The date columns are supplied by hand because they are not nullable.
    """
    from runsheets.models import Group, Header, Step

    now = datetime(2026, 1, 15, 10, 30, tzinfo=UTC)
    header = Header.objects.create(
        code=header_code,
        title=f"title{header_code}",
        prefix="A",
        name=owner,
        state=0,
        created=now,
        last_update=now,
        earliest_date=now,
        completion_date=now,
        activation_date=now,
        filenames={},
    )
    group = Group.objects.create(header_id=header, label="A", size=4)
    step = Step.objects.create(
        header_id=header,
        previous_id=0,
        process_category="cat",
        process_recipe="rec",
        prefix=header.prefix,
        start=datetime(1990, 1, 1, tzinfo=UTC),
        stop=datetime(1990, 1, 1, tzinfo=UTC),
    )
    return header, group, step


@pytest.mark.django_db
def test_write_payload_round_trips_a_uuid_foreign_key_through_the_backup_serializer(media_root, super_user):
    """Prompt 21 §2: dump -> read -> feed the same serializer back in -> valid, and the
    foreign key comes back resolved to the same UUID, not a string that was never resolved.

    `GroupBackupSerializer` is `fields = "__all__"`, so `header_id` is a
    `PrimaryKeyRelatedField` and `.data` hands back the raw `uuid.UUID` - the exact value
    the stdlib encoder refused before `write_payload` gained `default=str` (defect F14).
    The archive holds the canonical hyphenated text; feeding it back through the same
    serializer resolves to the *same* `Header` row, which is what `_restore_domain` and
    `_check_integrity` rely on.
    """
    from runsheets.models import Group
    from runsheets.serializers import GroupBackupSerializer
    from shared.backup import read_payload, write_payload

    header, _, _ = make_sheet()

    payload = GroupBackupSerializer(Group.objects.order_by("id"), many=True).data
    # The raw `.data` still carries the model key object - this is the F14 trigger.
    assert isinstance(payload[0]["header_id"], uuid.UUID)

    path = str(Path(media_root) / "int_bu_groups.json")
    write_payload(path, payload)  # must not raise: `default=str` covers the UUID

    stored = read_payload(Path(path).read_bytes())
    # The archive holds canonical text, and that text parses back to the very same UUID.
    assert isinstance(stored[0]["header_id"], str)
    assert uuid.UUID(stored[0]["header_id"]) == header.id

    # And the string resolves through the serializer back to the same Header - it does not
    # stay a bare string, which is the round-trip guarantee §2 asks for.
    serializer = GroupBackupSerializer(data=stored, many=True)
    assert serializer.is_valid(), serializer.errors
    assert serializer.validated_data[0]["header_id"].pk == header.id


@pytest.mark.django_db
def test_internal_backup_of_a_non_empty_resources_domain_is_json(media_root, super_user):
    """Prompt 21 §4.2: the resources scope has the same shape - an int-pk domain carrying
    UUID foreign keys (`ProcessRecipe.category_id`) - and it works there too, not only in
    runsheets. Every stored archive is read back with `json.loads`, and the FK is the same
    UUID the archive was written from.
    """
    from resources.models import BackupInternal, ProcessCategory, ProcessRecipe

    category = ProcessCategory.objects.create(name="cat21")
    ProcessRecipe.objects.create(category_id=category, name="rec21")

    client = client_for(super_user)
    created = call(client, "GET", PATHS["internal"].format(word="resources"))
    assert created.status_code == 200, created.content[:300]

    stored = BackupInternal.objects.get(pk=1)
    recipes = json.loads(stored.recipes.read().decode("utf-8"))
    assert len(recipes) == 1
    assert uuid.UUID(recipes[0]["category_id"]) == category.id


@pytest.mark.django_db
def test_internal_then_external_then_restore_round_trips_a_uuid_foreign_key(media_root, super_user):
    """Prompt 21 §4.3: the full cycle on a runsheets sheet that carries a UUID foreign key.

    create internal -> external -> download -> upload -> restore, with the group and step
    deleted after the archive was made and before the restore, so the restore has to
    re-create them from the archive. They come back under their original primary keys and
    pointing at the original header - the UUID foreign key survived the whole JSON cycle.
    `perform_restore()` is the synchronous path (the HTTP route starts a worker process).
    """
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.test.client import MULTIPART_CONTENT

    from runsheets.models import Group, Header, Step
    from runsheets.services import RUNSHEETS_BACKUP

    header, group, step = make_sheet()
    client = client_for(super_user)

    assert call(client, "GET", PATHS["internal"].format(word="runsheets")).status_code == 200
    assert call(client, "GET", PATHS["external"].format(word="runsheets")).status_code == 200

    response = call(client, "GET", PATHS["download"].format(word="runsheets"))
    assert response.status_code == 200
    downloaded = b"".join(response.streaming_content)

    uploaded = client.put(
        API + PATHS["upload"].format(word="runsheets"),
        data={"backup": SimpleUploadedFile("ext_bu_sheets.tar.gz", downloaded)},
        content_type=MULTIPART_CONTENT,
    )
    assert uploaded.status_code == 200, uploaded.content[:200]

    # Delete what the archive carries, so the restore has to write it back from the archive.
    Step.objects.all().delete()
    Group.objects.all().delete()
    assert not Group.objects.exists() and not Step.objects.exists()

    RUNSHEETS_BACKUP.perform_restore(internal=False)

    restored_group = Group.objects.get(id=group.id)  # original pk, not a new one
    restored_step = Step.objects.get(id=step.id)  # original pk, not a new one
    assert restored_group.header_id_id == header.id
    assert restored_step.header_id_id == header.id
    assert Header.objects.get(id=header.id).code == header.code


@pytest.mark.django_db
def test_a_second_domain_failure_leaves_the_first_archive_and_the_row_untouched(media_root, super_user, monkeypatch):
    """Prompt 21 §3/§4.4: failure injection on the second domain's archive write.

    `create_internal` now serialises every domain into the temp directory *before* it
    replaces any archive, so a failure while writing the second domain's archive leaves
    the first domain's stored archive untouched and the `BackupInternal` row's
    `last_update` unadvanced, and the response is an error. Against the old
    dump-and-replace-per-domain order this test fails: the headers archive had already
    been replaced (its predecessor deleted) and the row advanced, leaving an archive set
    that describes no point in time.
    """
    from shared import backup as backup_module
    from runsheets.models import BackupInternal

    make_sheet()
    client = client_for(super_user)

    # A first, successful internal backup establishes the baseline the injection must not disturb.
    assert call(client, "GET", PATHS["internal"].format(word="runsheets")).status_code == 200
    baseline = BackupInternal.objects.get(pk=1)
    headers_name = baseline.headers.name
    headers_content = baseline.headers.read()
    last_update = baseline.last_update

    original_write = backup_module.write_payload

    def failing_write(path, data):
        if "int_bu_groups" in path:  # the second domain
            raise OSError("injected: second-domain archive write failed")
        return original_write(path, data)

    monkeypatch.setattr(backup_module, "write_payload", failing_write)

    response = call(client, "GET", PATHS["internal"].format(word="runsheets"))
    assert response.status_code == 500, response.content[:200]  # (c) an error, not a success

    row = BackupInternal.objects.get(pk=1)
    assert row.headers.name == headers_name  # (a) first domain's archive unchanged
    assert row.headers.read() == headers_content
    assert row.last_update == last_update  # (b) last_update unchanged


# ---------------------------------------------------------------------------------
# §3.3 - the status endpoint, and the job slot
# ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_the_status_endpoint_keeps_its_shape_and_can_report_the_job_state(media_root, super_user, settings):
    """A bare timestamp pair stays the default; the real state machine is opt-in, because
    adding a response field is a wire change the frontend has to be ready for (§3.3).
    """
    client = client_for(super_user)
    path = PATHS["status"].format(word="profiles")

    body = json.loads(call(client, "GET", path).content)
    assert body == {"internal": {"last_update": ""}, "external": {"last_update": ""}}

    assert call(client, "GET", PATHS["internal"].format(word="profiles")).status_code == 200
    assert call(client, "GET", PATHS["external"].format(word="profiles")).status_code == 200
    body = json.loads(call(client, "GET", path).content)
    assert set(body) == {"internal", "external"}
    assert set(body["internal"]) == set(body["external"]) == {"last_update"}
    assert body["internal"]["last_update"], "the timestamp is what the frontend reads"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d", body["external"]["last_update"])

    settings.BACKUP_STATUS_INCLUDES_STATE = True
    body = json.loads(call(client, "GET", path).content)
    assert set(body) == {"internal", "external", "state"}
    assert body["state"] == "idle"


@pytest.mark.django_db
def test_the_job_slot_keys_are_stable_and_per_app():
    """§3.3: one slot per app, and the key cannot depend on the process.

    `hash()` is salted per process, so three uwsgi workers plus the restore child would
    each have guarded a different lock; a blake2b digest does not.
    """
    from shared import backup as backup_module

    keys = {scope: backup_module._job_lock_key(scope) for scope in ("profiles", "resources", "runsheets")}
    assert len(set(keys.values())) == 3, keys
    assert keys["profiles"] == backup_module._job_lock_key("profiles")
    assert all(0 <= key < 2**63 for key in keys.values())


@pytest.mark.django_db
def test_the_job_slot_is_visible_from_another_database_session():
    """The refusal has to work across uwsgi workers, not just inside one request: a
    second session (a different connection, as Django gives every thread its own) sees
    the slot held, and it is gone again when the holder exits.
    """
    from concurrent.futures import ThreadPoolExecutor

    from django.db import connections

    from shared import backup as backup_module

    def other_session():
        try:
            return backup_module.job_is_running("profiles")
        finally:
            connections["default"].close()

    assert backup_module.job_is_running("profiles") is False
    with backup_module.advisory_job_slot("profiles"):
        assert backup_module.job_is_running("profiles") is True, "same session, stacked lock"
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(other_session).result() is True
    assert backup_module.job_is_running("profiles") is False


@pytest.mark.django_db
def test_the_restore_route_starts_one_worker_per_accepted_call(media_root, super_user, monkeypatch):
    """`PUT restore-*-backup` keeps its fire-and-forget answer (§6.5), so the worker is
    stubbed here: what is under test is the guard, the input check and the frozen body,
    not a child process restoring the scratch database behind pytest's back.
    """
    from shared import backup as backup_module

    started = []
    monkeypatch.setattr(backup_module.BackupRestoreProcess, "start", lambda self: started.append(self.internal))
    client = client_for(super_user)
    path = PATHS["restore"].format(word="profiles")

    response = call(client, "PUT", path, True)
    assert response.status_code == 200, response.content[:200]
    assert started == [True], started

    # The body IS the `internal` boolean; anything else is the frozen input error.
    # Sent explicitly as JSON here: `call()` only JSON-encodes dict/list/bool bodies,
    # and a `text/plain` body is refused by content negotiation (415) before the view's
    # own check could answer.
    response = client.put(API + path, data=b'"internal"', content_type="application/json")
    assert response.status_code == 500, response.content[:200]
    assert detail_of(response) == "Backup type input error!"
    assert started == [True], "an accepted call only: no second worker was started"


@pytest.mark.django_db
def test_a_second_restore_is_refused_while_the_job_slot_is_held(media_root, super_user, monkeypatch):
    """§3.3: two restores at once used to be catastrophic - the temp files of §3.2 were
    shared, so they interleaved. Now the second caller is refused with the message the
    view already had, and no worker is started.
    """
    from shared import backup as backup_module

    started = []
    monkeypatch.setattr(backup_module.BackupRestoreProcess, "start", lambda self: started.append(self.internal))
    client = client_for(super_user)
    path = PATHS["restore"].format(word="profiles")

    with backup_module.advisory_job_slot("profiles"):
        response = call(client, "PUT", path, True)
        assert response.status_code == 500, response.content[:200]
        assert detail_of(response) == "Work on backup restore is already ongoing!"

    assert started == [], started
    assert backup_module.job_is_running("profiles") is False


@pytest.mark.django_db
def test_a_database_failure_is_not_answered_as_an_authentication_failure(media_root, monkeypatch):
    """§3.5, the contract decision: a lost connection is not "log out and in again".

    A credential-shaped failure still answers 401 with the frozen body (the 24-route
    test pins that); what changed is that `DatabaseError` / `InterfaceError` propagate
    instead of being swallowed by the same `except` clause.
    """
    from django.db.utils import InterfaceError

    from shared import backup as backup_module

    def connection_lost(request):
        raise InterfaceError("connection lost")

    monkeypatch.setattr(backup_module, "check_authentication", connection_lost)
    response = call(anonymous_client(), "GET", PATHS["status"].format(word="profiles"))

    assert response.status_code == 500, response.content[:200]
    body = response.content.decode()
    assert "Please log out and in again" not in body
    assert "authentication" not in body.lower(), body[:200]


@pytest.mark.django_db
def test_the_event_log_routes_read_and_clear_this_app_s_rows(media_root, super_user):
    """The last two of the eight: a GET that reads rows and a GET that deletes them.

    Both verbs stay as they were (§6.5 records that `clear-…` deletes on a GET); what
    changed is that they can no longer answer with the authentication body when the
    database itself is the thing that failed.
    """
    from shared.models import BackupEventLog
    from shared.services import PROFILES_BACKUP

    PROFILES_BACKUP.log_event("Backup restore of one table finished")
    client = client_for(super_user)

    body = json.loads(call(client, "GET", PATHS["log"].format(word="profiles")).content)
    assert [row["message"] for row in body] == ["Backup restore of one table finished"]
    assert set(body[0]) == {"id", "last_event", "message"}, body

    assert call(client, "GET", PATHS["clear"].format(word="profiles")).status_code == 200
    assert BackupEventLog.objects.count() == 0
    assert json.loads(call(client, "GET", PATHS["log"].format(word="profiles")).content) == []


@pytest.mark.django_db
def test_a_restore_that_fails_after_the_first_table_rolls_it_all_back(media_root, super_user, monkeypatch):
    """§3.4: a restore is all-or-nothing per app.

    The injection writes the users table and then fails, so both the `pre_delete` step
    (`Message.objects.all().delete()`, the step that used to run outside any transaction)
    and the prune of rows the archive does not carry have to be undone.
    """
    from shared import backup as backup_module
    from shared.models import BackupEventLog, Message, User
    from shared.services import PROFILES_BACKUP

    client = client_for(super_user)
    assert call(client, "GET", PATHS["internal"].format(word="profiles")).status_code == 200

    Message.objects.create(from_user="boss", to_user_id=super_user, message="keep me")
    User.objects.create(
        name="stra",
        email="stray@example.com",
        username="stray@example.com",
        password="unused",
        is_superuser=False,
        is_staff=False,
        is_active=True,
    )

    original = backup_module.BackupService._restore_domain

    def explodes(self, domain, payload):
        original(self, domain, payload)  # the table really was rewritten...
        raise RuntimeError("injected failure after the first table")

    monkeypatch.setattr(backup_module.BackupService, "_restore_domain", explodes)

    with pytest.raises(RuntimeError):
        PROFILES_BACKUP.perform_restore(internal=True)

    assert Message.objects.filter(message="keep me").exists(), "§3.4: the delete rolled back"
    assert User.objects.filter(email="stray@example.com").exists(), "§3.4: the prune rolled back"
    assert User.objects.filter(email="boss@example.com").exists()

    messages = [event.message for event in BackupEventLog.objects.order_by("id")]
    assert "Backup restore from internal backup file started" in messages, "the audit trail stays"
    assert "Backup restore from internal backup file finished" not in messages


def test_the_destructive_step_inventory_is_the_order_a_restore_performs():
    """§3.4 asked for every destructive step, in order; `docs/backup-subsystem.md` prints
    these three lists so an operator can see what a restore costs before running one.

    Pinned literally: if a descriptor gains a domain, or a step moves before another,
    the list changes and the document has to be re-generated with it.
    """
    from resources.services import RESOURCES_BACKUP
    from runsheets.services import RUNSHEETS_BACKUP
    from shared.services import PROFILES_BACKUP

    assert PROFILES_BACKUP.destructive_steps() == [
        "delete every row of shared.Message",
        "overwrite rows of shared.User the archive carries",
        "delete rows of shared.User the archive does not carry",
    ]

    assert RESOURCES_BACKUP.destructive_steps() == [
        "delete every row of scheduling.ToolItem",
        "delete every row of scheduling.WaitItem",
        "overwrite rows of resources.SampleType the archive carries",
        "delete rows of resources.SampleType the archive does not carry",
        "overwrite rows of resources.ProcessCategory the archive carries",
        "delete rows of resources.ProcessCategory the archive does not carry",
        "overwrite rows of resources.ProcessRecipe the archive carries",
        "delete rows of resources.ProcessRecipe the archive does not carry",
        "reset the id sequence of resources.ProcessRecipe",
        "overwrite rows of resources.Tool the archive carries",
        "delete rows of resources.Tool the archive does not carry",
        "overwrite rows of resources.ToolQualification the archive carries",
        "delete rows of resources.ToolQualification the archive does not carry",
        "reset the id sequence of resources.ToolQualification",
    ]

    assert RUNSHEETS_BACKUP.destructive_steps() == [
        "delete every row of scheduling.SchedulingPriorityItem",
        "delete every row of scheduling.ToolItem",
        "delete every row of scheduling.WaitItem",
        "overwrite rows of runsheets.Header the archive carries",
        "delete rows of runsheets.Header the archive does not carry",
        "overwrite rows of runsheets.Group the archive carries",
        "delete rows of runsheets.Group the archive does not carry",
        "reset the id sequence of runsheets.Group",
        "overwrite rows of runsheets.Step the archive carries",
        "delete rows of runsheets.Step the archive does not carry",
        "reset the id sequence of runsheets.Step",
    ]
