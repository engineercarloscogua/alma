from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel
from apps.organization.models import Actor
from apps.responsibilities.models import ResponsibilityActivity


class ManagementCycle(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Borrador"
        ACTIVE = "ACTIVE", "Activo"
        CLOSED = "CLOSED", "Cerrado"

    year = models.PositiveSmallIntegerField("año", unique=True)
    name = models.CharField("nombre", max_length=160)
    start_date = models.DateField("fecha inicial")
    end_date = models.DateField("fecha final")
    status = models.CharField("estado", max_length=12, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="creado por",
        on_delete=models.PROTECT,
        related_name="management_cycles_created",
    )

    class Meta:
        ordering = ("-year",)
        verbose_name = "ciclo de gestión"
        verbose_name_plural = "ciclos de gestión"

    def clean(self):
        errors = {}
        if self.start_date and self.end_date and self.start_date > self.end_date:
            errors["end_date"] = "La fecha final debe ser posterior a la inicial."
        if self.start_date and self.start_date.year != self.year:
            errors["start_date"] = "La fecha inicial debe corresponder al año."
        if self.end_date and self.end_date.year != self.year:
            errors["end_date"] = "La fecha final debe corresponder al año."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.name


class ReportingPeriod(TimeStampedModel):
    class PeriodType(models.TextChoices):
        MONTHLY = "MONTHLY", "Mensual"
        QUARTERLY = "QUARTERLY", "Trimestral"
        SEMIANNUAL = "SEMIANNUAL", "Semestral"
        ANNUAL = "ANNUAL", "Anual"
        CUSTOM = "CUSTOM", "Personalizado"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Abierto"
        CLOSED = "CLOSED", "Cerrado"

    cycle = models.ForeignKey(ManagementCycle, on_delete=models.PROTECT, related_name="periods")
    period_type = models.CharField("tipo", max_length=12, choices=PeriodType.choices)
    sequence = models.PositiveSmallIntegerField("número de periodo", default=1)
    name = models.CharField("nombre", max_length=160)
    start_date = models.DateField("fecha inicial")
    end_date = models.DateField("fecha final")
    due_date = models.DateField("fecha límite")
    status = models.CharField("estado", max_length=8, choices=Status.choices, default=Status.OPEN)

    class Meta:
        ordering = ("cycle__year", "start_date", "sequence")
        constraints = [
            models.UniqueConstraint(
                fields=("cycle", "period_type", "sequence"),
                name="unique_reporting_period_sequence",
            )
        ]
        verbose_name = "periodo de reporte"
        verbose_name_plural = "periodos de reporte"

    def clean(self):
        errors = {}
        if self.start_date and self.end_date and self.start_date > self.end_date:
            errors["end_date"] = "La fecha final debe ser posterior a la inicial."
        if self.end_date and self.due_date and self.due_date < self.end_date:
            errors["due_date"] = "La fecha límite no puede anteceder al cierre."
        if self.cycle_id and self.start_date and self.end_date:
            if self.start_date < self.cycle.start_date or self.end_date > self.cycle.end_date:
                errors["end_date"] = "El periodo debe estar dentro del ciclo."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.cycle.year} · {self.name}"


class ActivityExecution(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Borrador"
        SUBMITTED = "SUBMITTED", "En revisión"
        APPROVED = "APPROVED", "Aprobado"
        RETURNED = "RETURNED", "Devuelto"
        REJECTED = "REJECTED", "Rechazado"
        CLOSED = "CLOSED", "Cerrado"

    activity = models.ForeignKey(
        ResponsibilityActivity, on_delete=models.PROTECT, related_name="executions"
    )
    period = models.ForeignKey(ReportingPeriod, on_delete=models.PROTECT, related_name="executions")
    responsible_actor = models.ForeignKey(
        Actor, on_delete=models.PROTECT, related_name="activity_executions"
    )
    status = models.CharField("estado", max_length=12, choices=Status.choices, default=Status.DRAFT)
    progress_percentage = models.DecimalField(
        "avance vigente", max_digits=5, decimal_places=2, default=Decimal("0.00")
    )
    submitted_at = models.DateTimeField("enviado el", null=True, blank=True)
    reviewed_at = models.DateTimeField("revisado el", null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="activity_executions_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="activity_executions_updated",
    )

    class Meta:
        ordering = ("period__due_date", "activity__code")
        constraints = [
            models.UniqueConstraint(
                fields=("activity", "period", "responsible_actor"),
                name="unique_activity_execution_per_responsible",
            ),
            models.CheckConstraint(
                condition=Q(progress_percentage__gte=0) & Q(progress_percentage__lte=100),
                name="execution_progress_between_0_and_100",
            ),
        ]
        indexes = [
            models.Index(fields=("status", "period")),
            models.Index(fields=("responsible_actor", "status")),
        ]
        verbose_name = "seguimiento de actividad"
        verbose_name_plural = "seguimientos de actividades"

    def __str__(self):
        return f"{self.activity.code} · {self.period.name}"


class ProgressReport(TimeStampedModel):
    execution = models.ForeignKey(
        ActivityExecution, on_delete=models.PROTECT, related_name="progress_reports"
    )
    version = models.PositiveIntegerField("versión")
    progress_percentage = models.DecimalField(
        "porcentaje de avance", max_digits=5, decimal_places=2
    )
    summary = models.TextField("resultado o avance")
    risks = models.TextField("riesgos o bloqueos", blank=True)
    next_steps = models.TextField("próximos pasos", blank=True)
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="progress_reports",
    )

    class Meta:
        ordering = ("-version",)
        constraints = [
            models.UniqueConstraint(
                fields=("execution", "version"),
                name="unique_progress_report_version",
            ),
            models.CheckConstraint(
                condition=Q(progress_percentage__gte=0) & Q(progress_percentage__lte=100),
                name="report_progress_between_0_and_100",
            ),
        ]
        verbose_name = "reporte de avance"
        verbose_name_plural = "reportes de avance"

    def __str__(self):
        return f"{self.execution} · v{self.version}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Los reportes de avance son inmutables.")
        super().save(*args, **kwargs)
