from django.db import models

from apps.core.models import TimeStampedModel
from apps.governance.models import GovernanceReference, SourceRequirement
from apps.organization.models import Actor


class ResponsibilityActivity(TimeStampedModel):
    class LifecycleStatus(models.TextChoices):
        DRAFT = "DRAFT", "Preparación"
        ACTIVE = "ACTIVE", "Vigente"
        RETIRED = "RETIRED", "Retirada"

    class InformationClassification(models.TextChoices):
        PUBLIC = "PUBLIC", "Pública"
        INTERNAL = "INTERNAL", "Interna"
        RESTRICTED = "RESTRICTED", "Restringida"
        MIXED = "MIXED", "Mixta"
        UNCLASSIFIED = "UNCLASSIFIED", "Pendiente de clasificar"

    code = models.CharField("código", max_length=50, unique=True)
    effective_year = models.PositiveSmallIntegerField("vigencia")
    macroprocess = models.ForeignKey(
        GovernanceReference,
        verbose_name="macroproceso",
        related_name="activities",
        on_delete=models.PROTECT,
    )
    description = models.TextField("actividad o punto de control")
    frequency = models.CharField("frecuencia", max_length=255)
    evidence_minimum = models.TextField("evidencia mínima", blank=True)
    information_classification = models.CharField(
        "clasificación",
        max_length=20,
        choices=InformationClassification.choices,
        default=InformationClassification.UNCLASSIFIED,
    )
    raw_information_classification = models.TextField("clasificación original", blank=True)
    supervision_control = models.TextField("control de supervisión")
    source_status = models.CharField("estado en la fuente", max_length=255)
    source_evidence_link = models.TextField("enlace de evidencia en la fuente", blank=True)
    observations = models.TextField("observaciones", blank=True)
    lifecycle_status = models.CharField(
        "estado del catálogo",
        max_length=10,
        choices=LifecycleStatus.choices,
        default=LifecycleStatus.DRAFT,
    )
    origin_requirement = models.OneToOneField(
        SourceRequirement,
        verbose_name="requisito de origen",
        related_name="activity",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
    )
    source_row_number = models.PositiveIntegerField("fila de origen")
    source_payload = models.JSONField("fila original", default=dict)

    class Meta:
        verbose_name = "actividad de responsabilidad"
        verbose_name_plural = "actividades de responsabilidad"
        ordering = ["code"]
        indexes = [
            models.Index(fields=["effective_year", "lifecycle_status"]),
            models.Index(fields=["information_classification"]),
        ]

    def __str__(self) -> str:
        return f"{self.code} - {self.description[:80]}"


class ActivityReference(TimeStampedModel):
    activity = models.ForeignKey(
        ResponsibilityActivity,
        verbose_name="actividad",
        related_name="references",
        on_delete=models.CASCADE,
    )
    reference = models.ForeignKey(
        GovernanceReference,
        verbose_name="referencia",
        related_name="activity_links",
        on_delete=models.PROTECT,
    )
    source_label = models.TextField("texto de origen")
    position = models.PositiveSmallIntegerField("orden", default=0)

    class Meta:
        verbose_name = "referencia de actividad"
        verbose_name_plural = "referencias de actividad"
        ordering = ["activity__code", "reference__kind", "position"]
        constraints = [
            models.UniqueConstraint(
                fields=["activity", "reference"],
                name="responsibilities_unique_activity_reference",
            )
        ]

    def __str__(self) -> str:
        return f"{self.activity.code} → {self.reference}"


class ResponsibilityAssignment(TimeStampedModel):
    class Role(models.TextChoices):
        RESPONSIBLE = "R", "Responsable"
        CONSULTED = "C", "Apoya o es consultado"
        ACCOUNTABLE = "A", "Aprueba o responde"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Por validar"
        ACTIVE = "ACTIVE", "Vigente"
        CLOSED = "CLOSED", "Finalizada"

    activity = models.ForeignKey(
        ResponsibilityActivity,
        verbose_name="actividad",
        related_name="assignments",
        on_delete=models.CASCADE,
    )
    actor = models.ForeignKey(
        Actor,
        verbose_name="actor",
        related_name="responsibility_assignments",
        on_delete=models.PROTECT,
    )
    role = models.CharField("papel RACI", max_length=1, choices=Role.choices)
    effective_year = models.PositiveSmallIntegerField("vigencia")
    source_label = models.CharField("texto de origen", max_length=500)
    position = models.PositiveSmallIntegerField("orden", default=0)
    is_primary = models.BooleanField("titular", default=False)
    valid_from = models.DateField("inicio", null=True, blank=True)
    valid_until = models.DateField("fin", null=True, blank=True)
    status = models.CharField(
        "estado",
        max_length=10,
        choices=Status.choices,
        default=Status.DRAFT,
    )

    class Meta:
        verbose_name = "asignación de responsabilidad"
        verbose_name_plural = "asignaciones de responsabilidad"
        ordering = ["activity__code", "role", "position"]
        indexes = [
            models.Index(fields=["effective_year", "role", "status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["activity", "actor", "role", "effective_year"],
                name="responsibilities_unique_assignment_actor_role_year",
            )
        ]

    def __str__(self) -> str:
        return f"{self.activity.code} · {self.role} · {self.actor}"


class MatrixImportRun(TimeStampedModel):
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
        verbose_name = "ejecución de importación"
        verbose_name_plural = "ejecuciones de importación"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.source_name} · {self.effective_year} · {self.status}"


class MatrixImportIssue(TimeStampedModel):
    class Severity(models.TextChoices):
        WARNING = "WARNING", "Advertencia"
        ERROR = "ERROR", "Error"

    run = models.ForeignKey(
        MatrixImportRun,
        verbose_name="ejecución",
        related_name="issues",
        on_delete=models.CASCADE,
    )
    severity = models.CharField("severidad", max_length=10, choices=Severity.choices)
    issue_code = models.CharField("código de incidencia", max_length=100)
    sheet_name = models.CharField("hoja", max_length=255)
    row_number = models.PositiveIntegerField("fila", null=True, blank=True)
    record_code = models.CharField("registro", max_length=50, blank=True)
    field_name = models.CharField("campo", max_length=255, blank=True)
    message = models.TextField("mensaje")
    raw_value = models.TextField("valor original", blank=True)

    class Meta:
        verbose_name = "incidencia de importación"
        verbose_name_plural = "incidencias de importación"
        ordering = ["severity", "sheet_name", "row_number"]

    def __str__(self) -> str:
        return f"{self.severity}: {self.issue_code}"
