"""Rutas principales de ALMA."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("cuenta/", include("django.contrib.auth.urls")),
    path("", include("apps.planning.urls")),
    path("", include("apps.responsibilities.urls")),
    path("", include("apps.evidence.urls")),
    path("", include("apps.approvals.urls")),
    path("", include("apps.indicators.urls")),
    path("", include("apps.reports.urls")),
    path("", include("apps.ai_assistant.urls")),
    path("", include("apps.core.urls")),
]
