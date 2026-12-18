from django.utils.http import urlsafe_base64_encode
from rest_framework import serializers
from rest_framework.exceptions import APIException
from .models import User, Globals, Message, BackupInternal, BackupExternal, BackupEventLog

from django.core.files.uploadedfile import InMemoryUploadedFile
from io import BytesIO

from django.core.mail import EmailMessage
from django.db import transaction
from django.urls import reverse
from django.utils.encoding import force_bytes
from .utils import email_token_generator, logger, token_generator
from .utils import profile_picture_upload_name, reencode_profile_picture

from django.conf import settings


class UserSerializer(serializers.ModelSerializer[User]):
    # Do not add these; prevents registration
    date_joined = serializers.DateTimeField(required=False, format="%Y-%m-%dT%H:%M")
    last_login = serializers.DateTimeField(required=False, format="%Y-%m-%dT%H:%M")

    class Meta:
        model = User
        fields = [
            "id",
            "name",
            "email",
            "password",
            "last_login",
            "is_superuser",
            "is_staff",
            "is_active",
            "date_joined",
            "first_name",
            "last_name",
            "username",
            "email_verified",
            "restrict_access",
            "runsheet_access",
            "otp_base32",
        ]
        extra_kwargs = {
            "password": {"write_only": True},  # password will not be returned
            "last_login": {"required": False, "allow_null": True},  # optional fields
            "is_superuser": {"required": False, "allow_null": True},
            "is_staff": {"required": False, "allow_null": True},
            "is_active": {"required": False, "allow_null": True},
            "email_verified": {"required": False, "allow_null": True},
            "date_joined": {"required": False, "allow_null": True},
            "first_name": {"required": False, "allow_null": True},
            "last_name": {"required": False, "allow_null": True},
            "username": {"required": False, "allow_null": True},
            "restrict_access": {"required": False, "allow_null": True},
            "runsheet_access": {"required": False, "allow_null": True},
            "otp_base32": {"write_only": True},  # one time password will not be returned
        }

    def validate_email(self, value):

        query = User.objects.filter(email__iexact=value).first()

        if query is not None and not str(query.id) == self.initial_data["id"]:  # str() conversion due to UUID format
            raise serializers.ValidationError("Email field must be unique in a case-insensitive way")

        return value

    def validate_name(self, value):
        query = User.objects.filter(name__iexact=value).first()

        if query is not None and not str(query.id) == self.initial_data["id"]:  # str() conversion due to UUID format
            raise serializers.ValidationError("Name field must be unique in a case-insensitive way")

        return value

    # hash passwords when creating users
    # also send activation email
    def create(self, validated_data):

        # test sending email first
        with open("shared/html/activation.html", encoding="utf-8") as file:
            email_body = file.read()
        email_subject = "Activate account"

        email = EmailMessage(
            email_subject,
            email_body,
            "nobody@azura-eln.com",
            ["nobody@azura-eln.com"],
        )

        email.content_subtype = "html"

        try:
            email.send()
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise APIException("Email dispatch failed!") from None

        # test sending email first
        with open("shared/html/verification.html", encoding="utf-8") as file:
            email_body = file.read()
        email_subject = "Registration and email address verification"

        email = EmailMessage(
            email_subject,
            email_body,
            "nobody@azura-eln.com",
            ["nobody@azura-eln.com"],
        )

        email.content_subtype = "html"

        try:
            email.send()
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise APIException("Email dispatch failed!") from None

        password = validated_data.pop("password", None)
        instance = self.Meta.model(**validated_data)
        if password is not None:
            # The third `set_password` site in the app (the other two are
            # `PasswordResetView`, `shared/views.py`). prompts/23 §2.3 asks for
            # rotation at every reachable one — but this site needs none: the row
            # is brand new, its `openid` is the fresh `uuid.uuid4` default, and no
            # cookie can carry a value the row has never held. There is no
            # outstanding auto-login credential to revoke.
            instance.set_password(password)

        instance.is_active = False
        instance.save()

        uidb64 = urlsafe_base64_encode(force_bytes(instance.pk))

        domain = settings.DOMAIN
        link = reverse("activate", kwargs={"uidb64": uidb64, "token": token_generator.make_token(instance)})
        activate_url = "https://" + domain + link

        email_link = reverse("verify", kwargs={"uidb64": uidb64, "token": email_token_generator.make_token(instance)})
        verify_url = "https://" + domain + email_link

        email_subject = "Activate account"

        with open("shared/html/activation.html", encoding="utf-8") as file:
            email_body = file.read()
        email_body = email_body.replace("$HOME", settings.HOME)
        email_body = email_body.replace("$NAME", instance.name)
        email_body = email_body.replace("$EMAIL", instance.email)
        email_body = email_body.replace("$URL", activate_url)

        superusers_emails = list(User.objects.filter(is_superuser=True).values_list("email", flat=True))

        email = EmailMessage(
            email_subject,
            email_body,
            settings.DEFAULT_FROM_EMAIL,
            superusers_emails,  # [settings.ADMIN_EMAIL],
        )

        email.content_subtype = "html"

        def dispatch_activation_link(email=email):
            """§3.6: deferred to commit time, so a rolled-back registration cannot notify
            the superusers of an account that does not exist. The synchronous "test send"
            above still answers `Email dispatch failed!!!` for a mail backend that is broken
            outright, which is what keeps this flow's frozen 500 shape intact."""
            try:
                email.send()
            except Exception as error:
                logger.error("email event=activation_dispatch_failed detail=%s", type(error).__name__)

        transaction.on_commit(dispatch_activation_link)

        email_subject = "Registration and email address verification"

        with open("shared/html/verification.html", encoding="utf-8") as file:
            email_body = file.read()
        email_body = email_body.replace("$HOME", settings.HOME)
        email_body = email_body.replace("$NAME", instance.name)
        email_body = email_body.replace("$URL", verify_url)

        email = EmailMessage(
            email_subject,
            email_body,
            settings.DEFAULT_FROM_EMAIL,
            [instance.email],
        )
        email.content_subtype = "html"

        def dispatch_verification_email(email=email):
            try:
                email.send()
            except Exception as error:  # still have to hand back the QR code if the email fails
                logger.info("email event=verification_dispatch_failed detail=%s", type(error).__name__)

        transaction.on_commit(dispatch_verification_email)

        return instance


class UserBackupSerializer(serializers.ModelSerializer[User]):
    class Meta:
        model = User
        fields = "__all__"


class ActiveUserSerializer(serializers.ModelSerializer[User]):
    date_joined = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")

    class Meta:
        model = User
        read_only_fields = ["name", "first_name", "last_name", "date_joined", "profile_picture"]
        fields = ["name", "first_name", "last_name", "date_joined", "profile_picture"]


class GlobalsSerializer(serializers.ModelSerializer[Globals]):
    class Meta:
        model = Globals
        fields = "__all__"
        extra_kwargs = {
            "ical_password": {"write_only": True},  # password will not be returned
        }


class MessageSerializer(serializers.ModelSerializer[Message]):
    date = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")

    class Meta:
        model = Message
        read_only_fields = ["date"]
        fields = "__all__"


class SingleUserSerializer(serializers.ModelSerializer[User]):
    last_login = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")

    class Meta:
        model = User
        read_only_fields = [
            "name",
            "last_login",
            "profile_picture",
            "is_staff",
            "is_superuser",
            "restrict_access",
            "runsheet_access",
        ]
        fields = [
            "name",
            "first_name",
            "last_name",
            "last_login",
            "profile_picture",
            "is_staff",
            "is_superuser",
            "restrict_access",
            "runsheet_access",
        ]


class ProfilePictureSerializer(serializers.ModelSerializer[User]):
    class Meta:
        model = User
        fields = ["profile_picture"]

    def validate_profile_picture(self, value):
        """The three things an upload must not be trusted for (prompts/07 §2).

        Measured before this phase (prompts/07 §2.1), the method was the whole
        enforcement: `if value.size > 64 * 1024`, then a name rebuilt from the email
        plus **the client's own extension** (`value.name.rsplit('.', maxsplit=1)[1]`).
        DRF's `ImageField` check - whose extension list is Pillow's *registered format*
        list - was therefore the only thing between a client and `MEDIA_ROOT`, and it
        admits `tif, tiff, ps, eps, avif, blp, cur, dds, fits, ...`. Measured
        2026-12-10: `x.ps`, `x.eps` and `x.tif` uploads were accepted and written; a
        PNG with an appended `<html>` payload was stored verbatim (113 bytes, tail
        intact); a JPEG was stored byte-for-byte (699 bytes) with its EXIF intact
        (tag `0x0131 = 'Azura-ELN camera'`); only SVG, HTML and an extension-less
        upload were refused, and that was DRF, not this code.

        What is enforced now, in this order:

        1. `settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES` (default 64 kb, the value the
           serializer has always used, with the frozen error wording kept, because
           `edit-profile-picture` answers those errors as `500 str(str(serializer.errors))`
           and the frontend parses that string);
        2. `reencode_profile_picture` - Pillow magic-byte sniff, the §1 format allow-list,
           a pixel budget, a full decode and a re-encode with `info` cleared, so the
           bytes that get written cannot be a polyglot, cannot carry EXIF/GPS and
           cannot be a PostScript document;
        3. `profile_picture_upload_name` - the stored name comes from the row plus the
           extension of the *sniffed* format. The client filename never reaches a path,
           and the email is scrubbed on top of it.

        A string body value (`{"profile_picture": "backups/int_bu_users.json"}`) is still
        refused by DRF before this validator runs - measured, and it is the reason no
        upload path can read a file out of storage by name; the only file read in `shared`
        is `FieldFile.open()` on the row's own name.
        """
        if getattr(value, "size", None) is None or not hasattr(value, "read"):
            raise serializers.ValidationError("The submitted data was not a file!")

        if value.size > settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES:
            raise serializers.ValidationError(
                "File size is too large! Max %s kb!" % (settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES // 1024)
            )

        value.seek(0)
        payload = value.read(settings.PROFILE_PICTURE_MAX_UPLOAD_BYTES + 1)
        value.seek(0)

        reencoded = reencode_profile_picture(payload)
        if reencoded is None:
            raise serializers.ValidationError("Only a BMP, GIF, JPEG, PNG or WEBP picture can be uploaded!")

        data, extension, content_type = reencoded
        return InMemoryUploadedFile(
            BytesIO(data), None, profile_picture_upload_name(self.instance, extension), content_type, len(data), None
        )


class BackupInternalSerializer(serializers.ModelSerializer[BackupInternal]):
    last_update = serializers.DateTimeField(format="%Y-%m-%dT%H:%M")

    class Meta:
        model = BackupInternal
        fields = "__all__"

    def validate_users(self, value):

        if value.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("File size is too large! Max 10 Mb!")

        return value


class BackupExternalSerializer(serializers.ModelSerializer[BackupExternal]):
    last_update = serializers.DateTimeField(required=False, format="%Y-%m-%dT%H:%M")

    class Meta:
        model = BackupExternal
        fields = "__all__"

    def validate_backup(self, value):

        if value.size > 50 * 1024 * 1024:
            raise serializers.ValidationError("File size is too large! Max 50 Mb!")

        return value


class BackupEventLogSerializer(serializers.ModelSerializer[BackupEventLog]):
    last_event = serializers.DateTimeField(required=False, format="%Y-%m-%dT%H:%M")

    class Meta:
        model = BackupEventLog
        fields = "__all__"

    def create(self, validated_data):

        # limit number of logged events
        query = BackupEventLog.objects.count()

        if query > 50:
            last_events = BackupEventLog.objects.order_by("-last_event")[:40].values_list("id", flat=True)
            BackupEventLog.objects.exclude(id__in=list(last_events)).delete()

        instance = self.Meta.model(**validated_data)
        instance.save()

        return instance
