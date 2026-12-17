"""backend URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/3.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

# from django.contrib import admin
from django.urls import path, include

from backend.health import healthz

urlpatterns = [
    # path('admin/', admin.site.urls),
    # ADDITIVE in Phase 7 (prompts/19 §4). Mounted at the root, deliberately NOT under
    # api/: /api/ is the frozen contract and must not be edited to add infrastructure.
    # See backend/health.py for why this is read-only and what it does not leak.
    path("healthz", healthz, name="healthz"),
    path("api/", include("shared.urls")),
    path("api/", include("runsheets.urls")),
    path("api/", include("resources.urls")),
    path("api/", include("scheduling.urls")),
]
