import uuid
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel
from apps.planning.models import ActivityExecution


ALLOWED_EXTENSIONS = {
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".csv",
    ".txt",
    ".png",
    ".jpg",
    ".jpeg",
}


def evidence_upload_path(instance, filename):
    extension = Path(filename).suffix.lower()
    safe_name = f"{uuid.uuid4().hex}{extension}"
    year = instance.item.execution.period.cycle.year
    return f"evidence/{year}/{instance.item_id}/{safe_name}"


class EvidenceItem(TimeStampedModel):
    execution = models.ForeignKey(
        ActivityExecution, on_delete=models.PROTECT, related_name="evidence_items"
    )
    title = models.CharField("título", max_length=180)
    description = models.TextField("descripción", blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="evidence_items_created",
    )
    is_active = models.BooleanField("activa", default=True)

    class Meta:
        ordering = ("title",)
        verbose_name = "evidencia"
        verbose_name_plural = "evidencias"

    def __str__(self):
        return self.title


class EvidenceVersion(TimeStampedModel):
    item = models.ForeignKey(
        EvidenceItem, on_delete=models.PROTECT, related_name="versions"
    )
    version = models.PositiveIntegerField("versión")
    file = models.FileField(
        "archivo", upload_to=evidence_upload_path, max_length=500, blank=True
    )
    external_url = models.URLField("enlace externo", max_length=1000, blank=True)
    original_filename = models.CharField("nombre original", max_length=255, blank=True)
    mime_type = models.CharField("tipo MIME", max_length=120, blank=True)
    size_bytes = models.PositiveBigIntegerField("tamaño en bytes", default=0)
    sha256 = models.CharField("huella SHA-256", max_length=64)
    notes = models.TextField("observaciones", blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="evidence_versions_uploaded",
    )
    class Meta:
        ordering = ("-version",)
        constraints = [
            models.UniqueConstraint(
                fields=("item", "version"), name="unique_evidence_version"
            ),
            models.CheckConstraint(
                condition=(
                    (Q(file="") & ~Q(external_url=""))
                    | (~Q(file="") & Q(external_url=""))
                ),
                name="evidence_has_file_or_url",
            ),
        ]
        verbose_name = "versión de evidencia"
        verbose_name_plural = "versiones de evidencia"

    def clean(self):
        if bool(self.file) == bool(self.external_url):
            raise ValidationError("Debe aportar un archivo o un enlace, no ambos.")
        if self.file:
            extension = Path(self.file.name).suffix.lower()
            if extension not in ALLOWED_EXTENSIONS:
                raise ValidationError(
                    {"file": f"Extensión no permitida: {extension or 'sin extensión'}."}
                )
            maximum = getattr(settings, "ALMA_MAX_EVIDENCE_SIZE", 25 * 1024 * 1024)
            if self.file.size > maximum:
                raise ValidationError(
                    {"file": "El archivo supera el límite permitido de 25 MB."}
                )

    def __str__(self):
        return f"{self.item} · v{self.version}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Las versiones de evidencia son inmutables.")
        super().save(*args, **kwargs)
