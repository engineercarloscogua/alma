from django.contrib import admin

from .models import EvidenceItem, EvidenceVersion


class EvidenceVersionInline(admin.TabularInline):
    model = EvidenceVersion
    extra = 0
    readonly_fields = (
        "version",
        "file",
        "external_url",
        "original_filename",
        "mime_type",
        "size_bytes",
        "sha256",
        "notes",
        "uploaded_by",
        "created_at",
    )
    can_delete = False


@admin.register(EvidenceItem)
class EvidenceItemAdmin(admin.ModelAdmin):
    list_display = ("title", "execution", "created_by", "is_active", "created_at")
    search_fields = ("title", "execution__activity__code")
    inlines = (EvidenceVersionInline,)


@admin.register(EvidenceVersion)
class EvidenceVersionAdmin(admin.ModelAdmin):
    list_display = ("item", "version", "original_filename", "uploaded_by", "created_at")
    readonly_fields = (
        "item",
        "version",
        "file",
        "external_url",
        "original_filename",
        "mime_type",
        "size_bytes",
        "sha256",
        "notes",
        "uploaded_by",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
