from django.urls import path

from . import views

app_name = "planning"

urlpatterns = [
    path("panel/", views.dashboard, name="dashboard"),
    path("planeacion/", views.cycle_list, name="cycle_list"),
    path("planeacion/ciclos/nuevo/", views.cycle_create, name="cycle_create"),
    path(
        "planeacion/ciclos/<uuid:pk>/editar/",
        views.cycle_update,
        name="cycle_update",
    ),
    path(
        "planeacion/ciclos/<uuid:pk>/clonar/",
        views.cycle_clone,
        name="cycle_clone",
    ),
    path(
        "planeacion/ciclos/<uuid:pk>/plan/",
        views.annual_plan_detail,
        name="annual_plan_detail",
    ),
    path(
        "planeacion/ciclos/<uuid:pk>/activar/",
        views.cycle_activate,
        name="cycle_activate",
    ),
    path(
        "planeacion/ciclos/<uuid:cycle_pk>/plan/actividad/nueva/",
        views.plan_activity_create,
        name="plan_activity_create",
    ),
    path("planeacion/periodos/nuevo/", views.period_create, name="period_create"),
    path(
        "planeacion/periodos/<uuid:pk>/editar/",
        views.period_update,
        name="period_update",
    ),
    path(
        "planeacion/periodos/<uuid:pk>/programar/",
        views.period_schedule,
        name="period_schedule",
    ),
    path(
        "planeacion/plan/actividades/<uuid:pk>/editar/",
        views.plan_item_update,
        name="plan_item_update",
    ),
    path(
        "planeacion/plan/actividades/<uuid:pk>/aplicabilidad/",
        views.plan_item_inclusion,
        name="plan_item_inclusion",
    ),
    path(
        "planeacion/plan/actividades/<uuid:pk>/reasignar/",
        views.plan_item_reassign,
        name="plan_item_reassign",
    ),
    path(
        "planeacion/plan/actividades/<uuid:pk>/historial/",
        views.plan_item_history,
        name="plan_item_history",
    ),
    path(
        "planeacion/plan/actividades/<uuid:pk>/vista-entrega/",
        views.plan_item_submission_preview,
        name="plan_item_submission_preview",
    ),
    path("seguimiento/<uuid:pk>/", views.execution_detail, name="execution_detail"),
    path(
        "seguimiento/<uuid:pk>/avance/",
        views.progress_create,
        name="progress_create",
    ),
]
