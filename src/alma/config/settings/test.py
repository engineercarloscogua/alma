"""Configuración rápida y aislada para pruebas automatizadas."""

from .base import *  # noqa: F403

DEBUG = False
SECRET_KEY = "clave-exclusiva-para-pruebas-automatizadas"
ALLOWED_HOSTS = ["testserver"]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.InMemoryStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}
ALMA_LLM_PROVIDER = "mock"
ALMA_LLM_API_KEY = ""
