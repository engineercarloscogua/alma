from django.urls import path

from . import views

app_name = "indicators"

urlpatterns = [
    path("indicadores/", views.dashboard, name="dashboard"),
    path("indicadores/<uuid:pk>/", views.indicator_detail, name="detail"),
    path(
        "indicadores/<uuid:pk>/medir/",
        views.measurement_create,
        name="measurement_create",
    ),
    path(
        "mediciones/<uuid:pk>/accion/<str:action>/",
        views.measurement_action,
        name="measurement_action",
    ),
    path(
        "indicadores/ciclos/<uuid:pk>/calcular/",
        views.calculate_cycle,
        name="calculate_cycle",
    ),
]
