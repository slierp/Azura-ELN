from ast import Pass
from rest_framework.views import APIView
from rest_framework.response import Response
from django.http.response import FileResponse
from rest_framework.exceptions import AuthenticationFailed, APIException, NotFound, ParseError
from .serializers import UserSerializer, SingleUserSerializer, GlobalsSerializer, MessageSerializer, ActiveUserSerializer, ProfilePictureSerializer
from .models import User, Globals, Message
import os
from django.shortcuts import get_object_or_404
from django.core.mail import EmailMessage
from datetime import datetime, timedelta, timezone
from .views import check_authentication, authentication_failed, check_authentication_superuser, isvalidEmail

from django.conf import settings
import re
CLEANHTML = re.compile('<.*?>')

from rest_framework import status
    
class ProfileView(APIView):

    def get(self, request):
        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        user = User.objects.filter(id=payload['id']).first()
        serializer = SingleUserSerializer(user)

        return Response(serializer.data, status=status.HTTP_200_OK)

    def put(self, request):
        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        # only allow setting first_name and last_name
        form = {}

        try:
            form.update({'first_name': request.data['first_name']})
        except:
            pass

        try:
            form.update({'last_name': request.data['last_name']})
        except:
            pass

        user = get_object_or_404(User, id=payload['id']) # get user based on id in token
        serializer = SingleUserSerializer(user, data=form, partial=True) # update field

        if serializer.is_valid():
            serializer.save()
        else:
            raise APIException(str(serializer.errors))

        return Response(status=status.HTTP_200_OK)
    
class GetProfilesView(APIView):

    def get(self, request):
        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        users = User.objects.order_by('name') 
        user_serializer = UserSerializer(users, many=True)

        return Response(user_serializer.data, status=status.HTTP_200_OK)

class GetActiveProfilesView(APIView):

    def get(self, request):
        try:
            check_authentication(request)
        except:
            return authentication_failed(request)

        users = User.objects.filter(is_active=True).order_by('name') 
        serializer = ActiveUserSerializer(users, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)

class EditProfileView(APIView):
    def put(self, request):
        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        if not 'id' in request.data:
            raise APIException('No user id provided!')
        
        try:
            user_instance = User.objects.get(pk=request.data['id'])
        except:
            raise NotFound('User not found!')       

        form = {} # only allow listed keys to be overwritten
        keys = ['id','name','email','is_active','is_staff','is_superuser','email_verified','restrict_access','runsheet_access']

        for key in keys:
            if key in request.data:
                form[key] = request.data[key]

        # preserve at least one superuser
        if user_instance.is_superuser and not form['is_superuser']:
            count = User.objects.filter(is_superuser=True).count()

            if count < 2:
                raise ParseError('Action not allowed. One superuser needs to remain!')

        if 'email' in request.data: # username always equal to email
            form['username'] = request.data['email']

        serializer = UserSerializer(user_instance, data=form, partial=True)

        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        else:
            response = Response()
            response.status_code = 500
            response.data = {
                "detail": [str(serializer.errors)]
            }

            return response

class DeleteProfileView(APIView):
    def put(self, request):        

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        superuser_id = payload['id']
        user_id = request.data['id']

        if superuser_id == user_id:
            raise AuthenticationFailed('Not allowed to delete your own superuser account!')

        user_instance = get_object_or_404(User, id=user_id)

        user_instance.delete()

        return Response(status=status.HTTP_200_OK)

class GetGlobalsView(APIView):

    def get(self, request):

        try:
            check_authentication(request)
        except:
            return authentication_failed(request)

        try:
            instance = Globals.objects.get(pk=1)
            serializer = GlobalsSerializer(instance)

            # also send timestamp from django, so frontend does not have to use browser time
            response = Response(serializer.data, status=status.HTTP_200_OK)
            response.data['time'] = datetime.now(timezone.utc)
            return response
        except:
            return Response(status=status.HTTP_200_OK)

class EditGlobalsView(APIView):

    def put(self,request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        try: # only one Globals object so get first one
            instance = Globals.objects.get(pk=1)
        except:
            pass

        if 'instance' in locals(): # edit if globals already exists
            serializer = GlobalsSerializer(instance, data=request.data, partial=True)
            if serializer.is_valid():
                serializer.save()
            else:
                raise APIException(str(serializer.errors))
        else: # create if globals does not already exist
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
        except:
            return authentication_failed(request)

        check_authentication_superuser(payload)

        try:
            email = request.data['email']
        except:
            return ParseError('Required fields not present!')

        if not isvalidEmail(email):
            raise APIException('Not a valid email address!')

        email_subject = 'Message from ' + settings.HOME

        message = 'This is just an e-mail test message.'

        file = open("shared/html/message.html", "rt")
        email_body = file.read()
        email_body = email_body.replace('$HOME',settings.HOME)
        email_body = email_body.replace('$MESSAGE',message)

        email = EmailMessage(
            email_subject,
            email_body,
            settings.DEFAULT_FROM_EMAIL,
            [email],
        )

        email.content_subtype = "html" 
        
        try:
            email.send()
        except:
            raise APIException('Email dispatch failed!')

        response = Response()
        response.data = {'message': 'success'}
        return response


class MessageView(APIView):

    def post(self, request): # send message(s)

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        form = {}

        try:
            form['to_user'] = request.data['to_user']
            form['message'] = request.data['message']
        except:
            raise APIException('Invalid input!')

        if not form['message']:
            raise APIException('Message is empty!')

        form['message'] = re.sub(CLEANHTML, '', form['message']) # remove HTML tags
        form['from_user'] = payload['tag']

        if form['to_user'] and len(form['to_user']):

            try: # check that user is still superuser in database
                to_user = User.objects.get(name=form['to_user'])
            except:
                raise NotFound('User not found!')

            form['to_user_id'] = to_user.id
            form['new_message'] = True

            serializer = MessageSerializer(data=form,partial=True)

            if serializer.is_valid():
                serializer.save()
            else:
                raise APIException(str(serializer.errors))
        else:
            check_authentication_superuser(payload)

            users = User.objects.filter(is_active=True)

            form['new_message'] = True

            for user in users:
                form_copy = form
                form_copy['to_user_id'] = user.id
            
                serializer = MessageSerializer(data=form_copy,partial=True)

                if serializer.is_valid():
                    serializer.save()
                else:
                    raise APIException(str(serializer.errors))

        return Response(status=status.HTTP_200_OK)

    def get(self, request): # get messages

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        messages = Message.objects.filter(to_user_id__exact=payload['id']).order_by('-date').all()

        new_message = 'false'
        for message in messages:
            if message.new_message:
                new_message = 'true'
                messages.update(new_message=False)
                break

        serializer = MessageSerializer(messages, many=True)
        
        response = Response()

        # set new_message cookie to false
        expiration = datetime.now(timezone.utc) + timedelta(hours=8)
        response.set_cookie(key='new_message', value=new_message, httponly=False, samesite='strict', secure=True,expires=expiration)
        
        response.data = serializer.data
        response.status=status.HTTP_200_OK

        return response

    def put(self, request): # delete message

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        try:
            message_id = request.data
        except:
            raise APIException('Invalid input!')

        message = get_object_or_404(Message, id=message_id)

        if not str(message.to_user_id.id) == payload['id']:
            raise APIException('Not recipient of message to be deleted!')

        message.delete()

        return Response(status=status.HTTP_200_OK)

class TimeView(APIView):

    def get(self, request):
        # no user authentication required
        response = Response()
        response.data = {}
        response.data['time'] = datetime.now(timezone.utc)
        response.status = status.HTTP_200_OK
        return response

class EditProfilePictureView(APIView):

    def put(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        user = get_object_or_404(User, id=payload['id'])

        serializer = ProfilePictureSerializer(user,data=request.data)

        if serializer.is_valid():
            user.profile_picture.delete()
            serializer.save()
        else:
            raise APIException(str(str(serializer.errors)))

        return Response(status=status.HTTP_200_OK)

class DeleteProfilePictureView(APIView):

    def delete(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        user = get_object_or_404(User, id=payload['id'])

        user.profile_picture.delete()

        return Response(status=status.HTTP_200_OK)

class GetProfilePictureView(APIView):

    def get(self, request, path):

        try:
            check_authentication(request)
        except:
            return authentication_failed(request)

        profile_dir = os.path.join(settings.MEDIA_ROOT, 'profile_pictures')
        joined_request_path = os.path.join(profile_dir, path)

        # in production, fileresponse should transfer to uwsgi filewrapper, which is more efficient than django
        # even more efficient would be apache, but that is currently not as secure as through django
        response = FileResponse(open(joined_request_path,'rb'))
        return response