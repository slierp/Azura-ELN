from rest_framework.views import APIView
from rest_framework.response import Response
from django.http.response import FileResponse
from django.http import Http404
from rest_framework.exceptions import AuthenticationFailed, APIException, NotFound, ParseError
from django.core.exceptions import SuspiciousFileOperation
from .serializers import (
    UserSerializer,
    SingleUserSerializer,
    GlobalsSerializer,
    MessageSerializer,
    ActiveUserSerializer,
    ProfilePictureSerializer,
)
from .models import User, Globals, Message
from django.shortcuts import get_object_or_404
from django.db import transaction
from datetime import datetime, timedelta, UTC
from .views import check_authentication, authentication_failed, check_authentication_superuser
from .utils import get_globals, isvalidEmail, send_html_email
from .utils import (
    logger,
    request_ip,
    resolve_profile_picture_path,
    profile_picture_content_type,
    inline_content_disposition,
)
from .utils import finalize_profile_picture_write

from django.conf import settings
import re

CLEANHTML = re.compile("<.*?>")

from rest_framework import status
import contextlib


class ProfileView(APIView):
    def get(self, request):
        try:
            payload = check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        user = User.objects.filter(id=payload["id"]).first()
        serializer = SingleUserSerializer(user)

        return Response(serializer.data, status=status.HTTP_200_OK)

    def put(self, request):
        try:
            payload = check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        # only allow setting first_name and last_name
        form = {}

        with contextlib.suppress(BaseException):
            form.update({"first_name": request.data["first_name"]})

        with contextlib.suppress(BaseException):
            form.update({"last_name": request.data["last_name"]})

        user = get_object_or_404(User, id=payload["id"])  # get user based on id in token
        serializer = SingleUserSerializer(user, data=form, partial=True)  # update field

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        return Response(status=status.HTTP_200_OK)


class GetProfilesView(APIView):
    def get(self, request):
        try:
            payload = check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        check_authentication_superuser(payload)

        users = User.objects.order_by("name")
        user_serializer = UserSerializer(users, many=True)

        return Response(user_serializer.data, status=status.HTTP_200_OK)


class GetActiveProfilesView(APIView):
    def get(self, request):
        try:
            check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        users = User.objects.filter(is_active=True).order_by("name")
        serializer = ActiveUserSerializer(users, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)


class EditProfileView(APIView):
    def put(self, request):
        try:
            payload = check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        check_authentication_superuser(payload)

        if "id" not in request.data:
            raise APIException("No user id provided!")

        try:
            user_instance = User.objects.get(pk=request.data["id"])
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise NotFound("User not found!") from None

        form = {}  # only allow listed keys to be overwritten
        keys = [
            "id",
            "name",
            "email",
            "is_active",
            "is_staff",
            "is_superuser",
            "email_verified",
            "restrict_access",
            "runsheet_access",
        ]

        for key in keys:
            if key in request.data:
                form[key] = request.data[key]

        # preserve at least one superuser
        if user_instance.is_superuser and not form["is_superuser"]:
            count = User.objects.filter(is_superuser=True).count()

            if count < 2:
                raise ParseError("Action not allowed. One superuser needs to remain!")

        if "email" in request.data:  # username always equal to email
            form["username"] = request.data["email"]

        serializer = UserSerializer(user_instance, data=form, partial=True)

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        response = Response()
        response.status_code = 500
        response.data = {"detail": [str(serializer.errors)]}

        return response


class DeleteProfileView(APIView):
    def put(self, request):

        try:
            payload = check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        check_authentication_superuser(payload)

        superuser_id = payload["id"]
        user_id = request.data["id"]

        if superuser_id == user_id:
            raise AuthenticationFailed("Not allowed to delete your own superuser account!")

        user_instance = get_object_or_404(User, id=user_id)

        user_instance.delete()

        return Response(status=status.HTTP_200_OK)


class GetGlobalsView(APIView):
    """`get-globals` — the read of the singleton row, prompts/07 §4.

    The response is `GlobalsSerializer.data` plus a server-side `time`; `ical_password`
    is `write_only` on that serializer, so **no `get-globals` response can carry it**
    (verified at the serializer that this route actually uses, not at the class that
    merely looks right: the measured key set is
    `{id, locale, globe_area, timezone, fileserver_path, enforce_2fa, time}`).

    The missing-row branch stays a missing-row branch: `get_globals()` raises and the
    handler answers **200 with an empty body** — now measured, previously only read off
    the source (`docs/api/shared.md` §3 row 109 and §6 flagged it as the one cell the
    frontend has to tolerate). `shared/migrations/0002_globals_singleton.py` is the fix
    for the row being absent on a fresh install; replacing this read with
    `ensure_globals_row()` would answer a different body than the frozen contract records.
    """

    def get(self, request):

        try:
            check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        try:
            instance = get_globals()
            serializer = GlobalsSerializer(instance)

            # also send timestamp from django, so frontend does not have to use browser time
            response = Response(serializer.data, status=status.HTTP_200_OK)
            response.data["time"] = datetime.now(UTC)
            return response
        except Globals.DoesNotExist:  # was a bare `except:` - only the query above can fail
            return Response(status=status.HTTP_200_OK)


class EditGlobalsView(APIView):
    """`edit-globals` — superuser-guarded (prompts/07 §4.4: confirmed, both the
    `spr` claim and a fresh database read: `{"enforce_2fa": …}` and
    `{"ical_password": …}` from a non-superuser answer **403
    `Current account is not superuser!`** and change nothing).

    Two asymmetries worth recording, both measured 2026-12-10:

    * **write-only means response-side only.** `PUT {"ical_password": "written"}` as a
      superuser answers 200 and *is stored* — that is how the feed credential is set at
      all — but it can never be read back through this API. A superuser who forgets it
      can only reset it, and the value still travels to the scheduling feed as a query
      parameter (prompts/07 §4.2, prompt 18's contract to change).
    * **an unknown key is accepted.** `PUT {"zzz": 1}` → 200 and nothing changes
      (`partial=True`), so a typo in an operator script is silent. Refusing unknown
      keys would add a status this route has never answered → proposed, not done.

    `fileserver_path` is accepted verbatim (`"../../etc"` → 200, stored) because nothing
    in this repository reads it — see the `Globals` model docstring and the guard test;
    a validator would turn a 200 into a 500, which is a contract change.
    """

    def put(self, request):

        try:
            payload = check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        check_authentication_superuser(payload)

        with contextlib.suppress(Globals.DoesNotExist):  # only one Globals object so get first one
            instance = get_globals()

        if "instance" in locals():  # edit if globals already exists
            serializer = GlobalsSerializer(instance, data=request.data, partial=True)
            if serializer.is_valid():
                serializer.save()
            else:
                raise APIException(str(serializer.errors))
        else:  # create if globals does not already exist
            serializer = GlobalsSerializer(data=request.data, partial=True)
            if serializer.is_valid():
                serializer.save()
            else:
                raise APIException(str(serializer.errors))

        return Response(status=status.HTTP_200_OK)


class TestEmailView(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        check_authentication_superuser(payload)

        try:
            email = request.data["email"]
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return ParseError("Required fields not present!")

        if not isvalidEmail(email):
            raise APIException("Not a valid email address!")

        send_html_email(
            "shared/html/message.html",
            "Message from " + settings.HOME,
            {"$HOME": settings.HOME, "$MESSAGE": "This is just an e-mail test message."},
            [email],
        )

        response = Response()
        response.data = {"message": "success"}
        return response


class MessageView(APIView):
    """One class mounted on three paths (`shared/urls.py:28-30`): `send-message`,
    `get-messages`, `delete-message`. The verb decides the job, not the path —
    `POST delete-message` sends a message and `GET send-message` lists them (all nine
    cells are live; prompts/07 §5.1 asks for exactly this table, and `docs/api/shared.md`
    §4 holds it). Only `DELETE`/`PATCH` answer 405.

    Ownership (prompts/07 §5.2) — measured 2026-12-10, this is where the scoping sits:

    * **read**: `get` filters `to_user_id__exact=payload['id']`, so user A never sees
      user B's rows, and the read-marking (`new_message=False`) is that same queryset,
      never the whole table;
    * **delete**: `put` looks the row up by the bare id in the body and *then* compares
      `message.to_user_id` with the session, so the recipient check is present and
      cannot be bypassed by guessing another user's message id — measured: 500
      `Not recipient of message to be deleted!` and the row survives. It is a check
      after the fetch rather than a filter, which is why the answer is a 500 rather
      than a 404; folding it into the lookup would be a contract change (docs §3 row
      114 records the 500), so it is proposed, not done.
    * **sender**: `from_user` is `CharField(max_length=4)`, not a FK (prompts/07 §5.3).
      It is not client-writable: the view overwrites it with `payload['tag']`, and
      `to_user_id` is resolved by `User.objects.get(name=…)` from `to_user`, never from
      the body — measured, both. The real weakness of the column is that nothing binds
      it to a row: a deleted user's 4-character name can be reused by a later account.
      Making it a second FK is a model change (existing rows would need a name lookup
      that may no longer resolve, and `on_delete=CASCADE` would start deleting messages
      that today survive) → proposed in docs §11, not done.

    `message` is `CharField(max_length=255)` and the cap does fire — measured 500 with
    `Ensure this field has no more than 255 characters.` inside this route's
    `str(serializer.errors)` envelope. Order matters: HTML tags are stripped *before*
    validation, so a 280-character message that is under the limit once its tags are
    removed is accepted, and one that is over it is refused (both measured).

    The list is unbounded (prompts/07 §5.5): the response is a bare JSON array plus the
    `new_message` cookie, so pagination would change the envelope shape → proposed,
    not done.
    """

    def post(self, request):  # send message(s)

        try:
            payload = check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        form = {}

        try:
            form["to_user"] = request.data["to_user"]
            form["message"] = request.data["message"]
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise APIException("Invalid input!") from None

        if not form["message"]:
            raise APIException("Message is empty!")

        form["message"] = re.sub(CLEANHTML, "", form["message"])  # remove HTML tags
        form["from_user"] = payload["tag"]

        if form["to_user"] and len(form["to_user"]):
            try:  # check that user is still superuser in database
                to_user = User.objects.get(name=form["to_user"])
            except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
                raise NotFound("User not found!") from None

            form["to_user_id"] = to_user.id
            form["new_message"] = True

            serializer = MessageSerializer(data=form, partial=True)

            if serializer.is_valid():
                serializer.save()
            else:
                raise APIException(str(serializer.errors))
        else:
            check_authentication_superuser(payload)

            users = User.objects.filter(is_active=True)

            form["new_message"] = True

            # §5.4 (prompts/07): one broadcast is one unit of work. The old loop wrote
            # `form_copy = form`, i.e. aliased the same dict for every user, and left
            # whatever rows it had already inserted behind when a later iteration was
            # rejected (measured: a rejected row mid-broadcast answers 500 and the
            # earlier recipients keep their copy of a message they were never told about
            # - a partial write of the same class prompts/06 §3.1 fixed for backups).
            # `dict(form)` stops the aliasing, `transaction.atomic()` stops the partial
            # write; the response of both paths is unchanged (200, or the same 500).
            with transaction.atomic():
                for user in users:
                    form_copy = dict(form)
                    form_copy["to_user_id"] = user.id

                    serializer = MessageSerializer(data=form_copy, partial=True)

                    if serializer.is_valid():
                        serializer.save()
                    else:
                        raise APIException(str(serializer.errors))

        return Response(status=status.HTTP_200_OK)

    def get(self, request):  # get messages

        try:
            payload = check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        messages = Message.objects.filter(to_user_id__exact=payload["id"]).order_by("-date").all()

        new_message = "false"
        for message in messages:
            if message.new_message:
                new_message = "true"
                messages.update(new_message=False)
                break

        serializer = MessageSerializer(messages, many=True)

        response = Response()

        # set new_message cookie to false
        expiration = datetime.now(UTC) + timedelta(hours=8)
        response.set_cookie(
            key="new_message", value=new_message, httponly=False, samesite="strict", secure=True, expires=expiration
        )

        response.data = serializer.data
        response.status = status.HTTP_200_OK

        return response

    def put(self, request):  # delete message

        try:
            payload = check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        try:
            message_id = request.data
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise APIException("Invalid input!") from None

        message = get_object_or_404(Message, id=message_id)

        if not str(message.to_user_id.id) == payload["id"]:
            raise APIException("Not recipient of message to be deleted!")

        message.delete()

        return Response(status=status.HTTP_200_OK)


class TimeView(APIView):
    def get(self, request):
        # no user authentication required
        response = Response()
        response.data = {}
        response.data["time"] = datetime.now(UTC)
        response.status = status.HTTP_200_OK
        return response


class EditProfilePictureView(APIView):
    def put(self, request):

        try:
            payload = check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        user = get_object_or_404(User, id=payload["id"])

        serializer = ProfilePictureSerializer(user, data=request.data)

        if not serializer.is_valid():
            raise APIException(str(str(serializer.errors)))

        # §2.5 (prompts/07): the replacement is written first and the file it
        # replaces retires only afterwards. Measured before, this block read
        # `user.profile_picture.delete()` *before* `serializer.save()`, so a write
        # that failed for any reason (disk full, quota, storage error) left the user
        # with no picture and an empty column - the delete-before-save class prompts/06
        # §3.1 fixed for backups. The storage failure itself also escaped DRF's
        # dispatch (measured: `Internal Server Error` in the log, HTML body), so it
        # is now answered with this route's own error envelope and the real reason
        # goes to the `azura` logger only.
        previous_name = user.profile_picture.name
        try:
            serializer.save()
        except (OSError, SuspiciousFileOperation, ValueError) as exc:
            logger.warning("profile-picture write failed: %s", type(exc).__name__)
            # `from None` is deliberate, not cosmetic: it satisfies ruff's B904 without
            # chaining the storage exception into a traceback that a DEBUG deployment could
            # put in the body. The real reason is already in the `azura` log, and the test
            # asserts neither the message nor a traceback reaches the client.
            raise APIException("The picture could not be saved!") from None

        # Then, and only then, the file the new one replaced is retired; the helper
        # keeps the stored name deterministic (`os.replace` into it) so the URL the
        # frontend already holds does not move on every upload.
        finalize_profile_picture_write(user, previous_name)

        return Response(status=status.HTTP_200_OK)


class DeleteProfilePictureView(APIView):
    """`DELETE delete-profile-picture` - the only `shared` route served by `delete()`.

    The `user.profile_picture.delete()` below is the whole job: there is no replacement
    waiting to be written, so prompts/07 §2's ordering rule ("the previous file is
    deleted only after the new one saves") does not constrain it. What §2 does add is
    that the file and the column always go together, which Django's `FieldFile.delete()`
    already guarantees, and that no path a client supplied is involved - this route
    takes no body at all.
    """

    def delete(self, request):

        try:
            payload = check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        user = get_object_or_404(User, id=payload["id"])

        user.profile_picture.delete()

        return Response(status=status.HTTP_200_OK)


class GetProfilePictureView(APIView):
    """`files/profile_pictures/<str:path>` — the one file read in `shared`.

    The frozen contract is untouched: same path, same verb, the same 401 body when the
    session cookie is missing or bad, and the route is still mounted (replacing it with
    static `MEDIA_URL` serving or a signed URL is prompts/07 §1.5, and that is a
    contract change, so it is proposed rather than done).

    What changed is everything after the guard (prompts/07 §1.2-§1.4, S15):
    the supplied name is contained inside `MEDIA_ROOT/profile_pictures` on
    `realpath` terms, the content type comes from the bytes rather than the
    extension, the response carries a sanitised inline disposition, `nosniff`, a
    `Cache-Control` and a byte cap, and every refusal is the same HTTP 404 so the
    route cannot report what exists outside its own directory. Previously `..`,
    `.`, `%2e%2e`, a NUL byte or any other unresolvable name reached
    `open()` and answered **500 HTML**, and a symlink placed inside the base
    served the internal user backup in full (measured).
    """

    def get(self, request, path):

        try:
            check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        target = resolve_profile_picture_path(path)
        if target is None:
            # Never log the supplied value: it is the attack surface under test.
            logger.info("files event=profile_picture_refused reason=path ip=%s", request_ip(request))
            raise Http404 from None

        content_type = profile_picture_content_type(target)
        if content_type is None:
            logger.info("files event=profile_picture_refused reason=content_type ip=%s", request_ip(request))
            raise Http404 from None

        try:
            # The handle must stay OPEN past this block: FileResponse owns it and streams
            # it to uwsgi's filewrapper. Wrapping in `with` would close the file before a
            # single byte is sent, so SIM115 is refused here (prompts/07 §1).
            handle = open(target, "rb")  # noqa: SIM115
        except OSError:  # the row can be replaced between the check and the open
            logger.info("files event=profile_picture_refused reason=open_failed ip=%s", request_ip(request))
            raise Http404 from None

        # in production, fileresponse should transfer to uwsgi filewrapper, which is more efficient than django
        # even more efficient would be apache, but that is currently not as secure as through django
        response = FileResponse(handle, content_type=content_type)
        response["Content-Disposition"] = inline_content_disposition(target)
        response["Cache-Control"] = f"private, max-age={settings.PROFILE_PICTURE_CACHE_MAX_AGE}"
        response["X-Content-Type-Options"] = "nosniff"
        return response
