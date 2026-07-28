import hashlib

from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import (
    AssistantCitation,
    AssistantFeedback,
    AssistantQuery,
    AssistantRetrieval,
    CorpusAccessGrant,
    CorpusChunk,
    CorpusDocument,
    GoldenQuestion,
)


class CorpusChunkInline(admin.TabularInline):
    model = CorpusChunk
    extra = 0
    fields = (
        "sequence",
        "page_start",
        "page_end",
        "section",
        "content",
        "content_sha256",
        "estimated_tokens",
    )
    readonly_fields = ("content_sha256", "estimated_tokens")

    def has_delete_permission(self, request, obj=None):
        return bool(obj and obj.status == CorpusDocument.Status.DRAFT)


class CorpusAccessGrantInline(admin.TabularInline):
    model = CorpusAccessGrant
    fk_name = "document"
    extra = 0


@admin.register(CorpusDocument)
class CorpusDocumentAdmin(admin.ModelAdmin):
    list_display = (
        "source_code",
        "title",
        "version",
        "classification",
        "status",
        "external_processing_allowed",
    )
    list_filter = ("source_type", "classification", "status", "external_processing_allowed")
    search_fields = ("source_code", "title", "version")
    readonly_fields = ("content_sha256", "created_at", "updated_at")
    inlines = (CorpusChunkInline, CorpusAccessGrantInline)
    actions = ("authorize_documents",)

    @admin.action(description="Autorizar documentos seleccionados")
    def authorize_documents(self, request, queryset):
        authorized = 0
        rejected = 0
        for document in queryset.filter(status=CorpusDocument.Status.DRAFT):
            chunks = list(document.chunks.order_by("sequence"))
            if not chunks:
                rejected += 1
                continue
            document.content_sha256 = hashlib.sha256(
                "\n".join(chunk.content for chunk in chunks).encode("utf-8")
            ).hexdigest()
            document.status = CorpusDocument.Status.AUTHORIZED
            document.authorized_by = request.user
            document.authorized_at = timezone.now()
            try:
                document.full_clean()
            except ValidationError:
                rejected += 1
                continue
            document.save()
            authorized += 1
        if authorized:
            self.message_user(
                request,
                f"{authorized} documento(s) autorizado(s) con huella SHA-256.",
                level=messages.SUCCESS,
            )
        if rejected:
            self.message_user(
                request,
                f"{rejected} documento(s) no pudieron autorizarse; "
                "revise fragmentos y clasificación.",
                level=messages.ERROR,
            )


class AssistantCitationInline(admin.TabularInline):
    model = AssistantCitation
    extra = 0
    can_delete = False
    readonly_fields = (
        "chunk",
        "execution",
        "position",
        "reference_label",
        "snapshot",
        "created_at",
    )

    def has_add_permission(self, request, obj=None):
        return False


class AssistantRetrievalInline(admin.TabularInline):
    model = AssistantRetrieval
    extra = 0
    can_delete = False
    readonly_fields = (
        "chunk",
        "execution",
        "rank",
        "candidate_label",
        "score",
        "snapshot",
        "created_at",
    )

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(AssistantQuery)
class AssistantQueryAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "asked_by",
        "status",
        "provider",
        "model_name",
        "grounded",
        "latency_ms",
    )
    list_filter = ("status", "provider", "grounded")
    search_fields = ("question", "answer", "asked_by__username")
    readonly_fields = tuple(field.name for field in AssistantQuery._meta.fields)
    inlines = (AssistantRetrievalInline, AssistantCitationInline)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AssistantFeedback)
class AssistantFeedbackAdmin(admin.ModelAdmin):
    list_display = ("query", "rating", "submitted_by", "created_at")
    list_filter = ("rating",)
    readonly_fields = tuple(field.name for field in AssistantFeedback._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(GoldenQuestion)
class GoldenQuestionAdmin(admin.ModelAdmin):
    list_display = ("question", "is_active")
    list_filter = ("is_active",)
    search_fields = ("question", "expected_answer_notes")
