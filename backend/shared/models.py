from django.db import models
from django.db.models import UniqueConstraint
from django.db.models.functions import Lower

# extend user of django
from django.contrib.auth.models import AbstractUser

# use unique identifiers for user id
import uuid


# Create your models here.
class User(AbstractUser):  # new
    name = models.CharField(max_length=4, unique=True)
    email = models.EmailField(unique=True)  # will check email format validity
    email_verified = models.BooleanField(default=False)  # verification that user email is correct
    password = models.CharField(max_length=255)
    username = models.CharField(max_length=255, unique=True)
    profile_picture = models.ImageField(blank=True, null=True, upload_to="profile_pictures")
    restrict_access = models.BooleanField(default=False)  # restrict user access for selected runsheet prefixes
    runsheet_access = models.PositiveIntegerField(default=0)  # prefix ids to allow access to
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    otp_base32 = models.CharField(max_length=200, null=True)
    # H2 (prompts/23 §3): `unique=True` both constrains and indexes the column, so every
    # auto-login lookup (`shared/views.py`, `User.objects.filter(openid=...)`) is
    # index-backed instead of a sequential scan, and two users can no longer hold the
    # same value. `db_index=True` is deliberately NOT added on top: it is redundant
    # (the unique constraint is enforced by a unique index) and Django's own docs call
    # the combination pointless. Migration `0003_user_openid_unique` repairs existing
    # duplicates before the constraint lands.
    openid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)  # unique user ID for automatic login
    openid_2fa = models.BooleanField(default=False)  # allow automatic login if 2FA is enabled

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name", "username"]  # username needed here to enable createsuperuser
    # do not forget to add to serializer if you add something here

    # uniqueness constraint on name and email individually and combined
    # do not forget to run makemigrations after making changes
    class Meta:
        constraints = [
            UniqueConstraint(
                Lower("name"),
                Lower("email"),
                name="unique_lower_name_email",
            ),
        ]


class Globals(models.Model):
    """One row, `pk=1`, read by `shared.utils.get_globals()` / `ensure_globals_row()`.

    `fileserver_path` is **write-only in the sense that nothing reads it**: a repo-wide
    grep finds exactly three places the name appears — this field, its
    `0001_initial` line, and the docs row for `get-globals` — i.e. no `os.path.join`,
    no `open()`, no SMB client consumes it, so the traversal and UNC credential-throwing
    risk prompts/07 §4 describes is *latent, not live*. What is live is that a superuser
    may store any string there (`PUT edit-globals {"fileserver_path": "../../etc"}` →
    200, measured) and **every authenticated user then reads that string back** from
    `get-globals`. If a future feature wires the value into a path, it must go through
    a containment check like `shared.utils.resolve_profile_picture_path`; the guard test
    in `tests/test_shared_files.py` fails if that changes without a decision written down.
    """

    locale = models.PositiveSmallIntegerField(default=0)
    globe_area = models.PositiveSmallIntegerField(default=6)
    timezone = models.PositiveSmallIntegerField(default=0)
    fileserver_path = models.CharField(blank=True, max_length=255, default="")
    enforce_2fa = models.BooleanField(default=True)
    ical_password = models.CharField(blank=True, max_length=255, default="")


class Message(models.Model):
    """One in-app message to one user; `MessageView` in `shared/tools.py` is its only writer.

    `to_user_id` is a real `ForeignKey`, and *that* is what makes the recipient
    authoritative: `send-message` resolves it from `User.objects.get(name=…)`, never from
    the request body, and `get-messages`/`delete-message` scope on it (measured 2026-12-10:
    deleting another user's message answers 500 `Not recipient of message to be deleted!`
    and the row survives).

    `from_user` is a 4-character copy of the sender's `User.name` rather than a second
    FK, so the sender is only as trustworthy as the session that produced it — the view
    overwrites any client-supplied `from_user` with `payload['tag']` from the signed
    cookie (measured: a body carrying `"from_user": "<other user>"` stores the *sender's*
    own name), which means it is not spoofable over the API but is not *bound* to a row
    either: delete a user and their name can be reused by a later account, and the
    historical message then points at the wrong human. Making it an FK is a model change
    (a second FK to `User` needs `related_name`, existing rows need a lookup by name that
    may no longer resolve, and `on_delete` would start deleting messages that today
    survive) → proposed, not done — see `docs/api/shared.md` §11.
    """

    date = models.DateTimeField(auto_now_add=True)
    from_user = models.CharField(max_length=4)
    to_user_id = models.ForeignKey(User, on_delete=models.CASCADE)
    message = models.CharField(max_length=255)
    new_message = models.BooleanField(default=False)


class BackupInternal(models.Model):  # always stays on server
    users = models.FileField(blank=True, null=True, upload_to="backups")
    last_update = models.DateTimeField(auto_now=True)


class BackupExternal(models.Model):  # can be imported/exported; file protected by encryption
    backup = models.FileField(blank=True, null=True, upload_to="backups")
    last_update = models.DateTimeField(auto_now=True)


class BackupEventLog(models.Model):
    last_event = models.DateTimeField(auto_now=True)
    message = models.TextField(blank=True, max_length=1024)
