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
    start_date = models.DateField("fecha inicial", null=True, blank=True)
    end_date = models.DateField("fecha final", null=True, blank=True)
    status = models.CharField("estado", max_length=12, choices=Status.choices, default=Status.DRAFT)
    cloned_from = models.ForeignKey(
        "self",
        verbose_name="ciclo de origen",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="cloned_cycles",
    )
    activated_at = models.DateTimeField("activado el", null=True, blank=True)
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
        if self.status in (self.Status.ACTIVE, self.Status.CLOSED):
            if not self.start_date:
                errors["start_date"] = "Un ciclo activo o cerrado requiere fecha inicial."
            if not self.end_date:
                errors["end_date"] = "Un ciclo activo o cerrado requiere fecha final."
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
        DRAFT = "DRAFT", "Borrador"
        OPEN = "OPEN", "Abierto"
        CLOSED = "CLOSED", "Cerrado"

    cycle = models.ForeignKey(ManagementCycle, on_delete=models.PROTECT, related_name="periods")
    period_type = models.CharField("tipo", max_length=12, choices=PeriodType.choices)
    sequence = models.PositiveSmallIntegerField("número de periodo", default=1)
    name = models.CharField("nombre", max_length=160)
    start_date = models.DateField("fecha inicial", null=True, blank=True)
    end_date = models.DateField("fecha final", null=True, blank=True)
    due_date = models.DateField("fecha límite", null=True, blank=True)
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
        if (
            self.cycle_id
            and self.cycle.start_date
            and self.cycle.end_date
            and self.start_date
            and self.end_date
        ):
            if self.start_date < self.cycle.start_date or self.end_date > self.cycle.end_date:
                errors["end_date"] = "El periodo debe estar dentro del ciclo."
        if self.status in (self.Status.OPEN, self.Status.CLOSED):
            if not self.start_date:
                errors["start_date"] = "Un periodo abierto o cerrado requiere fecha inicial."
            if not self.end_date:
                errors["end_date"] = "Un periodo abierto o cerrado requiere fecha final."
            if not self.due_date:
                errors["due_date"] = "Un periodo abierto o cerrado requiere fecha límite."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.cycle.year} · {self.name}"


class AnnualActivityPlan(TimeStampedModel):
    class InclusionStatus(models.TextChoices):
        INCLUDED = "INCLUDED", "Incluida"
        EXCLUDED = "EXCLUDED", "No aplica en la vigencia"

    class ExecutionFrequency(models.TextChoices):
        MONTHLY = "MONTHLY", "Mensual"
        QUARTERLY = "QUARTERLY", "Trimestral"
        SEMIANNUAL = "SEMIANNUAL", "Semestral"
        ANNUAL = "ANNUAL", "Anual"
        ONCE = "ONCE", "Una sola ejecución"
        CONTINUOUS = "CONTINUOUS", "Continua"
        ON_DEMAND = "ON_DEMAND", "Por demanda"
        CUSTOM = "CUSTOM", "Personalizada"

    class MonitoringFrequency(models.TextChoices):
        MONTHLY = "MONTHLY", "Mensual"
        QUARTERLY = "QUARTERLY", "Trimestral"
        SEMIANNUAL = "SEMIANNUAL", "Semestral"
        ANNUAL = "ANNUAL", "Anual"
        MILESTONE = "MILESTONE", "Por hito"
        ON_DEMAND = "ON_DEMAND", "Por demanda"
        CUSTOM = "CUSTOM", "Personalizada"

    cycle = models.ForeignKey(
        ManagementCycle,
        verbose_name="ciclo",
        on_delete=models.PROTECT,
        related_name="activity_plans",
    )
    activity = models.ForeignKey(
        ResponsibilityActivity,
        verbose_name="actividad",
        on_delete=models.PROTECT,
        related_name="annual_plans",
    )
    responsible_actor = models.ForeignKey(
        Actor,
        verbose_name="responsable",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="annual_activity_plans",
    )
    inclusion_status = models.CharField(
        "aplicabilidad",
        max_length=12,
        choices=InclusionStatus.choices,
        default=InclusionStatus.INCLUDED,
    )
    execution_frequency = models.CharField(
        "frecuencia de ejecución",
        max_length=16,
        choices=ExecutionFrequency.choices,
        default=ExecutionFrequency.ANNUAL,
    )
    monitoring_frequency = models.CharField(
        "frecuencia de seguimiento",
        max_length=16,
        choices=MonitoringFrequency.choices,
        default=MonitoringFrequency.ANNUAL,
    )
    planned_start_date = models.DateField("inicio planeado", null=True, blank=True)
    planned_end_date = models.DateField("fin planeado", null=True, blank=True)
    target_date = models.DateField("fecha objetivo", null=True, blank=True)
    source_plan = models.ForeignKey(
        "self",
        verbose_name="plan de origen",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="cloned_plans",
    )
    change_reason = models.TextField("motivo de configuración", blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="creado por",
        on_delete=models.PROTECT,
        related_name="annual_activity_plans_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="actualizado por",
        on_delete=models.PROTECT,
        related_name="annual_activity_plans_updated",
    )

    class Meta:
        ordering = ("activity__code",)
        constraints = [
            models.UniqueConstraint(
                fields=("cycle", "activity"),
                name="unique_annual_activity_plan",
            ),
            models.CheckConstraint(
                condition=(
                    Q(planned_start_date__isnull=True)
                    | Q(planned_end_date__isnull=True)
                    | Q(planned_start_date__lte=models.F("planned_end_date"))
                ),
                name="annual_plan_dates_ordered",
            ),
            models.CheckConstraint(
                condition=(
                    Q(planned_end_date__isnull=True)
                    | Q(target_date__isnull=True)
                    | Q(planned_end_date__lte=models.F("target_date"))
                ),
                name="annual_plan_target_after_end",
            ),
        ]
        indexes = [
            models.Index(fields=("cycle", "inclusion_status")),
            models.Index(fields=("responsible_actor", "cycle")),
        ]
        verbose_name = "actividad del plan anual"
        verbose_name_plural = "actividades del plan anual"

    def clean(self):
        errors = {}
        if (
            self.planned_start_date
            and self.planned_end_date
            and self.planned_start_date > self.planned_end_date
        ):
            errors["planned_end_date"] = "El fin planeado debe ser posterior al inicio."
        if self.planned_end_date and self.target_date and self.target_date < self.planned_end_date:
            errors["target_date"] = "La fecha objetivo no puede anteceder al fin planeado."
        if self.cycle_id and self.cycle.start_date and self.cycle.end_date:
            for field_name in ("planned_start_date", "planned_end_date", "target_date"):
                value = getattr(self, field_name)
                if value and not self.cycle.start_date <= value <= self.cycle.end_date:
                    errors[field_name] = "La fecha debe pertenecer a la vigencia del ciclo."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.cycle.year} · {self.activity.code}"


class AnnualPlanChange(TimeStampedModel):
    class Action(models.TextChoices):
        CREATED = "CREATED", "Creada"
        CLONED = "CLONED", "Clonada"
        UPDATED = "UPDATED", "Actualizada"
        REASSIGNED = "REASSIGNED", "Reasignada"
        INCLUDED = "INCLUDED", "Incluida"
        EXCLUDED = "EXCLUDED", "Excluida"

    plan_item = models.ForeignKey(
        AnnualActivityPlan,
        verbose_name="actividad planeada",
        on_delete=models.PROTECT,
        related_name="changes",
    )
    action = models.CharField("acción", max_length=12, choices=Action.choices)
    before_snapshot = models.JSONField("antes", default=dict, blank=True)
    after_snapshot = models.JSONField("después", default=dict)
    reason = models.TextField("motivo")
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="realizado por",
        on_delete=models.PROTECT,
        related_name="annual_plan_changes",
    )

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("plan_item", "-created_at"))]
        verbose_name = "cambio del plan anual"
        verbose_name_plural = "cambios del plan anual"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Los cambios del plan anual son inmutables.")
        super().save(*args, **kwargs)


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
    plan_item = models.ForeignKey(
        AnnualActivityPlan,
        verbose_name="actividad del plan anual",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="executions",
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
            models.UniqueConstraint(
                fields=("plan_item", "period"),
                condition=Q(plan_item__isnull=False),
                name="unique_annual_plan_execution_per_period",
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

    def clean(self):
        errors = {}
        if self.plan_item_id:
            if self.activity_id != self.plan_item.activity_id:
                errors["activity"] = "La actividad debe coincidir con el plan anual."
            if self.period_id and self.period.cycle_id != self.plan_item.cycle_id:
                errors["period"] = "El periodo debe pertenecer al ciclo del plan anual."
        if errors:
            raise ValidationError(errors)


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
