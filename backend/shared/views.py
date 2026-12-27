from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.exceptions import AuthenticationFailed, APIException, NotFound
from .serializers import UserSerializer
from .models import User, Globals, Message
import jwt
from django.contrib.auth.models import update_last_login
from django.contrib.auth.password_validation import validate_password

from django.shortcuts import redirect
from django.http import HttpResponse
from django.utils.encoding import force_str, force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from .utils import (
    get_globals,
    globals_enforce_2fa,
    isvalidEmail,
    send_html_email,
    logger,
    issue_handoff,
    read_handoff,
    consume_handoff,
    count_auth_attempt,
    note_login_failure,
    request_ip,
    token_is_spent,
    token_generator,
    email_token_generator,
    password_token_generator,
)
from datetime import datetime, timedelta, UTC

# import urllib.request
# `import json` dropped here (lint sweep): this module's one reference to the name `json`
# is line 109, `json = {'otp_auth_url': otp_auth_url}` - a plain local dict that shadows
# any module-level import, so the original import was never actually reading JSON.
# from jose import jwt as jose_jwt # JWT library used by microsoft
import uuid  # H2 (prompts/23 §2): fresh values for `rotate_openid` and the migration it mirrors

# H2 (prompts/23 §2): the base of every database failure Django raises - `InterfaceError`
# and `DatabaseError` both descend from `django.db.Error` - which is what the narrow
# "the database misbehaved" catch around the openid rotation needs: narrower than
# `Exception`, wider than any single subclass.
from django.db import Error as DatabaseError

from django.conf import settings


from rest_framework import status
import pyotp


def check_authentication(request):
    token = request.COOKIES.get(settings.HTTP_ONLY_COOKIE)

    if not token:
        raise

    try:  # §3.7: verify_exp re-enabled; the hand-rolled comparison below is gone
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms="HS256",
            options={"require": ["id", "tag", "exp", "stf", "spr", "res", "acc"]},
        )  # nasty: algorithmS for decode
    except jwt.ExpiredSignatureError:
        logger.info("auth event=session_token_expired")
        raise
    except jwt.InvalidTokenError:
        logger.info("auth event=session_token_rejected detail=undecodable_token")
        raise
    except:
        raise

    return payload


def check_authentication_staff(payload):

    # only allow edit if user is staff
    # check database every time; do not allow wait for jwt to expire

    # try:
    #    staff_instance = User.objects.get(id=payload['id'])
    # except:
    #    raise NotFound('User not found!')

    # if not getattr(staff_instance,'is_staff'):
    #    raise AuthenticationFailed('Current account is not staff!')

    if not payload["stf"]:
        raise AuthenticationFailed("Current account is not controller!")


def check_authentication_superuser(payload):

    # only allow edit if user is superuser
    # check database every time; do not allow wait for jwt to expire

    # try:
    #    superuser_instance = User.objects.get(id=payload['id'])
    # except:
    #    raise NotFound('User not found!')

    # if not getattr(superuser_instance,'is_superuser'):
    #    raise AuthenticationFailed('Current account is not superuser!')

    if not payload["spr"]:
        raise AuthenticationFailed("Current account is not superuser!")


def rotate_openid(user_pk, reason):
    """Revoke every outstanding auto-login credential of one user (H2, prompts/23 §2).

    The auto-login cookie carries `User.openid`, and `AutoLoginView` resolves it
    with `User.objects.filter(openid=...).first()`. Replacing the value therefore
    invalidates every cookie that carries the old one for this user, immediately
    and everywhere - the only revocation mechanism this credential has, because
    the cookie itself is stateless and a copied one survives on the thief's side
    for its full four weeks.

    `openid_2fa` is reset together with it: the flag means "2FA has been passed
    for automatic login" (`shared/models.py:25`) and gates `AutoLoginView`;
    leaving it set would keep a second factor earned by the credential that was
    just destroyed.

    `.update()` rather than read-modify-write, for two reasons: two concurrent
    requests cannot resurrect the old value (nothing reads it back), and the
    field's `editable=False` - which governs forms and serializers, never the
    ORM - is sidestepped entirely.

    Returns True when the row was rotated. A database failure is caught narrowly
    and logged, never raised: callers include `logout`, which must stay incapable
    of answering anything but 200, and a password reset whose revocation step
    fails must not turn a completed password change into a 500.
    """
    try:
        User.objects.filter(pk=user_pk).update(openid=uuid.uuid4(), openid_2fa=False)
    except DatabaseError as error:
        logger.info("auth event=openid_rotation_failed reason=%s detail=%s", reason, type(error).__name__)
        return False
    logger.info("auth event=openid_rotated reason=%s user=%s", reason, user_pk)
    return True


def _logout_credential_user_pk(request):
    """Best-effort: which user, if any, does this request's credential belong to?

    Tried in the order prompts/23 §2 names: the session cookie first
    (`check_authentication` -> `payload["id"]`), then the auto-login cookie
    itself, decoded exactly as `AutoLoginView` decodes it (`payload["oid"]` ->
    the row that carries it). Returns the user's primary key, or None when no
    credential resolves - anonymous callers included, in which case there is
    nothing whose openid could be rotated.

    Never raises for the failures this endpoint already tolerates: a missing,
    expired or undecodable session cookie (`jwt.PyJWTError` / `RuntimeError`),
    an invalid auto-login cookie, or a database that misbehaves
    (`DatabaseError`). Anything else is a programming error and is allowed to
    surface.
    """
    try:
        return check_authentication(request)["id"]
    except (jwt.PyJWTError, RuntimeError):
        pass  # no cookie, expired or undecodable - fall through to the auto-login cookie

    token = request.COOKIES.get(settings.AUTO_LOGIN_COOKIE)
    if not token:
        return None
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms="HS256", options={"require": ["oid", "exp"]})
    except jwt.PyJWTError:
        return None
    try:
        user = User.objects.filter(openid=payload["oid"]).first()
    except DatabaseError as error:
        logger.info("auth event=logout_rotation_lookup_failed detail=%s", type(error).__name__)
        return None
    return str(user.id) if user is not None else None


# isvalidEmail moved to shared/utils.py (prompt 04 §5.3) and imported at the top.
# check did not accept perfectly valid passwords
# def isstrongPassword(password):
#    return bool(re.fullmatch(r'[A-Za-z0-9@#$%^&+=]{8,}', password))


def authentication_failed(request):
    response = Response()
    response.exception = True
    response.status_code = 401
    response.data = {"detail": ["Login credentials expired or not accepted! Please log out and in again!"]}

    for cookie in request.COOKIES:
        if cookie != settings.AUTO_LOGIN_COOKIE:
            response.delete_cookie(cookie)

    return response


class OTPMixin:
    def generate_otp(self, email, otp_base32):

        # generate QR code image to set up 2FA
        otp_auth_url = pyotp.totp.TOTP(otp_base32).provisioning_uri(name=email, issuer_name="Azura")

        json = {"otp_auth_url": otp_auth_url}

        return Response(json, status=status.HTTP_200_OK)


class PasswordResetRequestMixin:
    def send_email(self, user, locale="en", test=False):

        if test:
            user = User.objects.order_by("id").first()

        # token will be valid up to three days
        uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
        token = password_token_generator.make_token(user)

        reset_url = "https://" + settings.RESET + "/" + locale + "/" + uidb64 + "/" + token

        if test:
            reset_url = ""

        destination = user.email

        if test:
            destination = "nobody@azura-eln.com"

        send_html_email(
            "shared/html/reset.html",
            "Password reset request",
            {"$NAME": user.name, "$HOME": settings.HOME, "$URL": reset_url},
            [destination],
        )

        return Response(status=status.HTTP_200_OK)


class RegisterView(APIView, OTPMixin):
    def put(self, request):

        form = {}  # make separate form to ensure only intended input is passed to serializer

        try:
            form["name"] = request.data["name"]
            form["email"] = request.data["email"]
            form["username"] = request.data["email"]
            form["password"] = request.data["password"]
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise APIException("Invalid input!") from None

        if not isvalidEmail(form["email"]):  # first custom check of email format validity
            raise APIException("Not a valid email address!")

        #        if not isstrongPassword(form['password']): # first custom check of password complexity
        #            raise APIException('Password does not meet the requirements!')

        try:  # check of password complexity; defined by AUTH_PASSWORD_VALIDATORS in settings.py
            validate_password(form["password"], form["email"])
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise APIException("Password does not meet the requirements!") from None

        form["otp_base32"] = pyotp.random_base32()  # generate QR code

        serializer = UserSerializer(data=form)  # second check of email format validity

        if serializer.is_valid():
            serializer.save()  # includes email send check
        else:
            raise APIException(str(serializer.errors))

        # do not do 2FA if it is not enforced in global settings
        try:
            globals_instance = get_globals()

            if not globals_instance.enforce_2fa:
                return Response(status=status.HTTP_200_OK)
        except Globals.DoesNotExist:
            pass

        return self.generate_otp(serializer.data["email"], form["otp_base32"])


class AdminRegisterView(APIView, PasswordResetRequestMixin):
    def put(self, request):

        try:
            payload = check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        check_authentication_superuser(payload)

        form = {}

        try:
            form["name"] = request.data["name"]
            form["email"] = request.data["email"]
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise APIException("Invalid input!") from None

        locale = request.data.get("locale", "en")

        if not isvalidEmail(form["email"]):  # first custom check of email format validity
            raise APIException("Not a valid email address!")

        form["password"] = pyotp.random_base32()  # random password that new user will need to reset

        serializer = UserSerializer(data=form)  # second check of email format validity

        if serializer.is_valid():
            self.send_email(None, locale, True)  # test sending email first
            serializer.save()  # will send activation email
        else:
            raise APIException(str(serializer.errors))

        try:
            user = User.objects.get(email=form["email"])
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise NotFound("User not found!") from None

        return self.send_email(user, locale, False)  # will send password reset link


class LoginMixin:
    def make_jwt(self, user, staff, superuser, auto_login=False, token_expiration=None):

        update_last_login(None, user)  # last_login update is not done automatically

        cookie_value = settings.COOKIE_VALUE

        if staff:
            cookie_value = settings.COOKIE_VALUE_STAFF

        if superuser:
            cookie_value = settings.COOKIE_VALUE_ADMIN

        if token_expiration is None:
            expiration = datetime.now(UTC) + timedelta(
                seconds=settings.AUTH_LOGIN_COOKIE_MAX_AGE
            )  # token valid for 8 hours
        else:
            expiration = datetime.fromtimestamp(token_expiration)

        payload = {
            "id": str(user.id),
            "tag": user.name,
            "exp": expiration.timestamp(),  # more accurate expiration calculation with timestamp conversion
            "stf": staff,
            "spr": superuser,
            "res": user.restrict_access,  # enable access restrictions
            "acc": user.runsheet_access,  # select prefix values which can be accessed
        }

        token = jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")

        messages = Message.objects.filter(to_user_id__exact=user.id)

        new_message = "false"
        for message in messages:
            if message.new_message:
                new_message = "true"
                break

        response = Response()

        # store token in cookie; only accessible to backend due to httponly
        # §3.4: attributes set deliberately on every cookie; names untouched.
        response.set_cookie(
            key=settings.HTTP_ONLY_COOKIE,
            value=token,
            httponly=True,
            samesite="Strict",
            secure=settings.AUTH_COOKIE_SECURE,
            max_age=settings.AUTH_LOGIN_COOKIE_MAX_AGE,
        )

        # set cookie to signal frontend user is logged in
        response.set_cookie(
            key=settings.COOKIE,
            value=cookie_value,
            httponly=False,
            samesite="Strict",
            secure=settings.AUTH_COOKIE_SECURE,
            max_age=settings.AUTH_LOGIN_COOKIE_MAX_AGE,
        )

        # set cookie to signal frontend that user has received a new message or not
        response.set_cookie(
            key="new_message",
            value=new_message,
            httponly=False,
            samesite="Strict",
            secure=settings.AUTH_COOKIE_SECURE,
            max_age=settings.AUTH_LOGIN_COOKIE_MAX_AGE,
        )

        # set cookie to give expiration date of jwt login credentials
        response.set_cookie(
            key="expiration",
            value=expiration,
            httponly=False,
            samesite="Strict",
            secure=settings.AUTH_COOKIE_SECURE,
            max_age=settings.AUTH_LOGIN_COOKIE_MAX_AGE,
        )

        if not auto_login:
            return response

        auto_expiration = datetime.now(UTC) + timedelta(
            seconds=settings.AUTH_AUTO_LOGIN_COOKIE_MAX_AGE
        )  # token valid for 4 weeks

        auto_payload = {
            "oid": str(user.openid),
            "exp": auto_expiration.timestamp(),  # more accurate expiration calculation with timestamp conversion
        }

        auto_token = jwt.encode(auto_payload, settings.SECRET_KEY, algorithm="HS256")

        # store token in cookie; only accessible to backend due to httponly
        response.set_cookie(
            key=settings.AUTO_LOGIN_COOKIE,
            value=auto_token,
            httponly=True,
            samesite="Strict",
            secure=settings.AUTH_COOKIE_SECURE,
            max_age=settings.AUTH_AUTO_LOGIN_COOKIE_MAX_AGE,
        )

        return response


class LoginView(APIView, LoginMixin):
    def put(self, request):

        try:
            email = request.data["email"]
            password = request.data["password"]
            auto_login_request = request.data["auto_login"]
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise APIException("Invalid input!") from None

        if email is None or password is None or auto_login_request is None:
            raise AuthenticationFailed("Invalid input!")

        try:
            user = User.objects.filter(email=email).first()
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            # docker/VALIDATION.md §2.9 (owner-approved 2026-12-27): the bare except
            # used to swallow *everything* - a transient database error and a missing
            # account answered the same 403 with no trace of the cause, and two live
            # logins did exactly that with the user present. The traceback now goes to
            # the log (event name follows the §3.3 convention); the wire answer is
            # unchanged, and the email is not logged - same rule as note_login_failure.
            logger.exception("auth event=login_lookup_failed ip=%s", request_ip(request))
            raise AuthenticationFailed("User account not found!") from None

        # §3.7, restored to reachable: the attribute access used to sit inside the try
        # above, so a None from `.first()` raised AttributeError first, the bare except
        # caught it, and this check - and its note_login_failure - never ran. The wire
        # answer is unchanged (403, same detail); the failure is now counted and logged
        # like every other rejection, and a real database error keeps its own traceback.
        if user is None:
            note_login_failure(request, None, "user_not_found")
            raise AuthenticationFailed("User account not found!")

        staff = user.is_staff
        superuser = user.is_superuser

        auto_login = False
        if type(auto_login_request) is bool and auto_login_request:
            auto_login = True

        if user.is_active is False:
            note_login_failure(request, user, "account_not_activated")
            raise AuthenticationFailed("Account not activated!")

        if user.email_verified is False:
            note_login_failure(request, user, "email_not_verified")
            raise AuthenticationFailed("Email address not verified!")

        if not user.check_password(password):
            note_login_failure(request, user, "incorrect_password")
            raise AuthenticationFailed("Incorrect password!")

        # start 2FA if enforced by default or by global settings
        # exception for superuser that has empty otp_base32
        if not superuser or user.otp_base32 is not None:
            # §3.0: signed, expiring handoff token keyed by SECRET_KEY. The old key was
            # `base64.b64encode((year+month+day).to_bytes(32,'big'))`: a ~100-value public keyspace
            # that Fernet also rejects outright, which measured as HTTP 500 for every login that
            # reached this branch. The wire format is unchanged: one opaque string under `user_id`.
            handoff = issue_handoff(user)

            # §3.9: one explicit fail-closed read replaces a try/except whose handler returned
            # the handoff token too, i.e. a missing Globals row enforced 2FA by accident.
            if globals_enforce_2fa():
                if auto_login:
                    user.openid_2fa = False  # ensure 2FA auto-login is not enabled by default when re-logging in
                    user.save()
                logger.info("auth event=login_2fa_handoff user=%s ip=%s", user.name, request_ip(request))
                return Response(handoff, status=status.HTTP_200_OK)

        # proceed without 2FA
        logger.info("auth event=login_success user=%s ip=%s", user.name, request_ip(request))

        return self.make_jwt(user, staff, superuser, auto_login)


class AutoLoginView(APIView, LoginMixin):
    def put(self, request):

        # §3.8: the body used to be logged whole, and on this endpoint it *is* the session
        # credential (`openid` + `exp` travel in the cookie, and DRF would echo the body). Only
        # field *names* and the media type are logged now. Reading `request.data` here is
        # load-bearing, not incidental: an unparseable body must keep answering HTTP 415
        # `Unsupported media type "..." in request.`, which is the frozen cell
        # tests/test_shared_contract.py pins for auto-login PUT with no body.
        body_fields = ",".join(request.data.keys()) if hasattr(request.data, "keys") else ""
        logger.info(
            "auth event=auto_login_requested fields=%s content_type=%s",
            body_fields,
            request.META.get("CONTENT_TYPE", "-"),
        )
        token = request.COOKIES.get(settings.AUTO_LOGIN_COOKIE)

        if not token:
            raise APIException("No token present!")

        try:  # §3.7: PyJWT's expiry check is correct, so verify_exp is back on
            payload = jwt.decode(
                token, settings.SECRET_KEY, algorithms="HS256", options={"require": ["oid", "exp"]}
            )  # nasty: algorithmS for decode
        except jwt.ExpiredSignatureError:
            logger.info("auth event=auto_login_token_expired")
            raise AuthenticationFailed("Token is expired!") from None
        except jwt.InvalidTokenError:
            logger.info("auth event=auto_login_token_invalid")
            raise AuthenticationFailed("Token not valid!") from None

        try:
            user = User.objects.filter(openid=payload["oid"]).first()
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            logger.info("auth event=auto_login_user_unreadable")
            raise AuthenticationFailed("User not found!") from None

        if user is None:  # §3.7: an unknown openid used to raise AttributeError -> HTTP 500
            logger.info("auth event=auto_login_unknown_openid")
            raise AuthenticationFailed("User not found!")

        if user.is_active is False:
            raise AuthenticationFailed("Account not activated!")

        if user.email_verified is False:
            raise AuthenticationFailed("Email address not verified!")

        staff = user.is_staff
        superuser = user.is_superuser

        # check if 2FA enforced by default or by global settings
        # exception for superuser that has empty otp_base32
        # §3.9: fail closed on a missing Globals row, and swallow 2FA problems only
        if (not superuser or user.otp_base32 is not None) and globals_enforce_2fa() and not user.openid_2fa:
            raise AuthenticationFailed("Two-factor authentication not verified for automatic login!")

        # proceed without 2FA
        logger.info("auth event=auto_login_success user=%s ip=%s", user.name, request_ip(request))

        return self.make_jwt(user, staff, superuser)


class LoginOTPView(APIView, LoginMixin):
    def put(self, request):  # for login process with otp after password check

        try:
            encrypted_id = request.data["user_id"]
            otp = request.data["otp"]
            auto_login_request = request.data["auto_login"]
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise APIException("Invalid input!") from None

        if encrypted_id is None or otp is None or auto_login_request is None:
            raise AuthenticationFailed("Invalid input!")

        # §3.0: resolve the signed handoff token. Every failure answers with the body the
        # frontend already handles for a second leg that does not match you, and never 500s:
        # the old `Fernet(base64.b64encode((year+month+day).to_bytes(32,'big')))` line raised
        # ValueError on *every* request, so login-otp was unreachable (measured HTTP 500) while
        # being trivially forgeable by anyone able to read the source.
        user = read_handoff(encrypted_id)

        if user is None:
            logger.info("auth event=otp_handoff_rejected ip=%s", request_ip(request))
            raise AuthenticationFailed("User not found!")

        if not consume_handoff(encrypted_id):  # §3.0: one attempt per handoff token
            logger.info("auth event=otp_handoff_replayed ip=%s", request_ip(request))
            raise AuthenticationFailed("User not found!")

        attempts = count_auth_attempt("otp", str(user.id))
        if attempts > settings.AUTH_OTP_MAX_ATTEMPTS:  # §3.0: per user, per window
            logger.info(
                "auth event=otp_attempts_exceeded user=%s ip=%s attempts=%s limit=%s",
                user.name,
                request_ip(request),
                attempts,
                settings.AUTH_OTP_MAX_ATTEMPTS,
            )
            raise AuthenticationFailed("Two-factor authentication not verified!")

        staff = user.is_staff
        superuser = user.is_superuser

        auto_login = False
        if type(auto_login_request) is bool and auto_login_request:
            auto_login = True

        if user.is_active is False:
            raise AuthenticationFailed("Account not activated!")

        if user.email_verified is False:
            raise AuthenticationFailed("Email address not verified!")

        if not user.otp_base32:
            raise AuthenticationFailed("Please reset password! Two-factor authentication not set up fully!")

        totp = pyotp.TOTP(user.otp_base32)

        # §3.0: the clock is pinned and the window is stated deliberately. pyotp's default
        # `valid_window` in the installed version is 0 (exact 30 s step only), which breaks
        # on a user's clock drift; 1 means the check accepts the current step plus one step
        # either side, i.e. **±30 s**. What actually bounds brute force is the per-user
        # attempt cap plus the single-use handoff token above.
        if not totp.verify(otp, for_time=datetime.now(UTC), valid_window=1):
            raise AuthenticationFailed("Two-factor authentication not verified!")

        user.openid_2fa = True  # indicate that 2fa has been passed
        user.save()

        return self.make_jwt(user, staff, superuser, auto_login)


class LogoutView(APIView):
    def post(self, request):
        response = Response()

        # also check when authentication fails, because that also deletes cookies
        for cookie in request.COOKIES:
            if cookie != settings.AUTO_LOGIN_COOKIE:
                response.delete_cookie(cookie)

        # H2 (prompts/23 §2): logout now revokes the auto-login credential too.
        # The view has no auth guard and answers 200 anonymously - both stay, so
        # the user is resolved best-effort and the rotation is best-effort with
        # it; when no credential resolves (anonymous callers), nothing is rotated,
        # because the view cannot know whose it would be.
        #
        # Security consequence, stated because it is real: a third party can
        # already wipe another user's cookies (docs/auth-flows.md §7 says so),
        # and after this change they can also force that user to log in again -
        # the rotation lands on whoever the presented credential belongs to, not
        # on the caller. Nuisance-level CSRF, not account takeover: nothing is
        # read and nothing is granted, and it is strictly better than the status
        # quo, where a copied auto-login cookie survived logout and password
        # reset for its full four weeks. Flagged for prompts/27 (the ledger
        # reconciliation), as prompts/23 §2.1 asks.
        user_pk = _logout_credential_user_pk(request)
        if user_pk is not None:
            rotate_openid(user_pk, reason="logout")

        response.data = {"message": "success"}

        return response


class ActivateView(APIView):
    def get(self, request, uidb64, token):

        html = "<html><body>Account activation failed.</body></html>"

        try:
            id = force_str(urlsafe_base64_decode(uidb64))
            user = User.objects.get(pk=id)

            if user.is_active:
                html_active = "<html><body>Account is already active.</body></html>"
                return HttpResponse(html_active)

            if not token_generator.check_token(user, token):
                html_token = "<html><body>Account activation token has already been used or is invalid.</body></html>"
                return HttpResponse(html_token)

            user.is_active = True
            user.save()

            email_subject = "Account has been activated at " + settings.HOME

            send_html_email(
                "shared/html/activated.html",
                email_subject,
                {"$HOME": settings.HOME, "$NAME": user.name},
                [user.email],
            )

            html = "<html><body>Account has been activated. The user was informed by email.</body></html>"
            return HttpResponse(html)

        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            pass

        return HttpResponse(html)


class EmailVerificationView(APIView):
    def get(self, request, uidb64, token):

        html = "<html><body>Email confirmation failed.</body></html>"

        try:
            id = force_str(urlsafe_base64_decode(uidb64))
            user = User.objects.get(pk=id)

            if not email_token_generator.check_token(user, token):
                html_token = "<html><body>Email confirmation token has already been used or is invalid.</body></html>"
                return HttpResponse(html_token)

            user.email_verified = True
            user.save()

            return redirect("https://" + settings.HOME)

        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            pass

        return HttpResponse(html)


class PasswordResetRequestView(APIView, PasswordResetRequestMixin):
    def put(self, request):

        try:
            email = request.data["email"]
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise NotFound("Invalid input!") from None

        locale = request.data.get("locale", "en")

        try:
            user = User.objects.get(email=email)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise NotFound("User not found!") from None

        if user.is_superuser:
            raise AuthenticationFailed("Password reset request not allowed for superuser!")

        if user.is_staff:
            raise AuthenticationFailed("Password reset request not allowed for controller! Contact admin for reset.")

        return self.send_email(user, locale, False)


class AdminPasswordResetRequestView(APIView, PasswordResetRequestMixin):
    def put(self, request):

        try:
            payload = check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        check_authentication_superuser(payload)

        try:
            email = request.data["email"]
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise NotFound("Invalid input!") from None

        locale = request.data.get("locale", "en")

        try:
            user = User.objects.get(email=email)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise NotFound("User not found!") from None

        return self.send_email(user, locale, False)


class PasswordResetView(APIView, OTPMixin):
    def put(self, request, uidb64, token):

        password1 = request.data["password1"]
        password2 = request.data["password2"]

        if password1 != password2:
            raise APIException("Passwords are not identical!")

        #       check did not accept perfectly valid passwords
        #        if not isstrongPassword(password1): # first custom check of password complexity
        #            raise APIException('Password does not meet the requirements!')

        try:
            id = force_str(urlsafe_base64_decode(uidb64))
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise APIException("Could not read user information!") from None

        try:
            user = User.objects.get(pk=id)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise NotFound("User not found!") from None

        # token will be valid up to three days
        if not password_token_generator.check_token(user, token):
            raise APIException("Invalid password reset credentials!")

        if settings.AUTH_SINGLE_USE_RESET_TOKEN and token_is_spent(token):  # §3.1
            # A reset link hashes `email`, which a reset does not change, so today the link
            # stays replayable until PASSWORD_RESET_TIMEOUT expires it. Making it single-use
            # is behind that setting because a client that reloads the link once would now
            # lose its reset - flagged as a contract risk, default keeps today's answer.
            raise APIException("Invalid password reset credentials!")

        try:  # second custom check of password complexity; defined by AUTH_PASSWORD_VALIDATORS in settings.py
            validate_password(password1, user.email)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise APIException("Password does not meet the requirements!") from None

        # do not do 2FA if it is not enforced in global settings
        try:
            globals_instance = get_globals()

            if not globals_instance.enforce_2fa:
                user.set_password(password1)
                user.save()
                # H2 (prompts/23 §2): changing the password ends existing sessions -
                # the standard expectation. The auto-login credential is revoked with
                # the same rotation logout uses; `rotate_openid` swallows database
                # failures by design, so a completed password change never becomes a
                # 500 because the revocation step could not land.
                rotate_openid(user.pk, reason="password_reset")

                return Response(status=status.HTTP_200_OK)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            pass

        user.otp_base32 = pyotp.random_base32()  # generate new QR code
        user.set_password(password1)
        user.save()
        # H2 (prompts/23 §2): the 2FA-enforced path rotates too - both `set_password`
        # sites in this view end the outstanding auto-login sessions.
        rotate_openid(user.pk, reason="password_reset")

        # generate otp
        return self.generate_otp(user.email, user.otp_base32)


class ResendTokenView(APIView, LoginMixin):
    def get(self, request):
        try:
            payload = check_authentication(request)
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            return authentication_failed(request)

        check_authentication_superuser(payload)

        try:  # check that user is still superuser in database
            user = User.objects.get(id=payload["id"])
        except:  # noqa: E722  # S7 refused narrowing - docs/api/shared.md 8.2
            raise AuthenticationFailed("User not found!") from None

        staff = user.is_staff
        superuser = user.is_superuser

        if superuser is False:
            raise AuthenticationFailed("Not superuser!")

        # resend token without changing expiration date
        return self.make_jwt(user, staff, superuser, payload["exp"])
