from django.urls import path

from . import views

app_name = "reports"

urlpatterns = [
    path("informes/", views.dashboard, name="dashboard"),
    path("informes/generar/", views.generate, name="generate"),
    path("informes/<uuid:pk>/", views.detail, name="detail"),
    path("informes/<uuid:pk>/auditoria/", views.audit, name="audit"),
    path("informes/<uuid:pk>/exportar.xlsx", views.export_xlsx, name="export_xlsx"),
    path("informes/ciclos/<uuid:pk>/ultimo/", views.latest_for_cycle, name="latest_for_cycle"),
]
