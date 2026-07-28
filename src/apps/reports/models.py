from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel
from apps.indicators.models import GeneralResultSnapshot
from apps.organization.models import Actor
from apps.planning.models import ManagementCycle, ReportingPeriod


class PeriodicReportSnapshot(TimeStampedModel):
    class Scope(models.TextChoices):
        ORGANIZATION = "ORGANIZATION", "Oficina de Talento Humano"
        PERSONAL = "PERSONAL", "Persona responsable"

    cycle = models.ForeignKey(
        ManagementCycle,
        verbose_name="ciclo",
        on_delete=models.PROTECT,
        related_name="periodic_reports",
    )
    period = models.ForeignKey(
        ReportingPeriod,
        verbose_name="periodo",
        on_delete=models.PROTECT,
        related_name="report_snapshots",
    )
    report_type = models.CharField(
        "tipo de informe",
        max_length=12,
        choices=ReportingPeriod.PeriodType.choices,
    )
    scope = models.CharField("alcance", max_length=16, choices=Scope.choices)
    subject_actor = models.ForeignKey(
        Actor,
        verbose_name="persona",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="periodic_reports",
    )
    cutoff_date = models.DateField("fecha de corte")
    version = models.PositiveIntegerField("versión")
    format_version = models.PositiveIntegerField("versión de formato", default=2)
    coverage = models.DecimalField("cobertura", max_digits=12, decimal_places=10)
    excluded_total = models.PositiveIntegerField("datos excluidos", default=0)
    activity_total = models.PositiveIntegerField("actividades", default=0)
    indicator_total = models.PositiveIntegerField("indicadores", default=0)
    general_result_snapshot = models.ForeignKey(
        GeneralResultSnapshot,
        verbose_name="resultado general",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="periodic_reports",
    )
    payload = models.JSONField("instantánea del informe")
    payload_sha256 = models.CharField("huella SHA-256", max_length=64)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="generado por",
        on_delete=models.PROTECT,
        related_name="periodic_reports_created",
    )

    class Meta:
        ordering = ("-cycle__year", "-cutoff_date", "-created_at")
        constraints = [
            models.UniqueConstraint(
                fields=("cycle", "period", "scope", "version"),
                condition=Q(subject_actor__isnull=True),
                name="unique_org_periodic_report_version",
            ),
            models.UniqueConstraint(
                fields=("cycle", "period", "scope", "subject_actor", "version"),
                condition=Q(subject_actor__isnull=False),
                name="unique_person_periodic_report_version",
            ),
            models.CheckConstraint(
                condition=Q(coverage__gte=0) & Q(coverage__lte=1),
                name="periodic_report_coverage_valid",
            ),
        ]
        indexes = [
            models.Index(fields=("cycle", "report_type", "cutoff_date")),
            models.Index(fields=("subject_actor", "cycle")),
        ]
        verbose_name = "informe periódico"
        verbose_name_plural = "informes periódicos"

    def clean(self):
        errors = {}
        if self.period_id and self.cycle_id and self.period.cycle_id != self.cycle_id:
            errors["period"] = "El periodo no corresponde al ciclo."
        if self.period_id and self.report_type != self.period.period_type:
            errors["report_type"] = "El tipo debe coincidir con el periodo."
        if self.report_type == ReportingPeriod.PeriodType.CUSTOM:
            errors["report_type"] = "La fase 5 solo admite cortes estándar."
        if self.scope == self.Scope.PERSONAL and self.subject_actor_id is None:
            errors["subject_actor"] = "Seleccione la persona del informe."
        if self.scope == self.Scope.ORGANIZATION and self.subject_actor_id is not None:
            errors["subject_actor"] = "Un informe de oficina no lleva una persona única."
        if self.period_id and self.cutoff_date:
            if self.cutoff_date < self.period.start_date:
                errors["cutoff_date"] = "La fecha de corte no puede anteceder al periodo."
            if self.cutoff_date > self.period.cycle.end_date:
                errors["cutoff_date"] = "La fecha de corte debe pertenecer a la vigencia."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Los informes generados son inmutables.")
        super().save(*args, **kwargs)

    @property
    def coverage_percent(self):
        return self.coverage * 100

    def __str__(self):
        return (
            f"{self.period} · {self.get_scope_display()} · "
            f"v{self.version} · corte {self.cutoff_date:%d/%m/%Y}"
        )


class ReportAccessEvent(TimeStampedModel):
    class Action(models.TextChoices):
        EXPORTED_XLSX = "EXPORTED_XLSX", "Exportado a XLSX"

    report = models.ForeignKey(
        PeriodicReportSnapshot,
        on_delete=models.PROTECT,
        related_name="access_events",
    )
    action = models.CharField("acción", max_length=24, choices=Action.choices)
    acted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="report_access_events",
    )
    metadata = models.JSONField("metadatos", default=dict, blank=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "evento de informe"
        verbose_name_plural = "eventos de informes"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Los eventos de informe son inmutables.")
        super().save(*args, **kwargs)
