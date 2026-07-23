from django.http import JsonResponse
from django.views import View
from django.views.generic import TemplateView

from alma import __version__


class HomeView(TemplateView):
    template_name = "core/home.html"


class HealthView(View):
    """Comprobación liviana para monitoreo de disponibilidad."""

    def get(self, request, *args, **kwargs):
        return JsonResponse(
            {
                "status": "ok",
                "service": "alma",
                "version": __version__,
            }
        )
