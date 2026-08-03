from django.urls import path

from . import views

app_name = "responsibilities"

urlpatterns = [
    path("responsabilidades/", views.catalog, name="catalog"),
    path(
        "responsabilidades/<uuid:pk>/",
        views.activity_detail,
        name="activity_detail",
    ),
]
