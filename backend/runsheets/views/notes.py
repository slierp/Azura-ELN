"""The note views (prompt 13 §6, split step 1).

Verbatim move of `AddNoteView` and `DeleteNoteView` out of `_legacy.py`; prompt 13 §6
then narrowed the bare `except:` families to the `._base` vocabulary, and commit E
(§5) made the read-modify-write of `notes` atomic: the step row is locked
(`locked_row_or_not_found`) for the whole of it, so two annotators cannot lose one of
their notes to a stale full-object save. The storage shape itself - `json.dumps(...)`
into the JSONField - is §1's frozen verdict and is untouched here. Both routes skip
the sheet-owner check the step routes run first: anybody logged in may annotate, and
deletion is up to the author *or* the owner.
"""

import json
import re

from django.db import transaction

from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed, ParseError
from rest_framework.response import Response
from rest_framework.views import APIView

from shared.utils import get_prefix_list
from shared.views import authentication_failed, check_authentication

from ..models import Header, Step
from ._base import (AUTH_ERRORS, CLEANHTML, locked_row_or_not_found,
                    require_prefix_allowed, row_or_not_found)


class AddNoteView(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        # allow add note by any logged in user

        step_id = request.data['id']
        note_text = request.data['note_text']

        if not len(note_text):
            raise ParseError('Empty note not permitted!')

        note_text = re.sub(CLEANHTML, '', note_text) # remove HTML tags

        name = payload['tag']

        # prompt 13 §5 (commit E): the read-modify-write of `notes` is atomic - the step
        # row is locked for the whole of it, so two annotators cannot each append to the
        # snapshot they read and land the other's note.
        with transaction.atomic():
            step_instance = locked_row_or_not_found(Step, 'Object not found!', id=step_id)

            if len(step_instance.operator_stop):
                raise ParseError('Edit not permitted for finished step!')

            if payload['res']:
                require_prefix_allowed(get_prefix_list(payload['acc']), step_instance.header_id.prefix)

            if step_instance.notes:
                try:
                    json_object = json.loads(step_instance.notes)
                except (TypeError, ValueError): # prompt 13 §6: `None`, a raw list or an
                                                # unparseable string are the input failures
                    raise ParseError('JSON storage error!') from None
            else:
                json_object = []

            json_object.append({'name': name, 'user_id': payload['id'], 'text': note_text})

            try:
                step_instance.notes = json.dumps(json_object)
                step_instance.save()
            except (TypeError, ValueError): # prompt 13 §6: a DB outage now surfaces as a 500,
                                            # not as a JSON error; the dumps TypeError stays 400
                raise ParseError('Error saving JSON object!') from None

        return Response(step_instance.notes,status=status.HTTP_200_OK)

class DeleteNoteView(APIView):
    def post(self, request):

        try:
            payload = check_authentication(request)
        except AUTH_ERRORS:
            return authentication_failed(request)

        # allow delete note maker and experiment sheet owner

        step_id = request.data['id']
        note_index = request.data['note_index']

        # prompt 13 §5 (commit E): as `add-note`, the whole read-modify-write runs under
        # the step row's lock; the owner fallback's Header read is a plain SELECT and
        # takes no lock, so this route can never join a lock cycle.
        with transaction.atomic():
            step_instance = locked_row_or_not_found(Step, 'Object not found!', id=step_id)

            if len(step_instance.operator_stop):
                raise ParseError('Edit not permitted for finished step!')

            if payload['res']: # C16 kept verbatim: the step's prefix, not the sheet's
                require_prefix_allowed(get_prefix_list(payload['acc']), step_instance.prefix)

            try:
                json_object = json.loads(step_instance.notes)
            except (TypeError, ValueError): # prompt 13 §6: no truthiness guard here, so
                                            # `notes=None` lands as TypeError, not AttributeError
                raise ParseError('JSON storage error!') from None

            if not len(json_object) > note_index:
                raise ParseError('Note to be deleted not found!')

            if json_object[note_index]['user_id'] == payload['id']:
                json_object.pop(note_index)
            else:
                header_id = step_instance.header_id.id

                header_instance = row_or_not_found(Header, 'Header object not found!', id=header_id)

                # only allow delete if user owns header
                if payload['tag'] != header_instance.name:
                    raise AuthenticationFailed('Not author or owner of experiment sheet!')

                json_object.pop(note_index)

            try:
                step_instance.notes = json.dumps(json_object)
                step_instance.save()
            except (TypeError, ValueError): # prompt 13 §6: as above - a DB outage is a 500 now
                raise ParseError('Error saving JSON object!') from None

        return Response(step_instance.notes,status=status.HTTP_200_OK)
