"""The `runsheets` views package (prompt 11 §5 plan, prompt 12 §6, prompt 13 §6).

Only re-exports live here - no logic, no `django.setup()`, nothing that could surprise
`tests/test_structure.py::test_four_apps_importable_as_packages`. `runsheets/urls.py`
is never edited by the split: its twenty `from .views import X` names all resolve here
(verified by `tests/test_runsheets_contract.py::test_verb_table_is_pinned`, which reads
the classes out of the live URLconf, so a missing name is an ImportError at startup and
a wrong class is a verb-table failure).

`views/headers.py` and `views/groups.py` are prompt 12; `views/steps.py`,
`views/notes.py` and `views/data.py` are prompt 13 (verbatim moves out of `_legacy.py`);
`views/utilization.py` is prompt 14, which took the last class out of `_legacy.py` - that
module is gone.
"""

from .data import GetRunsheetData
from .groups import AddGroupView, DeleteGroupView, EditGroupsView
from .headers import (
    CreateHeaderView,
    CreateRandomHeadersView,
    DeleteHeader,
    EditHeader,
    GetHeadersView,
    ReassignHeader,
    UpdateSingleHeader,
)
from .notes import AddNoteView, DeleteNoteView
from .steps import AddStepView, CancelStartView, DeleteStep, EditStepView, MoveStepView, StartStopStepView
from .utilization import GetUtilizationData

# Every name `runsheets/urls.py` imports from this module, so the split can be checked
# without importing Django: `tests/test_runsheets_headers.py` asserts this set equals the
# names the URLconf resolves, and that each resolves to the class it named before.
__all__ = [
    "AddGroupView",
    "AddNoteView",
    "AddStepView",
    "CancelStartView",
    "CreateHeaderView",
    "CreateRandomHeadersView",
    "DeleteGroupView",
    "DeleteHeader",
    "DeleteNoteView",
    "DeleteStep",
    "EditGroupsView",
    "EditHeader",
    "EditStepView",
    "GetHeadersView",
    "GetRunsheetData",
    "GetUtilizationData",
    "MoveStepView",
    "ReassignHeader",
    "StartStopStepView",
    "UpdateSingleHeader",
]
