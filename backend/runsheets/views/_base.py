"""Shared base for the `runsheets` view package (prompt 12 §6; plan §3 of
`docs/runsheets-split-plan.md`).

Everything here is used by more than one area of the split, so a per-file copy would
invite the drift that already produced F16 (two bodies for one refusal) and F10 (one
helper, two apps, only one of them hardened). `HeaderMixin` and `CLEANHTML` moved here
verbatim from `runsheets/views.py:24,45-49`; prompt 13 §6 then took the step-side
callers over, guard for guard.
"""

import re
from datetime import datetime, UTC

import jwt
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Max
from rest_framework.exceptions import (APIException, AuthenticationFailed, NotFound,
                                       ParseError)

from ..enums import HeaderState
from ..models import Header

# Strips HTML tags before storing; `EditHeader` (description) and `AddNoteView`
# (note text) are the two users, and both are contract-pinned (docs/api/runsheets.md §3).
CLEANHTML = re.compile('<.*?>')

# ------------------------------------------------------------------------------------
# Prompt 12 §6: the bare `except:` families, narrowed. Same vocabulary as
# `resources/views.py` (prompt 10 §5), so the two apps now agree on what a guard can
# actually produce - a database outage is no longer reported as "log in again", and a
# typo inside a handler is no longer reported as "object not found". The narrowing was
# chosen so that **no status code changes for any input**: see the per-site notes.
# ------------------------------------------------------------------------------------

# `check_authentication` re-raises with a bare `raise`, so a session with no cookie
# reaches the view as `RuntimeError('No active exception to re-raise')` and an expired or
# undecodable token as a `jwt.PyJWTError` subclass. That is the whole set; the hand-built
# 401 of `authentication_failed()` stays byte-for-byte the answer for all of them
# (docs/api/runsheets.md §1). A DB connection failure now propagates as a 500.
AUTH_ERRORS = (jwt.PyJWTError, RuntimeError)

# An id lookup: only "this value cannot name a row" becomes the route's pinned 404.
# `DoesNotExist` is that, and so are the `ValidationError`/`ValueError`/`TypeError` Django
# raises when the value is not even a valid pk - the empty dict a bodyless request leaves
# behind, or `"A"` against a UUID column (docs/api/runsheets.md §3.6, §3.7).
LOOKUP_ERRORS = (ValidationError, ValueError, TypeError)


def row_or_not_found(model, message, **lookups):
    """Fetch the one row the request names, or answer the route's own 404 wording."""
    try:
        return model.objects.get(**lookups)
    except model.DoesNotExist:
        raise NotFound(message) from None
    except LOOKUP_ERRORS:
        raise NotFound(message) from None


def locked_row_or_not_found(model, message, **lookups):
    """Fetch the one row the request names **under a row lock**, with `row_or_not_found`'s
    404 wording (prompt 13 §4/§5, commit E).

    The caller must already be inside `transaction.atomic()` - PostgreSQL cannot hold a
    row lock outside one, and Django raises rather than pretending. The lock is held
    until the enclosing transaction commits, so the row cannot be committed over
    between this read and the write that follows; that is the whole fix, and no status
    code moves for any input.

    Lock order is a global rule of the app, stated here because this is where the
    writers meet: **Header first, then Step**. `add-step`, `delete-step`, `move-step`,
    `edit-step`, `startstop-step` and `delete-group` take the header lock
    (`runsheets.integrity.lock_header`) before any step-row lock; the note routes and
    `cancelstart-step` lock step rows only and never ask for a header lock, so they
    cannot join a cycle. Two writers in opposite orders deadlock, and PostgreSQL
    resolves it by killing one - a 500 that looks random.
    """
    try:
        return model.objects.select_for_update().get(**lookups)
    except model.DoesNotExist:
        raise NotFound(message) from None
    except LOOKUP_ERRORS:
        raise NotFound(message) from None


def require_sheet_owner(payload, header_instance):
    """The layout guard chain, guard 1: the sheet's `name` is the owner's tag."""
    if payload['tag'] != header_instance.name:
        raise AuthenticationFailed('Not owner of experiment sheet!')


def require_draft(header_instance):
    """Guard 2: the layout is frozen the moment the sheet leaves `DRAFT` (§2)."""
    if header_instance.state != HeaderState.DRAFT:
        raise ParseError('Experiment sheet is not in draft mode!')


def require_prefix_allowed(prefix_list, prefix):
    """Guard 3: `prefix_list` is `None` for an unrestricted session.

    The caller decides **which** prefix is checked, and today that choice is not
    consistent across the app: the layout routes check the sheet's, the step-side routes
    check the step's (defect **C16**, `docs/api/runsheets.md` §11). Prompt 13 §6 moved
    those callers here and kept each one's choice verbatim; this module only refuses to
    keep the choice implicit.
    """
    if prefix_list is not None and prefix not in prefix_list:
        raise AuthenticationFailed('Access denied because of experiment sheet prefix!')


# ------------------------------------------------------------------------------------
# Prompt 12 §1: allocating `Header.code`. The column is `unique=True` and every writer
# picked `max(code) + 1`, so two concurrent creates raced and the loser took an
# `IntegrityError` straight through the view: **HTTP 500** for an ordinary double-click,
# indistinguishable from a real failure. Measured in
# `tests/test_runsheets_headers.py::test_two_creates_in_two_threads_race_for_one_code`.
#
# Strategy: **retry inside a fresh transaction**, not `select_for_update`. There is no
# row to lock - a `MAX(code)` read locks nothing, and `SELECT ... FOR UPDATE` over the
# whole table serialises every create in the system to stop a race that resolves in one
# round-trip anyway, without even closing the gap while the table is empty. A retry keeps
# creates concurrent and costs nothing when uncontended.
#
# Consequences, stated rather than assumed:
#   * Codes are still not gap-free across a delete of the highest sheet: `max + 1` reuses
#     it, exactly as before. A Postgres sequence would not reuse it, but it would also
#     burn numbers on every rolled-back create, and `code` is what the user types to open
#     a sheet - contiguity is the measured behaviour (docs/api/runsheets.md §3.1).
#   * Exhaustion is the column's ceiling, `HEADER_CODE_MAX`. A write past it fails
#     serializer validation (`IntegerField.max_value`) and answers 500 with the validation
#     errors - reported in §9, not silently redesigned.
# ------------------------------------------------------------------------------------

HEADER_CODE_ATTEMPTS = 5

#: `PositiveIntegerField`: the largest code the schema can hold.
HEADER_CODE_MAX = 2147483647


def next_header_code():
    """The code a new sheet gets: `max(code) + 1`, or 1 when no sheet exists.

    Read inside the caller's transaction, so a batch that has already inserted rows there
    continues from its own maximum rather than the last committed one.
    """
    max_code = Header.objects.aggregate(Max('code'))['code__max']

    return 1 if max_code is None else max_code + 1


def _is_code_collision(error):
    """Did this `IntegrityError` come from the `code` race, or from something real?

    psycopg exposes the violated constraint, so the retry is aimed at
    `runsheets_header_code_key` alone: a duplicate primary key or a broken foreign key in
    a copy still surfaces instead of being retried five times into a misleading message.
    When the driver reports no constraint name the race is by far the likelier cause, so
    it is treated as one.
    """
    cause = getattr(error, '__cause__', None)
    constraint = getattr(cause, 'constraint', None)

    if constraint is None:
        return True

    return 'code' in constraint


def create_header_atomically(write):
    """Run `write()` in its own transaction, retrying only a `code` collision.

    `write()` allocates its own code through `next_header_code()`, so a retry starts from
    the current maximum instead of the number it just lost. Because everything one request
    writes - sheet, copied groups, copied steps - lives in one transaction, a failure
    part-way through a copy leaves no orphaned sheet: the C3 defect class, closed for this
    app's largest writer.
    """
    for _ in range(HEADER_CODE_ATTEMPTS):
        try:
            with transaction.atomic():
                return write()
        except IntegrityError as error:
            if not _is_code_collision(error):
                raise

            continue

    raise APIException('Experiment sheet code is in use, please retry!')


class HeaderMixin:

    def update(self,header_instance): # save to update 'last update'; do not use serializer as there is no new data
        header_instance.last_update = datetime.now(UTC).astimezone().isoformat()
        header_instance.save()
