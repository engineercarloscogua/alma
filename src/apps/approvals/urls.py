from django.urls import path

from . import views

app_name = "approvals"

urlpatterns = [
    path(
        "seguimiento/<uuid:pk>/accion/<str:action>/",
        views.execution_action,
        name="execution_action",
    )
]
