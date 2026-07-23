from django.contrib import admin

from .models import (
    ActivityReference,
    MatrixImportIssue,
    MatrixImportRun,
    ResponsibilityActivity,
    ResponsibilityAssignment,
)


class ActivityReferenceInline(admin.TabularInline):
    model = ActivityReference
    extra = 0


class ResponsibilityAssignmentInline(admin.TabularInline):
    model = ResponsibilityAssignment
    extra = 0


@admin.register(ResponsibilityActivity)
class ResponsibilityActivityAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "macroprocess",
        "effective_year",
        "information_classification",
        "lifecycle_status",
    )
    list_filter = (
        "effective_year",
        "lifecycle_status",
        "information_classification",
        "macroprocess",
    )
    search_fields = ("code", "description", "observations")
    readonly_fields = ("source_row_number", "source_payload")
    inlines = (ResponsibilityAssignmentInline, ActivityReferenceInline)


@admin.register(ResponsibilityAssignment)
class ResponsibilityAssignmentAdmin(admin.ModelAdmin):
    list_display = ("activity", "role", "actor", "effective_year", "status")
    list_filter = ("role", "effective_year", "status")
    search_fields = ("activity__code", "activity__description", "actor__name", "source_label")


@admin.register(MatrixImportRun)
class MatrixImportRunAdmin(admin.ModelAdmin):
    list_display = ("source_name", "effective_year", "dry_run", "status", "created_at")
    list_filter = ("effective_year", "dry_run", "status")
    search_fields = ("source_name", "source_sha256")
    readonly_fields = (
        "source_name",
        "source_path",
        "source_sha256",
        "effective_year",
        "dry_run",
        "status",
        "counters",
        "summary",
        "created_at",
        "updated_at",
    )


@admin.register(MatrixImportIssue)
class MatrixImportIssueAdmin(admin.ModelAdmin):
    list_display = ("severity", "issue_code", "sheet_name", "row_number", "record_code")
    list_filter = ("severity", "sheet_name", "issue_code")
    search_fields = ("record_code", "message", "raw_value")
    readonly_fields = (
        "run",
        "severity",
        "issue_code",
        "sheet_name",
        "row_number",
        "record_code",
        "field_name",
        "message",
        "raw_value",
        "created_at",
        "updated_at",
    )
