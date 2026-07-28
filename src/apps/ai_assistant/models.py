from __future__ import annotations

import hashlib

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel
from apps.planning.models import ActivityExecution


class CorpusDocument(TimeStampedModel):
    class SourceType(models.TextChoices):
        POLICY = "POLICY", "Política"
        PROCEDURE = "PROCEDURE", "Procedimiento"
        EXTERNAL_REQUIREMENT = "EXTERNAL_REQUIREMENT", "Requerimiento externo"
        FUNCTION = "FUNCTION", "Función"
        CHARACTERIZATION = "CHARACTERIZATION", "Caracterización"
        OTHER = "OTHER", "Otro"

    class Classification(models.TextChoices):
        PUBLIC = "PUBLIC", "Pública"
        INTERNAL = "INTERNAL", "Interna"
        RESTRICTED = "RESTRICTED", "Restringida"
        SENSITIVE = "SENSITIVE", "Sensible"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Borrador"
        AUTHORIZED = "AUTHORIZED", "Autorizado"
        RETIRED = "RETIRED", "Retirado"

    source_code = models.CharField("código de fuente", max_length=80)
    title = models.CharField("título", max_length=500)
    source_type = models.CharField(
        "tipo de fuente",
        max_length=30,
        choices=SourceType.choices,
    )
    version = models.CharField("versión", max_length=80)
    classification = models.CharField(
        "clasificación",
        max_length=16,
        choices=Classification.choices,
        default=Classification.INTERNAL,
    )
    status = models.CharField(
        "estado",
        max_length=12,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    external_processing_allowed = models.BooleanField(
        "autoriza procesamiento externo",
        default=False,
        help_text="Permite enviar únicamente fragmentos recuperados al proveedor de IA.",
    )
    valid_from = models.DateField("vigente desde", null=True, blank=True)
    valid_until = models.DateField("vigente hasta", null=True, blank=True)
    content_sha256 = models.CharField("huella SHA-256", max_length=64, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="creado por",
        on_delete=models.PROTECT,
        related_name="ai_corpus_documents_created",
    )
    authorized_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="autorizado por",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="ai_corpus_documents_authorized",
    )
    authorized_at = models.DateTimeField("fecha de autorización", null=True, blank=True)

    class Meta:
        ordering = ("source_code", "-created_at")
        constraints = [
            models.UniqueConstraint(
                fields=("source_code", "version"),
                name="ai_unique_corpus_source_version",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="DRAFT")
                    | Q(status="RETIRED")
                    | (
                        Q(status="AUTHORIZED")
                        & Q(authorized_by__isnull=False)
                        & Q(authorized_at__isnull=False)
                    )
                ),
                name="ai_authorized_document_has_authority",
            ),
        ]
        verbose_name = "documento del corpus"
        verbose_name_plural = "documentos del corpus"

    def clean(self):
        errors = {}
        if self.valid_from and self.valid_until and self.valid_until < self.valid_from:
            errors["valid_until"] = "La vigencia final no puede anteceder a la inicial."
        if self.classification == self.Classification.SENSITIVE:
            if self.external_processing_allowed:
                errors["external_processing_allowed"] = (
                    "La información sensible no puede enviarse a un proveedor externo."
                )
        if self.status == self.Status.AUTHORIZED:
            if self.authorized_by_id is None:
                errors["authorized_by"] = "Un documento autorizado requiere autoridad."
            if self.authorized_at is None:
                errors["authorized_at"] = "Registre la fecha de autorización."
            if len(self.content_sha256) != 64:
                errors["content_sha256"] = (
                    "Un documento autorizado requiere una huella SHA-256 completa."
                )
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.source_code} · {self.title} · v{self.version}"


class CorpusAccessGrant(TimeStampedModel):
    document = models.ForeignKey(
        CorpusDocument,
        verbose_name="documento",
        on_delete=models.CASCADE,
        related_name="access_grants",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="usuario",
        on_delete=models.CASCADE,
        related_name="ai_corpus_access_grants",
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="otorgado por",
        on_delete=models.PROTECT,
        related_name="ai_corpus_grants_created",
    )
    valid_until = models.DateTimeField("vigente hasta", null=True, blank=True)

    class Meta:
        ordering = ("document", "user")
        constraints = [
            models.UniqueConstraint(
                fields=("document", "user"),
                name="ai_unique_corpus_access_grant",
            )
        ]
        verbose_name = "permiso de corpus"
        verbose_name_plural = "permisos de corpus"


class CorpusChunk(TimeStampedModel):
    document = models.ForeignKey(
        CorpusDocument,
        verbose_name="documento",
        on_delete=models.CASCADE,
        related_name="chunks",
    )
    sequence = models.PositiveIntegerField("secuencia")
    page_start = models.PositiveIntegerField("página inicial", null=True, blank=True)
    page_end = models.PositiveIntegerField("página final", null=True, blank=True)
    section = models.CharField("sección", max_length=255, blank=True)
    content = models.TextField("contenido")
    content_sha256 = models.CharField("huella SHA-256", max_length=64, editable=False)
    estimated_tokens = models.PositiveIntegerField("tokens estimados", default=0)

    class Meta:
        ordering = ("document", "sequence")
        constraints = [
            models.UniqueConstraint(
                fields=("document", "sequence"),
                name="ai_unique_document_chunk_sequence",
            ),
            models.CheckConstraint(
                condition=Q(page_end__isnull=True) | Q(page_start__isnull=False),
                name="ai_chunk_page_range_has_start",
            ),
        ]
        verbose_name = "fragmento del corpus"
        verbose_name_plural = "fragmentos del corpus"

    def clean(self):
        errors = {}
        if not self.content.strip():
            errors["content"] = "El fragmento no puede estar vacío."
        if self.page_start and self.page_end and self.page_end < self.page_start:
            errors["page_end"] = "La página final no puede anteceder a la inicial."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Los fragmentos autorizados son inmutables.")
        normalized = self.content.strip()
        self.content = normalized
        self.content_sha256 = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        self.estimated_tokens = max(1, len(normalized) // 4)
        super().save(*args, **kwargs)

    @property
    def location_label(self):
        parts = []
        if self.section:
            parts.append(self.section)
        if self.page_start:
            pages = f"p. {self.page_start}"
            if self.page_end and self.page_end != self.page_start:
                pages = f"pp. {self.page_start}–{self.page_end}"
            parts.append(pages)
        return " · ".join(parts) or "Ubicación no indicada"


class AssistantQuery(TimeStampedModel):
    class Status(models.TextChoices):
        ANSWERED = "ANSWERED", "Respondida con soporte"
        NO_SUPPORT = "NO_SUPPORT", "Sin soporte suficiente"
        FAILED = "FAILED", "Fallida"

    asked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="consultado por",
        on_delete=models.PROTECT,
        related_name="assistant_queries",
    )
    question = models.TextField("pregunta")
    answer = models.TextField("respuesta")
    status = models.CharField("estado", max_length=12, choices=Status.choices)
    provider = models.CharField("proveedor", max_length=40)
    model_name = models.CharField("modelo", max_length=100, blank=True)
    grounded = models.BooleanField("respuesta sustentada", default=False)
    uncertainty_notice = models.CharField("advertencia", max_length=500, blank=True)
    prompt_tokens = models.PositiveIntegerField("tokens de entrada", default=0)
    output_tokens = models.PositiveIntegerField("tokens de salida", default=0)
    latency_ms = models.PositiveIntegerField("latencia en ms", default=0)
    error_code = models.CharField("código de error", max_length=80, blank=True)
    corpus_fingerprint = models.CharField("huella del corpus", max_length=64, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("asked_by", "-created_at")),
            models.Index(fields=("status", "-created_at")),
        ]
        verbose_name = "consulta al asistente"
        verbose_name_plural = "consultas al asistente"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Las consultas registradas son inmutables.")
        super().save(*args, **kwargs)


class AssistantCitation(TimeStampedModel):
    query = models.ForeignKey(
        AssistantQuery,
        verbose_name="consulta",
        on_delete=models.PROTECT,
        related_name="citations",
    )
    chunk = models.ForeignKey(
        CorpusChunk,
        verbose_name="fragmento",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="assistant_citations",
    )
    execution = models.ForeignKey(
        ActivityExecution,
        verbose_name="seguimiento de actividad",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="assistant_citations",
    )
    position = models.PositiveIntegerField("posición")
    reference_label = models.CharField("etiqueta", max_length=20)
    snapshot = models.JSONField("instantánea citada", default=dict)

    class Meta:
        ordering = ("position",)
        constraints = [
            models.UniqueConstraint(
                fields=("query", "chunk"),
                condition=Q(chunk__isnull=False),
                name="ai_unique_query_chunk_citation",
            ),
            models.UniqueConstraint(
                fields=("query", "execution"),
                condition=Q(execution__isnull=False),
                name="ai_unique_query_execution_citation",
            ),
            models.UniqueConstraint(
                fields=("query", "position"),
                name="ai_unique_query_citation_position",
            ),
            models.CheckConstraint(
                condition=(
                    Q(chunk__isnull=False, execution__isnull=True)
                    | Q(chunk__isnull=True, execution__isnull=False)
                ),
                name="ai_citation_has_one_source",
            ),
        ]
        verbose_name = "cita del asistente"
        verbose_name_plural = "citas del asistente"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Las citas registradas son inmutables.")
        super().save(*args, **kwargs)


class AssistantRetrieval(TimeStampedModel):
    query = models.ForeignKey(
        AssistantQuery,
        verbose_name="consulta",
        on_delete=models.PROTECT,
        related_name="retrievals",
    )
    chunk = models.ForeignKey(
        CorpusChunk,
        verbose_name="fragmento",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="assistant_retrievals",
    )
    execution = models.ForeignKey(
        ActivityExecution,
        verbose_name="seguimiento de actividad",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="assistant_retrievals",
    )
    rank = models.PositiveIntegerField("posición recuperada")
    candidate_label = models.CharField("etiqueta candidata", max_length=20)
    score = models.FloatField("puntaje de recuperación")
    snapshot = models.JSONField("instantánea recuperada", default=dict)

    class Meta:
        ordering = ("rank",)
        constraints = [
            models.UniqueConstraint(
                fields=("query", "chunk"),
                condition=Q(chunk__isnull=False),
                name="ai_unique_query_chunk_retrieval",
            ),
            models.UniqueConstraint(
                fields=("query", "execution"),
                condition=Q(execution__isnull=False),
                name="ai_unique_query_execution_retrieval",
            ),
            models.UniqueConstraint(
                fields=("query", "rank"),
                name="ai_unique_query_retrieval_rank",
            ),
            models.CheckConstraint(
                condition=(
                    Q(chunk__isnull=False, execution__isnull=True)
                    | Q(chunk__isnull=True, execution__isnull=False)
                ),
                name="ai_retrieval_has_one_source",
            ),
        ]
        verbose_name = "recuperación del asistente"
        verbose_name_plural = "recuperaciones del asistente"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Las recuperaciones registradas son inmutables.")
        super().save(*args, **kwargs)


class AssistantFeedback(TimeStampedModel):
    class Rating(models.TextChoices):
        HELPFUL = "HELPFUL", "Útil"
        PARTIAL = "PARTIAL", "Parcial"
        NOT_HELPFUL = "NOT_HELPFUL", "No útil"

    query = models.OneToOneField(
        AssistantQuery,
        verbose_name="consulta",
        on_delete=models.PROTECT,
        related_name="feedback",
    )
    rating = models.CharField("valoración", max_length=16, choices=Rating.choices)
    comment = models.CharField("comentario", max_length=500, blank=True)
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="registrado por",
        on_delete=models.PROTECT,
        related_name="assistant_feedback",
    )

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "evaluación del asistente"
        verbose_name_plural = "evaluaciones del asistente"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("La evaluación registrada es inmutable.")
        super().save(*args, **kwargs)


class GoldenQuestion(TimeStampedModel):
    question = models.TextField("pregunta")
    expected_answer_notes = models.TextField("criterio esperado")
    required_source_codes = models.JSONField("fuentes requeridas", default=list)
    is_active = models.BooleanField("activa", default=True)

    class Meta:
        ordering = ("question",)
        verbose_name = "pregunta dorada"
        verbose_name_plural = "preguntas doradas"

    def __str__(self):
        return self.question
