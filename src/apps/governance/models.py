from django.db import models

from apps.core.models import TimeStampedModel
from apps.core.text import fingerprint, normalize_key
from apps.organization.models import Actor


class GovernanceReference(TimeStampedModel):
    class Kind(models.TextChoices):
        MACROPROCESS = "MACROPROCESS", "Macroproceso"
        SOURCE_TYPE = "SOURCE_TYPE", "Tipo de fuente"
        SPECIFIC_SOURCE = "SPECIFIC_SOURCE", "Fuente específica"
        POLICY = "POLICY", "Política"
        TH_FUNCTION = "TH_FUNCTION", "Función de Talento Humano"
        SST_FUNCTION = "SST_FUNCTION", "Función o línea SST"
        TRANSVERSE = "TRANSVERSE", "Proceso o actor transversal"
        EXTERNAL_REQUIREMENT = "EXTERNAL_REQUIREMENT", "Requisito externo"
        FORMAL_OWNER = "FORMAL_OWNER", "Responsable formal en la fuente"
        INDICATOR = "INDICATOR", "Indicador"
        CONTROL = "CONTROL", "Control sin indicador autónomo"

    kind = models.CharField("tipo", max_length=30, choices=Kind.choices)
    name = models.TextField("nombre")
    normalized_name = models.TextField("nombre normalizado", editable=False)
    fingerprint = models.CharField(max_length=64, editable=False)
    code = models.CharField("código", max_length=100, blank=True)
    is_active = models.BooleanField("activo", default=True)

    class Meta:
        verbose_name = "referencia de gobierno"
        verbose_name_plural = "referencias de gobierno"
        ordering = ["kind", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["kind", "fingerprint"],
                name="governance_unique_reference_kind_fingerprint",
            )
        ]

    def save(self, *args, **kwargs):
        self.normalized_name = normalize_key(self.name)
        self.fingerprint = fingerprint(self.name)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class SourceDocument(TimeStampedModel):
    class Kind(models.TextChoices):
        CONTRACT_STUDY = "CONTRACT_STUDY", "Estudio previo contractual"
        STAFF_FUNCTIONS = "STAFF_FUNCTIONS", "Manual de funciones"
        OTHER = "OTHER", "Otra fuente"

    kind = models.CharField("tipo", max_length=30, choices=Kind.choices)
    title = models.CharField("título", max_length=500)
    reference_code = models.CharField("referencia", max_length=100, blank=True)
    source_path = models.TextField("ruta de origen")
    source_fingerprint = models.CharField(max_length=64, unique=True, editable=False)
    source_year = models.PositiveSmallIntegerField("año", null=True, blank=True)
    metadata = models.JSONField("metadatos", default=dict, blank=True)

    class Meta:
        verbose_name = "documento fuente"
        verbose_name_plural = "documentos fuente"
        ordering = ["kind", "title"]

    def save(self, *args, **kwargs):
        self.source_fingerprint = fingerprint(self.source_path)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.title


class SourceRequirement(TimeStampedModel):
    class Kind(models.TextChoices):
        CONTRACT_OBLIGATION = "CONTRACT_OBLIGATION", "Obligación contractual"
        STAFF_FUNCTION = "STAFF_FUNCTION", "Función de planta"

    code = models.CharField("código", max_length=50, unique=True)
    kind = models.CharField("tipo", max_length=30, choices=Kind.choices)
    description = models.TextField("descripción")
    document = models.ForeignKey(
        SourceDocument,
        verbose_name="documento",
        related_name="requirements",
        on_delete=models.PROTECT,
    )
    page = models.PositiveIntegerField("página", null=True, blank=True)
    responsible_actor = models.ForeignKey(
        Actor,
        verbose_name="actor responsable",
        related_name="source_requirements",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
    )
    macroprocess = models.ForeignKey(
        GovernanceReference,
        verbose_name="macroproceso",
        related_name="source_requirements",
        on_delete=models.PROTECT,
    )
    effective_year = models.PositiveSmallIntegerField("vigencia")
    metadata = models.JSONField("metadatos", default=dict, blank=True)
    is_active = models.BooleanField("activo", default=True)

    class Meta:
        verbose_name = "requisito de fuente"
        verbose_name_plural = "requisitos de fuente"
        ordering = ["code"]

    def __str__(self) -> str:
        return f"{self.code} - {self.description[:80]}"
