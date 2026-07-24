from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import TimeStampedModel
from apps.planning.models import ActivityExecution


class WorkflowEvent(TimeStampedModel):
    class Action(models.TextChoices):
        DRAFT_SAVED = "DRAFT_SAVED", "Avance guardado"
        EVIDENCE_ADDED = "EVIDENCE_ADDED", "Evidencia agregada"
        SUBMITTED = "SUBMITTED", "Enviado a revisión"
        APPROVED = "APPROVED", "Aprobado"
        RETURNED = "RETURNED", "Devuelto para ajuste"
        REJECTED = "REJECTED", "Rechazado"
        CLOSED = "CLOSED", "Cerrado"

    execution = models.ForeignKey(
        ActivityExecution, on_delete=models.PROTECT, related_name="workflow_events"
    )
    action = models.CharField("acción", max_length=24, choices=Action.choices)
    from_status = models.CharField("estado anterior", max_length=12)
    to_status = models.CharField("estado nuevo", max_length=12)
    comment = models.TextField("comentario", blank=True)
    acted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="workflow_events",
    )
    report_version = models.PositiveIntegerField("versión de avance", null=True, blank=True)
    evidence_count = models.PositiveIntegerField("evidencias", default=0)
    metadata = models.JSONField("metadatos", default=dict, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("execution", "-created_at"))]
        verbose_name = "evento de flujo"
        verbose_name_plural = "eventos de flujo"

    def __str__(self):
        return f"{self.execution} · {self.get_action_display()}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Los eventos de flujo son inmutables.")
        super().save(*args, **kwargs)
