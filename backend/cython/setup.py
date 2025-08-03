import numpy as np
import os
from setuptools import setup, Extension
from Cython.Distutils import build_ext

ext_modules=[
    Extension("shared.apps", ["shared/apps.py"]),
    Extension("shared.assistant", ["shared/assistant.py"]),
    Extension("shared.models", ["shared/models.py"]),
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
    Extension("scheduling.services", ["scheduling/services.py"],include_dirs=[np.get_include()],define_macros=[("NPY_NO_DEPRECATED_API", "NPY_1_7_API_VERSION")]),
    Extension("scheduling.tests", ["scheduling/tests.py"]),
    Extension("scheduling.urls", ["scheduling/urls.py"]),
    Extension("scheduling.utils", ["scheduling/utils.py"],include_dirs=[np.get_include()],define_macros=[("NPY_NO_DEPRECATED_API", "NPY_1_7_API_VERSION")]),
    Extension("scheduling.utils_mixin", ["scheduling/utils_mixin.py"],include_dirs=[np.get_include()],define_macros=[("NPY_NO_DEPRECATED_API", "NPY_1_7_API_VERSION")]),
    Extension("scheduling.views", ["scheduling/views.py"]),
    Extension("runsheets.apps", ["runsheets/apps.py"]),
    Extension("runsheets.assistant", ["runsheets/assistant.py"]),
    Extension("runsheets.models", ["runsheets/models.py"]),
    Extension("runsheets.serializers", ["runsheets/serializers.py"]),
    Extension("runsheets.services", ["runsheets/services.py"]),
    Extension("runsheets.tests", ["runsheets/tests.py"]),
    Extension("runsheets.urls", ["runsheets/urls.py"]),  
    Extension("runsheets.utils", ["runsheets/utils.py"]),
    Extension("runsheets.views", ["runsheets/views.py"]),
    Extension("resources.apps", ["resources/apps.py"]),
    Extension("resources.assistant", ["resources/assistant.py"]),
    Extension("resources.models", ["resources/models.py"]),
    Extension("resources.serializers", ["resources/serializers.py"]),
    Extension("resources.services", ["resources/services.py"]),
    Extension("resources.tests", ["resources/tests.py"]),
    Extension("resources.urls", ["resources/urls.py"]),
    Extension("resources.views", ["resources/views.py"]), 
]

for ext in ext_modules:
    ext.cython_directives = {'language_level': "3"} #all are Python-3

setup(
    cmdclass = {'build_ext': build_ext},
    ext_modules = ext_modules,
)
