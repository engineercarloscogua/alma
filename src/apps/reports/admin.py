from django.contrib import admin

from .models import PeriodicReportSnapshot, ReportAccessEvent


@admin.register(PeriodicReportSnapshot)
class PeriodicReportSnapshotAdmin(admin.ModelAdmin):
    list_display = (
        "cycle",
        "period",
        "report_type",
        "scope",
        "subject_actor",
        "cutoff_date",
        "version",
        "coverage",
        "created_by",
    )
    list_filter = ("report_type", "scope", "cycle")
    search_fields = (
        "period__name",
        "subject_actor__name",
        "payload_sha256",
        "created_by__username",
    )
    readonly_fields = (
        "cycle",
        "period",
        "report_type",
        "scope",
        "subject_actor",
        "cutoff_date",
        "version",
        "format_version",
        "coverage",
        "excluded_total",
        "activity_total",
        "indicator_total",
        "general_result_snapshot",
        "payload",
        "payload_sha256",
        "created_by",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ReportAccessEvent)
class ReportAccessEventAdmin(admin.ModelAdmin):
    list_display = ("report", "action", "acted_by", "created_at")
    list_filter = ("action",)
    readonly_fields = ("report", "action", "acted_by", "metadata", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
