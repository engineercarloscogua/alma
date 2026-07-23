from django.contrib import admin

from .models import GovernanceReference, SourceDocument, SourceRequirement


@admin.register(GovernanceReference)
class GovernanceReferenceAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "code", "is_active")
    list_filter = ("kind", "is_active")
    search_fields = ("name", "code")
    readonly_fields = ("normalized_name", "fingerprint")


@admin.register(SourceDocument)
class SourceDocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "kind", "reference_code", "source_year")
    list_filter = ("kind", "source_year")
    search_fields = ("title", "reference_code", "source_path")
    readonly_fields = ("source_fingerprint",)


@admin.register(SourceRequirement)
class SourceRequirementAdmin(admin.ModelAdmin):
    list_display = ("code", "kind", "responsible_actor", "macroprocess", "effective_year")
    list_filter = ("kind", "effective_year", "is_active")
    search_fields = ("code", "description", "responsible_actor__name")
