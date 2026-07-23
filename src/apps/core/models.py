"""Modelos abstractos compartidos por los módulos de negocio."""

import uuid

from django.db import models


class TimeStampedModel(models.Model):
    """Añade identidad inmutable y trazabilidad temporal básica."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField("creado", auto_now_add=True)
    updated_at = models.DateTimeField("actualizado", auto_now=True)

    class Meta:
        abstract = True
