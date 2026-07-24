from django.contrib import admin

from .models import WorkflowEvent


@admin.register(WorkflowEvent)
class WorkflowEventAdmin(admin.ModelAdmin):
    list_display = ("execution", "action", "acted_by", "created_at")
    list_filter = ("action", "created_at")
    search_fields = ("execution__activity__code", "comment")
    readonly_fields = (
        "execution",
        "action",
        "from_status",
        "to_status",
        "comment",
        "acted_by",
        "report_version",
        "evidence_count",
        "metadata",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
