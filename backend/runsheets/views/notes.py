"""The note views (prompt 13 §6, split step 1).

Verbatim move of `AddNoteView` and `DeleteNoteView` out of `_legacy.py`; the atomic
read-modify-write fix of prompt 13 §5 lands in the commit that follows. Both routes
skip the sheet-owner check the step routes run first: anybody logged in may annotate,
and deletion is up to the author *or* the owner.
"""

import json
import re

from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed, NotFound, ParseError
from rest_framework.response import Response
from rest_framework.views import APIView

from shared.utils import get_prefix_list
from shared.views import authentication_failed, check_authentication

from ..models import Header, Step
from ._base import CLEANHTML


class AddNoteView(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        # allow add note by any logged in user

        step_id = request.data['id']
        note_text = request.data['note_text']

        if not len(note_text):
            raise ParseError('Empty note not permitted!')

        note_text = re.sub(CLEANHTML, '', note_text) # remove HTML tags        

        name = payload['tag']

        try:
            step_instance = Step.objects.get(id=step_id)
        except:
            raise NotFound('Object not found!')

        if len(getattr(step_instance,'operator_stop')):
            raise ParseError('Edit not permitted for finished step!')

        if payload['res']:
            prefix_list = get_prefix_list(payload['acc'])

            if not step_instance.header_id.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        if step_instance.notes:
            try:
                json_object = json.loads(step_instance.notes)
            except:
                raise ParseError('JSON storage error!')
        else:
            json_object = []

        json_object.append({'name': name, 'user_id': payload['id'], 'text': note_text})
        
        try:
            step_instance.notes = json.dumps(json_object)
            step_instance.save()
        except:
            raise ParseError('Error saving JSON object!')

        return Response(step_instance.notes,status=status.HTTP_200_OK)

class DeleteNoteView(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except:
            return authentication_failed(request)

        # allow delete note maker and experiment sheet owner

        step_id = request.data['id']
        note_index = request.data['note_index']       

        try:
            step_instance = Step.objects.get(id=step_id)
        except:
            raise NotFound('Object not found!')

        if len(getattr(step_instance,'operator_stop')):
            raise ParseError('Edit not permitted for finished step!')

        if payload['res']:
            prefix_list = get_prefix_list(payload['acc'])

            if not step_instance.prefix in prefix_list:
                raise AuthenticationFailed("Access denied because of experiment sheet prefix!")

        try:
            json_object = json.loads(step_instance.notes)
        except:
            raise ParseError('JSON storage error!')

        if not len(json_object) > note_index:
            raise ParseError('Note to be deleted not found!')

        if json_object[note_index]['user_id'] == payload['id']:
            json_object.pop(note_index)
        else:
            header_id = step_instance.header_id.id

            try:
                header_instance = Header.objects.get(id=header_id)
            except:
                raise NotFound('Header object not found!')

            # only allow delete if user owns header
            if payload['tag'] != header_instance.name:
                raise AuthenticationFailed('Not author or owner of experiment sheet!')

            json_object.pop(note_index)

        try:
            step_instance.notes = json.dumps(json_object)
            step_instance.save()
        except:
            raise ParseError('Error saving JSON object!')

        return Response(step_instance.notes,status=status.HTTP_200_OK)
