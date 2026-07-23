"""Punto de entrada ASGI de ALMA."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "alma.config.settings.production")

application = get_asgi_application()
