from django.urls import path

from . import views

app_name = "ai_assistant"

urlpatterns = [
    path("asistente/", views.dashboard, name="dashboard"),
    path("asistente/corpus/", views.corpus, name="corpus"),
    path("asistente/consultas/<uuid:pk>/", views.detail, name="detail"),
    path("asistente/consultas/<uuid:pk>/evaluar/", views.feedback, name="feedback"),
]
