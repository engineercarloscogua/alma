from django.urls import path

from . import views

app_name = "planning"

urlpatterns = [
    path("panel/", views.dashboard, name="dashboard"),
    path("planeacion/", views.cycle_list, name="cycle_list"),
    path("planeacion/ciclos/nuevo/", views.cycle_create, name="cycle_create"),
    path("planeacion/periodos/nuevo/", views.period_create, name="period_create"),
    path(
        "planeacion/periodos/<uuid:pk>/programar/",
        views.period_schedule,
        name="period_schedule",
    ),
    path("seguimiento/<uuid:pk>/", views.execution_detail, name="execution_detail"),
    path(
        "seguimiento/<uuid:pk>/avance/",
        views.progress_create,
        name="progress_create",
    ),
]
