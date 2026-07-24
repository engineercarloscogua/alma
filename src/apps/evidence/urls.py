from django.urls import path

from . import views

app_name = "evidence"

urlpatterns = [
    path(
        "seguimiento/<uuid:execution_pk>/evidencias/nueva/",
        views.evidence_create,
        name="create",
    ),
    path(
        "evidencias/<uuid:pk>/version/",
        views.evidence_version_create,
        name="version_create",
    ),
    path(
        "evidencias/versiones/<uuid:pk>/descargar/",
        views.evidence_download,
        name="download",
    ),
]
