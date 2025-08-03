from ast import Pass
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
from .utils import token_generator, email_token_generator, password_token_generator
from django.core.mail import EmailMessage
from datetime import datetime, timedelta, timezone
#import urllib.request
import json # JWT library used by default
#from jose import jwt as jose_jwt # JWT library used by microsoft
#import uuid

from django.conf import settings
import re
import base64

from cryptography.fernet import Fernet

from rest_framework import status
import pyotp

def check_authentication(request):
    token = request.COOKIES.get(settings.HTTP_ONLY_COOKIE)

    if not token:
        raise

    try: # turn off expiration check because it is incorrect
        payload = jwt.decode(token,settings.SECRET_KEY,algorithms='HS256',
                             options={"require": ['id','tag','exp','stf','spr','res','acc'],"verify_exp": False}) # nasty: algorithmS for decode
    except:
        raise

    # checking expiration manually because jwt decode does it incorrectly
    if datetime.now(timezone.utc).timestamp() > payload['exp']:
        raise

    return payload

def check_authentication_staff(payload):

    # only allow edit if user is staff
    # check database every time; do not allow wait for jwt to expire

    #try:
    #    staff_instance = User.objects.get(id=payload['id'])
    #except:
    #    raise NotFound('User not found!')

    #if not getattr(staff_instance,'is_staff'):
    #    raise AuthenticationFailed('Current account is not staff!')

    if not payload['stf']:
        raise AuthenticationFailed('Current account is not controller!')

def check_authentication_superuser(payload):

    # only allow edit if user is superuser
    # check database every time; do not allow wait for jwt to expire

    #try:
    #    superuser_instance = User.objects.get(id=payload['id'])
    #except:
    #    raise NotFound('User not found!')

    #if not getattr(superuser_instance,'is_superuser'):
    #    raise AuthenticationFailed('Current account is not superuser!')

    if not payload['spr']:
        raise AuthenticationFailed('Current account is not superuser!')

def isvalidEmail(email):

    if not len(email):
        return False

    pattern = '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}$'

    objs = re.search(pattern, email)
    try:
        if objs.string == email:
            return True
    except:
        return False

#check did not accept perfectly valid passwords
#def isstrongPassword(password):
#    return bool(re.fullmatch(r'[A-Za-z0-9@#$%^&+=]{8,}', password))

def authentication_failed(request):
    response = Response()
    response.exception = True
    response.status_code = 401
    response.data = {
        "detail": ['Login credentials expired or not accepted! Please log out and in again!']
    }

    for cookie in request.COOKIES:
        if cookie != settings.AUTO_LOGIN_COOKIE:
            response.delete_cookie(cookie)
    
    return response

class OTPMixin(object):

    def generate_otp(self,email,otp_base32):

        # generate QR code image to set up 2FA
        otp_auth_url = pyotp.totp.TOTP(otp_base32).provisioning_uri(
        name=email, issuer_name='Azura')

        json = {'otp_auth_url': otp_auth_url}

        return Response(json,status=status.HTTP_200_OK)

class PasswordResetRequestMixin(object):

    def send_email(self,user,locale='en',test=False):

        if test:
            user = User.objects.order_by('id').first()

        # token will be valid up to three days
        uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
        token = password_token_generator.make_token(user)

        reset_url= 'https://' + settings.RESET + '/' + locale + '/' + uidb64 + '/' + token

        if test:
            reset_url = ''

        email_subject='Password reset request'

        file = open("shared/html/reset.html", "rt")
        email_body = file.read()
        email_body = email_body.replace('$NAME',user.name)
        email_body = email_body.replace('$HOME',settings.HOME)
        email_body = email_body.replace('$URL',reset_url)

        destination = user.email

        if test:
            destination = 'nobody@azura-eln.com'

        email = EmailMessage(
            email_subject,
            email_body,
            settings.DEFAULT_FROM_EMAIL,
            [destination],
        )
        
        email.content_subtype = "html" 

        try:
            email.send()
        except:            
            raise APIException('Email dispatch failed!')

        return Response(status=status.HTTP_200_OK)

class RegisterView(APIView,OTPMixin):

    def put(self, request):

        form = {} # make separate form to ensure only intended input is passed to serializer

        try:
            form['name'] = request.data['name']
            form['email'] = request.data['email']
            form['username'] = request.data['email']
            form['password'] = request.data['password']
        except:
            raise APIException('Invalid input!')

        if not isvalidEmail(form['email']): # first custom check of email format validity
            raise APIException('Not a valid email address!')

#        if not isstrongPassword(form['password']): # first custom check of password complexity
#            raise APIException('Password does not meet the requirements!')

        try: # check of password complexity; defined by AUTH_PASSWORD_VALIDATORS in settings.py
            validate_password(form['password'],form['email'])
        except:
            raise APIException('Password does not meet the requirements!')

        form['otp_base32'] = pyotp.random_base32() # generate QR code

        serializer = UserSerializer(data=form) # second check of email format validity

        if serializer.is_valid():
            serializer.save() # includes email send check
        else:
            raise APIException(str(serializer.errors))

        # do not do 2FA if it is not enforced in global settings
        try:
            globals_instance = Globals.objects.get(pk=1)

            if not globals_instance.enforce_2fa:
                return Response(status=status.HTTP_200_OK)
        except:
            pass

        return self.generate_otp(serializer.data['email'],form['otp_base32'])


class AdminRegisterView(APIView,PasswordResetRequestMixin):

    def put(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        form = {}

        try:
            form['name'] = request.data['name']
            form['email'] = request.data['email']
        except:
            raise APIException('Invalid input!')

        if 'locale' in request.data:
            locale = request.data['locale']
        else:
            locale = 'en'

        if not isvalidEmail(form['email']): # first custom check of email format validity
            raise APIException('Not a valid email address!')

        form['password'] = pyotp.random_base32() # random password that new user will need to reset

        serializer = UserSerializer(data=form) # second check of email format validity

        if serializer.is_valid():
            self.send_email(None,locale,True) # test sending email first
            serializer.save() # will send activation email
        else:
            raise APIException(str(serializer.errors))

        try:
            user = User.objects.get(email=form['email'])
        except:
            raise NotFound('User not found!')

        return self.send_email(user,locale,False) # will send password reset link

class LoginMixin(object):

    def make_jwt(self, user, staff, superuser, auto_login=False, token_expiration=None):

        update_last_login(None, user) # last_login update is not done automatically

        cookie_value = settings.COOKIE_VALUE

        if staff:
            cookie_value = settings.COOKIE_VALUE_STAFF

        if superuser:
            cookie_value = settings.COOKIE_VALUE_ADMIN

        if token_expiration is None:
            expiration = datetime.now(timezone.utc) + timedelta(hours=8) # token valid for 8 hours
        else:
            expiration = datetime.fromtimestamp(token_expiration)
            
        payload = {
            'id': str(user.id),
            'tag': user.name,
            'exp': expiration.timestamp(), # more accurate expiration calculation with timestamp conversion
            'stf': staff,
            'spr': superuser,
            'res': user.restrict_access, # enable access restrictions
            'acc': user.runsheet_access, # select prefix values which can be accessed
        }

        token = jwt.encode(payload, settings.SECRET_KEY, algorithm='HS256')

        messages = Message.objects.filter(to_user_id__exact=user.id)

        new_message = 'false'
        for message in messages:
            if message.new_message:
                new_message = 'true'
                break

        response = Response()    

        # store token in cookie; only accessible to backend due to httponly        
        response.set_cookie(key=settings.HTTP_ONLY_COOKIE, value=token, httponly=True, samesite='Strict', secure=True, expires=expiration)
        
        # set cookie to signal frontend user is logged in
        response.set_cookie(key=settings.COOKIE, value=cookie_value, httponly=False, samesite='Strict', secure=True, expires=expiration)
        
        # set cookie to signal frontend that user has received a new message or not
        response.set_cookie(key='new_message', value=new_message, httponly=False, samesite='Strict', secure=True, expires=expiration)

        # set cookie to give expiration date of jwt login credentials
        response.set_cookie(key='expiration', value=expiration, httponly=False, samesite='Strict', secure=True, expires=expiration)

        if not auto_login:
            return response

        auto_expiration = datetime.now(timezone.utc) + timedelta(weeks=4) # token valid for 4 weeks

        auto_payload = {
            'oid': str(user.openid),
            'exp': auto_expiration.timestamp(), # more accurate expiration calculation with timestamp conversion
        }

        auto_token = jwt.encode(auto_payload, settings.SECRET_KEY, algorithm='HS256')

        # store token in cookie; only accessible to backend due to httponly        
        response.set_cookie(key=settings.AUTO_LOGIN_COOKIE, value=auto_token, httponly=True, samesite='Strict', secure=True, expires=auto_expiration)

        return response        

class LoginView(APIView, LoginMixin):

    def put(self, request):

        try:
            email = request.data['email']
            password = request.data['password']
            auto_login_request = request.data['auto_login']            
        except:
            raise APIException('Invalid input!')

        if email is None or password is None or auto_login_request is None:
            raise AuthenticationFailed('Invalid input!')

        try:
            user = User.objects.filter(email=email).first()
            staff = getattr(user,'is_staff')
            superuser = getattr(user,'is_superuser')            
        except:
            raise AuthenticationFailed('User account not found!')
        
        auto_login = False
        if type(auto_login_request) is bool and auto_login_request:
            auto_login = True

        if user.is_active is False:
            raise AuthenticationFailed('Account not activated!')

        if user.email_verified is False:
            raise AuthenticationFailed('Email address not verified!')

        if not user.check_password(password):
            raise AuthenticationFailed('Incorrect password!')

        # start 2FA if enforced by default or by global settings
        # exception for superuser that has empty otp_base32
        if not superuser or user.otp_base32 is not None:

            # encrypt user_id in case user password was compromised in the past
            current_date = datetime.now(timezone.utc)
            date_int = current_date.year + current_date.month + current_date.day
            login_id_encryption_key = base64.b64encode(date_int.to_bytes(32, 'big'))

            fernet = Fernet(login_id_encryption_key)
            encrypted_id = bytes.decode(fernet.encrypt(str(user.id).encode()),'utf-8')

            try:
                globals_instance = Globals.objects.get(pk=1)

                if globals_instance.enforce_2fa:

                    if auto_login:
                        user.openid_2fa = False # ensure 2FA auto-login is not enabled by default when re-logging in
                        user.save()                    
                    return Response(encrypted_id,status=status.HTTP_200_OK)
            except:
                user.openid_2fa = False # ensure 2FA auto-login is not enabled by default when re-logging in
                user.save()                   
                return Response(encrypted_id,status=status.HTTP_200_OK)

        # proceed without 2FA
        return self.make_jwt(user,staff,superuser, auto_login)

class AutoLoginView(APIView, LoginMixin):   
    def put(self, request):

        print(request.data)
        token = request.COOKIES.get(settings.AUTO_LOGIN_COOKIE)

        if not token:
            raise APIException('No token present!')

        try: # turn off expiration check because it is incorrect        
            payload = jwt.decode(token,settings.SECRET_KEY,algorithms='HS256',
                                options={"require": ['oid','exp'],"verify_exp": False}) # nasty: algorithmS for decode
        except:
            raise AuthenticationFailed('Token not valid!')

        # checking expiration manually because jwt decode does it incorrectly
        if datetime.now(timezone.utc).timestamp() > payload['exp']:
            raise AuthenticationFailed('Token is expired!')

        try:
            user = User.objects.filter(openid=payload['oid']).first()
        except:
            raise AuthenticationFailed('User not found!')

        if user.is_active is False:
            raise AuthenticationFailed('Account not activated!')

        if user.email_verified is False:
            raise AuthenticationFailed('Email address not verified!')

        staff = getattr(user,'is_staff')
        superuser = getattr(user,'is_superuser')

        # check if 2FA enforced by default or by global settings
        # exception for superuser that has empty otp_base32
        if not superuser or user.otp_base32 is not None:
            try:
                globals_instance = Globals.objects.get(pk=1)

                if globals_instance.enforce_2fa and not user.openid_2fa:
                    raise AuthenticationFailed('Two-factor authentication not verified for automatic login!')
            except:
                raise AuthenticationFailed('Two-factor authentication not verified for automatic login!')

        # proceed without 2FA
        return self.make_jwt(user,staff,superuser)


class LoginOTPView(APIView, LoginMixin):

    def put(self, request): # for login process with otp after password check

        try:
            encrypted_id = request.data['user_id']
            otp = request.data['otp']  
            auto_login_request = request.data['auto_login']    
        except:
            raise APIException('Invalid input!')

        if encrypted_id is None or otp is None or auto_login_request is None:
            raise AuthenticationFailed('Invalid input!')

        current_date = datetime.now(timezone.utc)
        date_int = current_date.year + current_date.month + current_date.day
        login_id_encryption_key = base64.b64encode(date_int.to_bytes(32, 'big'))

        fernet = Fernet(login_id_encryption_key)
        convert_to_bytes = bytes(encrypted_id, 'utf-8')
        decrypted_id = fernet.decrypt(convert_to_bytes).decode()

        try:
            user = User.objects.filter(id=decrypted_id).first()
        except:
            raise AuthenticationFailed('User not found!')

        staff = getattr(user,'is_staff')
        superuser = getattr(user,'is_superuser')

        auto_login = False
        if type(auto_login_request) is bool and auto_login_request:
            auto_login = True

        if user.is_active is False:
            raise AuthenticationFailed('Account not activated!')

        if user.email_verified is False:
            raise AuthenticationFailed('Email address not verified!')

        if not user.otp_base32:
            raise AuthenticationFailed('Please reset password! Two-factor authentication not set up fully!')

        totp = pyotp.TOTP(user.otp_base32)

        if not totp.verify(otp):
            raise AuthenticationFailed('Two-factor authentication not verified!')

        user.openid_2fa = True # indicate that 2fa has been passed
        user.save()

        return self.make_jwt(user,staff,superuser,auto_login)

class LogoutView(APIView):

    def post(self, request):
        response = Response()

        # also check when authentication fails, because that also deletes cookies
        for cookie in request.COOKIES:
            if cookie != settings.AUTO_LOGIN_COOKIE:
                response.delete_cookie(cookie)

        response.data = {
            'message': 'success'
        }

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

            email_subject = 'Account has been activated at ' + settings.HOME

            file = open("shared/html/activated.html", "rt")
            email_body = file.read()
            email_body = email_body.replace('$HOME',settings.HOME)
            email_body = email_body.replace('$NAME',user.name)

            email = EmailMessage(
                email_subject,
                email_body,
                settings.DEFAULT_FROM_EMAIL,
                [user.email],
            )

            email.content_subtype = "html" 
        
            try:
                email.send()
            except:
                raise APIException('Email dispatch failed!')

            html = "<html><body>Account has been activated. The user was informed by email.</body></html>"
            return HttpResponse(html)

        except:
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

            return redirect('https://' + settings.HOME)

        except:
            pass

        return HttpResponse(html)

class PasswordResetRequestView(APIView,PasswordResetRequestMixin):

    def put(self, request):

        try:
            email = request.data['email']
        except:
            raise NotFound('Invalid input!')

        if 'locale' in request.data:
            locale = request.data['locale']
        else:
            locale = 'en'

        try:
            user = User.objects.get(email=email)
        except:
            raise NotFound('User not found!')

        if getattr(user,'is_superuser'):
            raise AuthenticationFailed('Password reset request not allowed for superuser!')

        if getattr(user,'is_staff'):
            raise AuthenticationFailed('Password reset request not allowed for controller! Contact admin for reset.')

        return self.send_email(user,locale,False)

class AdminPasswordResetRequestView(APIView,PasswordResetRequestMixin):

    def put(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        try:
            email = request.data['email']
        except:
            raise NotFound('Invalid input!')

        if 'locale' in request.data:
            locale = request.data['locale']
        else:
            locale = 'en'

        try:
            user = User.objects.get(email=email)
        except:
            raise NotFound('User not found!')

        return self.send_email(user,locale,False)

class PasswordResetView(APIView,OTPMixin):
    def put(self, request, uidb64, token):

        password1 = request.data['password1']
        password2 = request.data['password2']

        if password1 != password2:
            raise APIException('Passwords are not identical!')

#       check did not accept perfectly valid passwords
#        if not isstrongPassword(password1): # first custom check of password complexity
#            raise APIException('Password does not meet the requirements!')

        try:
            id = force_str(urlsafe_base64_decode(uidb64))
        except:
            raise APIException('Could not read user information!')

        try:
            user = User.objects.get(pk=id)
        except:
            raise NotFound('User not found!')

        # token will be valid up to three days
        if not password_token_generator.check_token(user, token):
            raise APIException('Invalid password reset credentials!')

        try: # second custom check of password complexity; defined by AUTH_PASSWORD_VALIDATORS in settings.py
            validate_password(password1,user.email)
        except:
            raise APIException('Password does not meet the requirements!')

        # do not do 2FA if it is not enforced in global settings
        try:
            globals_instance = Globals.objects.get(pk=1)

            if not globals_instance.enforce_2fa:
                user.set_password(password1)
                user.save()

                return Response(status=status.HTTP_200_OK)
        except:
            pass

        user.otp_base32 = pyotp.random_base32() # generate new QR code
        user.set_password(password1)
        user.save()

        # generate otp
        return self.generate_otp(user.email,user.otp_base32)

class ResendTokenView(APIView,LoginMixin):

    def get(self, request):
        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        try: # check that user is still superuser in database
            user = User.objects.get(id=payload['id'])
        except:
            raise AuthenticationFailed('User not found!')

        staff = getattr(user,'is_staff')
        superuser = getattr(user,'is_superuser')

        if superuser is False:
            raise AuthenticationFailed('Not superuser!')

        # resend token without changing expiration date
        return self.make_jwt(user,staff,superuser,payload['exp'])