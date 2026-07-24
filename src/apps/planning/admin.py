from django.contrib import admin

from .models import ActivityExecution, ManagementCycle, ProgressReport, ReportingPeriod


@admin.register(ManagementCycle)
class ManagementCycleAdmin(admin.ModelAdmin):
    list_display = ("year", "name", "status", "start_date", "end_date")
    list_filter = ("status",)


@admin.register(ReportingPeriod)
class ReportingPeriodAdmin(admin.ModelAdmin):
    list_display = ("name", "cycle", "period_type", "due_date", "status")
    list_filter = ("cycle", "period_type", "status")


@admin.register(ActivityExecution)
class ActivityExecutionAdmin(admin.ModelAdmin):
    list_display = (
        "activity",
        "period",
        "responsible_actor",
        "status",
        "progress_percentage",
    )
    list_filter = ("status", "period__cycle")
    search_fields = ("activity__code", "activity__description", "responsible_actor__name")
    readonly_fields = ("submitted_at", "reviewed_at")


@admin.register(ProgressReport)
class ProgressReportAdmin(admin.ModelAdmin):
    list_display = ("execution", "version", "progress_percentage", "reported_by", "created_at")
    readonly_fields = (
        "execution",
        "version",
        "progress_percentage",
        "summary",
        "risks",
        "next_steps",
        "reported_by",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
