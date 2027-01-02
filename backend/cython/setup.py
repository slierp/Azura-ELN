import numpy as np
from setuptools import setup, Extension
from Cython.Distutils import build_ext

ext_modules = [
    Extension("shared.apps", ["shared/apps.py"]),
    Extension("shared.backup", ["shared/backup.py"]),
    # Prompt 14 §3.4: the timezone tables moved here from `scheduling/data.py`, which is
    # now a re-export and still compiled for the same reason.
    Extension("shared.data", ["shared/data.py"]),
    Extension("shared.models", ["shared/models.py"]),
    # Python 3.14 pin (docs/deployment.md §5.3): `shared/mp_start.py` is imported by
    # `shared/apps.py`, `shared/backup.py` and `scheduling/utils.py` - all compiled here -
    # so it gets its own Extension like every other module in this list. It is standard
    # library only, which is what keeps it importable at app-loading time.
    Extension("shared.mp_start", ["shared/mp_start.py"]),
    Extension("shared.serializers", ["shared/serializers.py"]),
    Extension("shared.services", ["shared/services.py"]),
    Extension("shared.tests", ["shared/tests.py"]),
    Extension("shared.tools", ["shared/tools.py"]),
    Extension("shared.urls", ["shared/urls.py"]),
    Extension("shared.utils", ["shared/utils.py"]),
    Extension("shared.views", ["shared/views.py"]),
    Extension("scheduling.apps", ["scheduling/apps.py"]),
    Extension("scheduling.data", ["scheduling/data.py"]),
    Extension("scheduling.models", ["scheduling/models.py"]),
    Extension("scheduling.mule", ["scheduling/mule.py"]),
    Extension("scheduling.serializers", ["scheduling/serializers.py"]),
    Extension(
        "scheduling.services",
        ["scheduling/services.py"],
        include_dirs=[np.get_include()],
        define_macros=[("NPY_NO_DEPRECATED_API", "NPY_1_7_API_VERSION")],
    ),
    Extension("scheduling.tests", ["scheduling/tests.py"]),
    Extension("scheduling.urls", ["scheduling/urls.py"]),
    Extension(
        "scheduling.utils",
        ["scheduling/utils.py"],
        include_dirs=[np.get_include()],
        define_macros=[("NPY_NO_DEPRECATED_API", "NPY_1_7_API_VERSION")],
    ),
    Extension(
        "scheduling.utils_mixin",
        ["scheduling/utils_mixin.py"],
        include_dirs=[np.get_include()],
        define_macros=[("NPY_NO_DEPRECATED_API", "NPY_1_7_API_VERSION")],
    ),
    Extension("scheduling.views", ["scheduling/views.py"]),
    Extension("runsheets.apps", ["runsheets/apps.py"]),
    # Prompt 14 §5/§6: `runsheets/utils.py` is gone. Its report half is
    # `runsheets/utilization.py`, its `GroupsWorker` half is `runsheets/group_selection.py`
    # - the one group-selection implementation the scheduler also imports.
    Extension("runsheets.group_selection", ["runsheets/group_selection.py"]),
    Extension("runsheets.integrity", ["runsheets/integrity.py"]),
    Extension("runsheets.models", ["runsheets/models.py"]),
    Extension("runsheets.serializers", ["runsheets/serializers.py"]),
    Extension("runsheets.services", ["runsheets/services.py"]),
    Extension("runsheets.tests", ["runsheets/tests.py"]),
    Extension("runsheets.urls", ["runsheets/urls.py"]),
    Extension("runsheets.utilization", ["runsheets/utilization.py"]),
    # Prompt 12 §6: runsheets/views.py became the `runsheets/views/` package. Each new
    # module needs its own Extension or a Cython deployment ships it as plain source
    # (docs/runsheets-split-plan.md §6); no test pins this list, so it is manual.
    # Prompt 13 §6 moved the step/note/data areas out of `_legacy.py`; prompt 14 took
    # `GetUtilizationData` to `views/utilization.py` and deleted `_legacy.py` with it.
    Extension("runsheets.views", ["runsheets/views/__init__.py"]),
    Extension("runsheets.views._base", ["runsheets/views/_base.py"]),
    Extension("runsheets.views.data", ["runsheets/views/data.py"]),
    Extension("runsheets.views.groups", ["runsheets/views/groups.py"]),
    Extension("runsheets.views.headers", ["runsheets/views/headers.py"]),
    Extension("runsheets.views.notes", ["runsheets/views/notes.py"]),
    Extension("runsheets.views.steps", ["runsheets/views/steps.py"]),
    Extension("runsheets.views.utilization", ["runsheets/views/utilization.py"]),
    Extension("resources.apps", ["resources/apps.py"]),
    Extension("resources.models", ["resources/models.py"]),
    Extension("resources.serializers", ["resources/serializers.py"]),
    Extension("resources.services", ["resources/services.py"]),
    Extension("resources.tests", ["resources/tests.py"]),
    Extension("resources.urls", ["resources/urls.py"]),
    Extension("resources.views", ["resources/views.py"]),
]

for ext in ext_modules:
    ext.cython_directives = {"language_level": "3"}  # all are Python-3

setup(
    cmdclass={"build_ext": build_ext},
    ext_modules=ext_modules,
)
