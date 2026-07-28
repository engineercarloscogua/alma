from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.core.models import TimeStampedModel
from apps.organization.models import Actor
from apps.planning.models import ManagementCycle, ReportingPeriod


class ManagementDimension(TimeStampedModel):
    code = models.SlugField("código", max_length=60, unique=True)
    name = models.CharField("nombre", max_length=180, unique=True)
    weight = models.DecimalField(
        "peso", max_digits=7, decimal_places=6, default=Decimal("0.200000")
    )
    position = models.PositiveSmallIntegerField("orden", default=0)
    is_active = models.BooleanField("activa", default=True)

    class Meta:
        ordering = ("position", "name")
        constraints = [
            models.CheckConstraint(
                condition=Q(weight__gt=0) & Q(weight__lte=1),
                name="indicator_dimension_weight_valid",
            )
        ]
        verbose_name = "dimensión de gestión"
        verbose_name_plural = "dimensiones de gestión"

    def __str__(self):
        return self.name


class Indicator(TimeStampedModel):
    class Level(models.TextChoices):
        STRATEGIC = "STRATEGIC", "Estratégico"
        OPERATIONAL = "OPERATIONAL", "Operativo"
        DIAGNOSTIC = "DIAGNOSTIC", "Diagnóstico"

    code = models.CharField("código", max_length=40, unique=True)
    name = models.CharField("nombre", max_length=500)
    dimension = models.ForeignKey(
        ManagementDimension,
        verbose_name="dimensión",
        on_delete=models.PROTECT,
        related_name="indicators",
    )
    level = models.CharField("nivel", max_length=16, choices=Level.choices)
    macroprocess_name = models.CharField("macroproceso", max_length=255, blank=True)
    technical_type = models.CharField("tipo técnico", max_length=255, blank=True)
    executive_block = models.CharField("bloque ejecutivo", max_length=255, blank=True)
    responsible_actor = models.ForeignKey(
        Actor,
        verbose_name="responsable",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="owned_indicators",
    )
    responsible_source_text = models.CharField(
        "responsable en la fuente", max_length=500, blank=True
    )
    support_source_text = models.TextField("apoyos en la fuente", blank=True)
    is_active = models.BooleanField("activo", default=True)

    class Meta:
        ordering = ("code",)
        indexes = [models.Index(fields=("level", "dimension"))]
        verbose_name = "indicador"
        verbose_name_plural = "indicadores"

    def __str__(self):
        return f"{self.code} · {self.name}"


class IndicatorVersion(TimeStampedModel):
    IMMUTABLE_DEFINITION_FIELDS = (
        "indicator_id",
        "effective_year",
        "version",
        "formula_type",
        "numerator_label",
        "denominator_label",
        "formula_description",
        "unit",
        "factor",
        "direction",
        "target",
        "warning_limit",
        "tolerance",
        "frequency",
        "weight",
        "affects_general",
        "evidence_source",
        "validity_rule",
        "control_code",
        "non_redundancy_rule",
        "target_status",
        "source_fingerprint",
        "created_by_id",
    )

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Borrador"
        ACTIVE = "ACTIVE", "Vigente"
        RETIRED = "RETIRED", "Retirada"

    class FormulaType(models.TextChoices):
        RATIO = "RATIO", "Razón controlada"

    class Direction(models.TextChoices):
        HIGHER = "HIGHER", "Mayor o igual"
        LOWER = "LOWER", "Menor o igual"
        NO_INCREASE = "NO_INCREASE", "No aumentar"
        INFORMATIVE = "INFORMATIVE", "Informativo"

    indicator = models.ForeignKey(
        Indicator,
        verbose_name="indicador",
        on_delete=models.PROTECT,
        related_name="versions",
    )
    effective_year = models.PositiveSmallIntegerField("vigencia")
    version = models.PositiveIntegerField("versión", default=1)
    status = models.CharField("estado", max_length=10, choices=Status.choices, default=Status.DRAFT)
    formula_type = models.CharField(
        "tipo de fórmula",
        max_length=12,
        choices=FormulaType.choices,
        default=FormulaType.RATIO,
    )
    numerator_label = models.CharField("numerador", max_length=500)
    denominator_label = models.CharField("denominador", max_length=500)
    formula_description = models.TextField("fórmula declarada")
    unit = models.CharField("unidad", max_length=100)
    factor = models.DecimalField("factor", max_digits=14, decimal_places=4, default=Decimal("1"))
    direction = models.CharField("sentido", max_length=16, choices=Direction.choices)
    target = models.DecimalField("meta", max_digits=18, decimal_places=8, null=True, blank=True)
    warning_limit = models.DecimalField(
        "límite amarillo", max_digits=18, decimal_places=8, null=True, blank=True
    )
    tolerance = models.DecimalField(
        "tolerancia",
        max_digits=7,
        decimal_places=6,
        default=Decimal("0.100000"),
    )
    frequency = models.CharField("frecuencia", max_length=255)
    weight = models.DecimalField(
        "ponderación", max_digits=12, decimal_places=6, default=Decimal("1")
    )
    affects_general = models.BooleanField("afecta resultado general", default=False)
    evidence_source = models.TextField("fuente o evidencia", blank=True)
    validity_rule = models.TextField("regla de validez", blank=True)
    control_code = models.CharField("control asociado", max_length=100, blank=True)
    non_redundancy_rule = models.TextField("tratamiento de no redundancia", blank=True)
    target_status = models.TextField("estado de la meta", blank=True)
    source_fingerprint = models.CharField("huella de la definición", max_length=64, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="creada por",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="indicator_versions_created",
    )
    activated_at = models.DateTimeField("activada el", null=True, blank=True)

    class Meta:
        ordering = ("indicator__code", "-effective_year", "-version")
        constraints = [
            models.UniqueConstraint(
                fields=("indicator", "effective_year", "version"),
                name="unique_indicator_version_year",
            ),
            models.UniqueConstraint(
                fields=("indicator", "effective_year"),
                condition=Q(status="ACTIVE"),
                name="unique_active_indicator_version_year",
            ),
            models.CheckConstraint(
                condition=Q(factor__gt=0), name="indicator_formula_factor_positive"
            ),
            models.CheckConstraint(condition=Q(weight__gt=0), name="indicator_weight_positive"),
            models.CheckConstraint(
                condition=Q(tolerance__gte=0), name="indicator_tolerance_nonnegative"
            ),
            models.CheckConstraint(
                condition=Q(target__isnull=True) | Q(target__gte=0),
                name="indicator_target_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(warning_limit__isnull=True) | Q(warning_limit__gte=0),
                name="indicator_warning_nonnegative",
            ),
        ]
        verbose_name = "versión de indicador"
        verbose_name_plural = "versiones de indicadores"

    def clean(self):
        errors = {}
        original = type(self).objects.filter(pk=self.pk).first() if self.pk else None
        if (
            original
            and original.status == self.Status.ACTIVE
            and self.status not in {self.Status.ACTIVE, self.Status.RETIRED}
        ):
            errors["status"] = "Una definición vigente solo puede permanecer vigente o retirarse."
        if (
            original
            and original.status == self.Status.RETIRED
            and self.status != self.Status.RETIRED
        ):
            errors["status"] = "Una definición retirada no puede reactivarse."
        if (
            self.status == self.Status.ACTIVE
            and self.indicator_id
            and self.indicator.responsible_actor_id is None
        ):
            errors["status"] = "Vincule un responsable antes de activar la definición."
        if self.affects_general and self.indicator.level != Indicator.Level.STRATEGIC:
            errors["affects_general"] = (
                "Solo un indicador estratégico puede afectar el resultado general."
            )
        if self.direction in (self.Direction.HIGHER, self.Direction.LOWER):
            if self.target is None:
                errors["target"] = "La dirección seleccionada requiere una meta."
            if self.warning_limit is None:
                errors["warning_limit"] = "La dirección seleccionada requiere un límite amarillo."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.pk:
            original = type(self).objects.filter(pk=self.pk).first()
            if original and original.status != self.Status.DRAFT:
                changed = [
                    field_name
                    for field_name in self.IMMUTABLE_DEFINITION_FIELDS
                    if getattr(original, field_name) != getattr(self, field_name)
                ]
                if changed:
                    raise ValidationError(
                        "Una definición vigente o retirada es inmutable; cree una nueva versión."
                    )
                if original.status == self.Status.ACTIVE and self.status not in {
                    self.Status.ACTIVE,
                    self.Status.RETIRED,
                }:
                    raise ValidationError(
                        "Una definición vigente solo puede permanecer vigente o retirarse."
                    )
                if original.status == self.Status.RETIRED and self.status != self.Status.RETIRED:
                    raise ValidationError("Una definición retirada no puede reactivarse.")
        if self.status == self.Status.ACTIVE and self.activated_at is None:
            self.activated_at = timezone.now()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.indicator.code} · {self.effective_year} v{self.version}"


class IndicatorMeasurement(TimeStampedModel):
    class DataState(models.TextChoices):
        DATA = "DATA", "Con dato"
        NO_DATA = "NO_DATA", "Sin dato"
        NOT_APPLICABLE = "NOT_APPLICABLE", "No aplica"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Borrador"
        SUBMITTED = "SUBMITTED", "En revisión"
        APPROVED = "APPROVED", "Aprobada"
        RETURNED = "RETURNED", "Devuelta"
        REJECTED = "REJECTED", "Rechazada"

    class TrafficLight(models.TextChoices):
        GREEN = "GREEN", "Verde"
        YELLOW = "YELLOW", "Amarillo"
        RED = "RED", "Rojo"
        INFORMATIVE = "INFORMATIVE", "Informativo"
        NO_DATA = "NO_DATA", "Sin dato"
        NO_BASELINE = "NO_BASELINE", "Sin línea base"
        NOT_APPLICABLE = "NOT_APPLICABLE", "No aplica"

    indicator_version = models.ForeignKey(
        IndicatorVersion,
        verbose_name="versión de indicador",
        on_delete=models.PROTECT,
        related_name="measurements",
    )
    period = models.ForeignKey(
        ReportingPeriod,
        verbose_name="periodo",
        on_delete=models.PROTECT,
        related_name="indicator_measurements",
    )
    responsible_actor = models.ForeignKey(
        Actor,
        verbose_name="responsable",
        on_delete=models.PROTECT,
        related_name="indicator_measurements",
    )
    data_state = models.CharField(
        "estado del dato",
        max_length=16,
        choices=DataState.choices,
        default=DataState.NO_DATA,
    )
    status = models.CharField("estado", max_length=12, choices=Status.choices, default=Status.DRAFT)
    numerator = models.DecimalField(
        "numerador", max_digits=24, decimal_places=8, null=True, blank=True
    )
    denominator = models.DecimalField(
        "denominador", max_digits=24, decimal_places=8, null=True, blank=True
    )
    raw_result = models.DecimalField(
        "resultado", max_digits=24, decimal_places=10, null=True, blank=True
    )
    normalized_score = models.DecimalField(
        "cumplimiento normalizado",
        max_digits=12,
        decimal_places=10,
        null=True,
        blank=True,
    )
    traffic_light = models.CharField(
        "semáforo",
        max_length=16,
        choices=TrafficLight.choices,
        default=TrafficLight.NO_DATA,
    )
    baseline_measurement = models.ForeignKey(
        "self",
        verbose_name="medición de línea base",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="measurements_compared",
    )
    observations = models.TextField("observaciones", blank=True)
    applicability_reason = models.TextField("justificación", blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="indicator_measurements_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="indicator_measurements_updated",
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="indicator_measurements_reviewed",
    )
    submitted_at = models.DateTimeField("enviada el", null=True, blank=True)
    reviewed_at = models.DateTimeField("revisada el", null=True, blank=True)

    class Meta:
        ordering = (
            "-period__cycle__year",
            "-period__end_date",
            "indicator_version__indicator__code",
        )
        constraints = [
            models.UniqueConstraint(
                fields=("indicator_version", "period"),
                name="unique_indicator_measurement_period",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        data_state="DATA",
                        numerator__isnull=False,
                        denominator__isnull=False,
                        denominator__gt=0,
                    )
                    | (
                        ~Q(data_state="DATA")
                        & Q(numerator__isnull=True)
                        & Q(denominator__isnull=True)
                    )
                ),
                name="indicator_measurement_data_consistent",
            ),
            models.CheckConstraint(
                condition=Q(normalized_score__isnull=True)
                | (Q(normalized_score__gte=0) & Q(normalized_score__lte=1)),
                name="indicator_normalized_score_valid",
            ),
        ]
        indexes = [
            models.Index(fields=("status", "period")),
            models.Index(fields=("responsible_actor", "status")),
        ]
        verbose_name = "medición de indicador"
        verbose_name_plural = "mediciones de indicadores"

    def clean(self):
        errors = {}
        if (
            self.indicator_version_id
            and self.period_id
            and self.indicator_version.effective_year != self.period.cycle.year
        ):
            errors["period"] = "El periodo no corresponde a la vigencia de la fórmula."
        if self.data_state == self.DataState.DATA:
            if self.numerator is None:
                errors["numerator"] = "Registre el numerador; cero es un dato válido."
            if self.denominator is None or self.denominator <= 0:
                errors["denominator"] = "El denominador debe ser mayor que cero."
        elif self.numerator is not None or self.denominator is not None:
            errors["numerator"] = "Sin dato y no aplica no admiten valores numéricos."
        if self.data_state == self.DataState.NOT_APPLICABLE and not self.applicability_reason:
            errors["applicability_reason"] = "Justifique por qué el indicador no aplica."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.indicator_version.indicator.code} · {self.period}"

    @property
    def display_result(self):
        if self.raw_result is None:
            return None
        if self.indicator_version.unit == "%":
            return self.raw_result * Decimal("100")
        return self.raw_result

    @property
    def normalized_percent(self):
        if self.normalized_score is None:
            return None
        return self.normalized_score * Decimal("100")


class IndicatorMeasurementEvent(TimeStampedModel):
    class Action(models.TextChoices):
        DRAFT_SAVED = "DRAFT_SAVED", "Medición guardada"
        SUBMITTED = "SUBMITTED", "Enviada a revisión"
        APPROVED = "APPROVED", "Aprobada"
        RETURNED = "RETURNED", "Devuelta"
        REJECTED = "REJECTED", "Rechazada"

    measurement = models.ForeignKey(
        IndicatorMeasurement,
        on_delete=models.PROTECT,
        related_name="events",
    )
    action = models.CharField("acción", max_length=20, choices=Action.choices)
    from_status = models.CharField("estado anterior", max_length=12)
    to_status = models.CharField("estado nuevo", max_length=12)
    comment = models.TextField("comentario", blank=True)
    acted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="indicator_measurement_events",
    )
    snapshot = models.JSONField("instantánea", default=dict)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "evento de medición"
        verbose_name_plural = "eventos de medición"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Los eventos de medición son inmutables.")
        super().save(*args, **kwargs)


class ScoringPolicy(TimeStampedModel):
    IMMUTABLE_POLICY_FIELDS = (
        "cycle_id",
        "version",
        "minimum_coverage",
        "green_threshold",
        "yellow_threshold",
        "created_by_id",
    )

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Borrador"
        ACTIVE = "ACTIVE", "Vigente"
        RETIRED = "RETIRED", "Retirada"

    cycle = models.ForeignKey(
        ManagementCycle,
        verbose_name="ciclo",
        on_delete=models.PROTECT,
        related_name="scoring_policies",
    )
    version = models.PositiveIntegerField("versión", default=1)
    status = models.CharField("estado", max_length=10, choices=Status.choices, default=Status.DRAFT)
    minimum_coverage = models.DecimalField(
        "cobertura mínima",
        max_digits=7,
        decimal_places=6,
        default=Decimal("0.800000"),
    )
    green_threshold = models.DecimalField(
        "umbral verde",
        max_digits=7,
        decimal_places=6,
        default=Decimal("0.900000"),
    )
    yellow_threshold = models.DecimalField(
        "umbral amarillo",
        max_digits=7,
        decimal_places=6,
        default=Decimal("0.800000"),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="scoring_policies_created",
    )

    class Meta:
        ordering = ("-cycle__year", "-version")
        constraints = [
            models.UniqueConstraint(
                fields=("cycle", "version"), name="unique_scoring_policy_version"
            ),
            models.UniqueConstraint(
                fields=("cycle",),
                condition=Q(status="ACTIVE"),
                name="unique_active_scoring_policy_cycle",
            ),
            models.CheckConstraint(
                condition=Q(minimum_coverage__gte=0) & Q(minimum_coverage__lte=1),
                name="scoring_minimum_coverage_valid",
            ),
            models.CheckConstraint(
                condition=Q(green_threshold__gte=0) & Q(green_threshold__lte=1),
                name="scoring_green_threshold_valid",
            ),
            models.CheckConstraint(
                condition=Q(yellow_threshold__gte=0) & Q(yellow_threshold__lte=1),
                name="scoring_yellow_threshold_valid",
            ),
        ]
        verbose_name = "política de calificación"
        verbose_name_plural = "políticas de calificación"

    def clean(self):
        errors = {}
        original = type(self).objects.filter(pk=self.pk).first() if self.pk else None
        if (
            original
            and original.status == self.Status.ACTIVE
            and self.status not in {self.Status.ACTIVE, self.Status.RETIRED}
        ):
            errors["status"] = "Una política vigente solo puede permanecer vigente o retirarse."
        if (
            original
            and original.status == self.Status.RETIRED
            and self.status != self.Status.RETIRED
        ):
            errors["status"] = "Una política retirada no puede reactivarse."
        if self.yellow_threshold > self.green_threshold:
            errors["yellow_threshold"] = "El umbral amarillo no puede superar al verde."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.pk:
            original = type(self).objects.filter(pk=self.pk).first()
            if original and original.status != self.Status.DRAFT:
                if any(
                    getattr(original, field_name) != getattr(self, field_name)
                    for field_name in self.IMMUTABLE_POLICY_FIELDS
                ):
                    raise ValidationError(
                        "Una política vigente o retirada es inmutable; cree una nueva versión."
                    )
                if original.status == self.Status.ACTIVE and self.status not in {
                    self.Status.ACTIVE,
                    self.Status.RETIRED,
                }:
                    raise ValidationError(
                        "Una política vigente solo puede permanecer vigente o retirarse."
                    )
                if original.status == self.Status.RETIRED and self.status != self.Status.RETIRED:
                    raise ValidationError("Una política retirada no puede reactivarse.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.cycle.year} · política v{self.version}"


class GeneralResultSnapshot(TimeStampedModel):
    class PublicationStatus(models.TextChoices):
        OFFICIAL = "OFFICIAL", "Oficial"
        PROVISIONAL = "PROVISIONAL", "Provisional"
        INSUFFICIENT = "INSUFFICIENT", "Cobertura insuficiente"
        NO_DATA = "NO_DATA", "Sin datos"

    class PerformanceBand(models.TextChoices):
        GREEN = "GREEN", "Verde"
        YELLOW = "YELLOW", "Amarillo"
        RED = "RED", "Rojo"
        NO_DATA = "NO_DATA", "Sin datos"

    cycle = models.ForeignKey(
        ManagementCycle,
        on_delete=models.PROTECT,
        related_name="general_result_snapshots",
    )
    policy = models.ForeignKey(
        ScoringPolicy,
        on_delete=models.PROTECT,
        related_name="result_snapshots",
    )
    version = models.PositiveIntegerField("versión")
    score = models.DecimalField(
        "resultado general",
        max_digits=12,
        decimal_places=10,
        null=True,
        blank=True,
    )
    coverage = models.DecimalField(
        "cobertura", max_digits=12, decimal_places=10, default=Decimal("0")
    )
    publication_status = models.CharField(
        "estado de publicación",
        max_length=16,
        choices=PublicationStatus.choices,
    )
    performance_band = models.CharField(
        "nivel de desempeño",
        max_length=8,
        choices=PerformanceBand.choices,
        default=PerformanceBand.NO_DATA,
    )
    strategic_total = models.PositiveIntegerField("estratégicos totales")
    applicable_total = models.PositiveIntegerField("estratégicos aplicables")
    included_total = models.PositiveIntegerField("estratégicos incluidos")
    applicable_weight = models.DecimalField("peso aplicable", max_digits=18, decimal_places=10)
    included_weight = models.DecimalField("peso incluido", max_digits=18, decimal_places=10)
    calculated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="general_results_calculated",
    )

    class Meta:
        ordering = ("-cycle__year", "-version")
        constraints = [
            models.UniqueConstraint(
                fields=("cycle", "version"), name="unique_general_result_version"
            ),
            models.CheckConstraint(
                condition=Q(score__isnull=True) | (Q(score__gte=0) & Q(score__lte=1)),
                name="general_result_score_valid",
            ),
            models.CheckConstraint(
                condition=Q(coverage__gte=0) & Q(coverage__lte=1),
                name="general_result_coverage_valid",
            ),
        ]
        verbose_name = "resultado general"
        verbose_name_plural = "resultados generales"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Los resultados generales son inmutables.")
        super().save(*args, **kwargs)

    @property
    def score_percent(self):
        return self.score * Decimal("100") if self.score is not None else None

    @property
    def coverage_percent(self):
        return self.coverage * Decimal("100")


class DimensionResultSnapshot(TimeStampedModel):
    snapshot = models.ForeignKey(
        GeneralResultSnapshot,
        on_delete=models.PROTECT,
        related_name="dimension_results",
    )
    dimension = models.ForeignKey(
        ManagementDimension,
        on_delete=models.PROTECT,
        related_name="result_snapshots",
    )
    score = models.DecimalField(
        "resultado",
        max_digits=12,
        decimal_places=10,
        null=True,
        blank=True,
    )
    coverage = models.DecimalField(
        "cobertura", max_digits=12, decimal_places=10, default=Decimal("0")
    )
    performance_band = models.CharField(
        "nivel de desempeño",
        max_length=8,
        choices=GeneralResultSnapshot.PerformanceBand.choices,
        default=GeneralResultSnapshot.PerformanceBand.NO_DATA,
    )
    applicable_total = models.PositiveIntegerField("aplicables")
    included_total = models.PositiveIntegerField("incluidos")
    applicable_weight = models.DecimalField("peso aplicable", max_digits=18, decimal_places=10)
    included_weight = models.DecimalField("peso incluido", max_digits=18, decimal_places=10)

    class Meta:
        ordering = ("dimension__position",)
        constraints = [
            models.UniqueConstraint(
                fields=("snapshot", "dimension"),
                name="unique_dimension_result_snapshot",
            )
        ]
        verbose_name = "resultado de dimensión"
        verbose_name_plural = "resultados de dimensiones"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Los resultados por dimensión son inmutables.")
        super().save(*args, **kwargs)

    @property
    def score_percent(self):
        return self.score * Decimal("100") if self.score is not None else None

    @property
    def coverage_percent(self):
        return self.coverage * Decimal("100")


class IndicatorImportRun(TimeStampedModel):
    class Status(models.TextChoices):
        RUNNING = "RUNNING", "En ejecución"
        SUCCESS = "SUCCESS", "Exitosa"
        FAILED = "FAILED", "Fallida"

    source_name = models.CharField("archivo", max_length=500)
    source_path = models.TextField("ruta")
    source_sha256 = models.CharField("SHA-256", max_length=64)
    effective_year = models.PositiveSmallIntegerField("vigencia")
    dry_run = models.BooleanField("simulación", default=True)
    status = models.CharField("estado", max_length=10, choices=Status.choices)
    counters = models.JSONField("conteos", default=dict, blank=True)
    summary = models.TextField("resumen", blank=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "importación de indicadores"
        verbose_name_plural = "importaciones de indicadores"
