"""Punto de entrada WSGI de ALMA."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "alma.config.settings.production")

application = get_wsgi_application()
