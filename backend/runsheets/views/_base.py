"""Shared base for the `runsheets` view package (prompt 12 §6; plan §3 of
`docs/runsheets-split-plan.md`).

Everything here is used by more than one area of the split, so a per-file copy would
invite the drift that already produced F16 (two bodies for one refusal) and F10 (one
helper, two apps, only one of them hardened). `HeaderMixin` and `CLEANHTML` moved here
verbatim from `runsheets/views.py:24,45-49`; prompt 13 adds the step-side guards to this
module as it takes them over.
"""

import re
from datetime import datetime, timezone

# Strips HTML tags before storing; `EditHeader` (description) and `AddNoteView`
# (note text) are the two users, and both are contract-pinned (docs/api/runsheets.md §3).
CLEANHTML = re.compile('<.*?>')


class HeaderMixin(object):

    def update(self,header_instance): # save to update 'last update'; do not use serializer as there is no new data
        header_instance.last_update = datetime.now(timezone.utc).astimezone().isoformat()
        header_instance.save()
