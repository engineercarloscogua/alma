from django.contrib import admin

from .models import (
    ActivityExecution,
    AnnualActivityPlan,
    AnnualPlanChange,
    ManagementCycle,
    ProgressReport,
    ReportingPeriod,
)


@admin.register(ManagementCycle)
class ManagementCycleAdmin(admin.ModelAdmin):
    list_display = (
        "year",
        "name",
        "status",
        "start_date",
        "end_date",
        "cloned_from",
        "activated_at",
    )
    list_filter = ("status",)


@admin.register(ReportingPeriod)
class ReportingPeriodAdmin(admin.ModelAdmin):
    list_display = ("name", "cycle", "period_type", "due_date", "status")
    list_filter = ("cycle", "period_type", "status")


@admin.register(AnnualActivityPlan)
class AnnualActivityPlanAdmin(admin.ModelAdmin):
    list_display = (
        "activity",
        "cycle",
        "responsible_actor",
        "inclusion_status",
        "execution_frequency",
        "monitoring_frequency",
    )
    list_filter = (
        "cycle",
        "inclusion_status",
        "execution_frequency",
        "monitoring_frequency",
    )
    search_fields = (
        "activity__code",
        "activity__description",
        "responsible_actor__name",
    )
    readonly_fields = ("source_plan", "created_by", "updated_by")


@admin.register(AnnualPlanChange)
class AnnualPlanChangeAdmin(admin.ModelAdmin):
    list_display = ("plan_item", "action", "changed_by", "created_at")
    list_filter = ("action", "plan_item__cycle")
    search_fields = ("plan_item__activity__code", "reason", "changed_by__username")
    readonly_fields = (
        "plan_item",
        "action",
        "before_snapshot",
        "after_snapshot",
        "reason",
        "changed_by",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ActivityExecution)
class ActivityExecutionAdmin(admin.ModelAdmin):
    list_display = (
        "activity",
        "plan_item",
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
