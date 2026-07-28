from django.contrib import admin

from .models import (
    DimensionResultSnapshot,
    GeneralResultSnapshot,
    Indicator,
    IndicatorImportRun,
    IndicatorMeasurement,
    IndicatorMeasurementEvent,
    IndicatorVersion,
    ManagementDimension,
    ScoringPolicy,
)


@admin.register(ManagementDimension)
class ManagementDimensionAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "weight", "position", "is_active")
    list_editable = ("weight", "position", "is_active")
    ordering = ("position",)


class IndicatorVersionInline(admin.TabularInline):
    model = IndicatorVersion
    extra = 0
    can_delete = False
    fields = (
        "effective_year",
        "version",
        "status",
        "direction",
        "target",
        "warning_limit",
        "weight",
        "affects_general",
    )
    readonly_fields = fields


@admin.register(Indicator)
class IndicatorAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name",
        "dimension",
        "level",
        "responsible_actor",
        "is_active",
    )
    list_filter = ("level", "dimension", "is_active")
    search_fields = ("code", "name", "responsible_source_text")
    inlines = (IndicatorVersionInline,)


@admin.register(IndicatorVersion)
class IndicatorVersionAdmin(admin.ModelAdmin):
    list_display = (
        "indicator",
        "effective_year",
        "version",
        "status",
        "direction",
        "target",
        "weight",
        "affects_general",
    )
    list_filter = ("effective_year", "status", "direction", "affects_general")
    search_fields = ("indicator__code", "indicator__name")
    readonly_fields = ("activated_at", "source_fingerprint")

    def get_readonly_fields(self, request, obj=None):
        base_fields = tuple(super().get_readonly_fields(request, obj))
        if obj and obj.status != IndicatorVersion.Status.DRAFT:
            immutable_fields = tuple(
                field_name.removesuffix("_id")
                for field_name in IndicatorVersion.IMMUTABLE_DEFINITION_FIELDS
            )
            return tuple(dict.fromkeys(base_fields + immutable_fields))
        return base_fields


class IndicatorMeasurementEventInline(admin.TabularInline):
    model = IndicatorMeasurementEvent
    extra = 0
    can_delete = False
    readonly_fields = (
        "action",
        "from_status",
        "to_status",
        "comment",
        "acted_by",
        "snapshot",
        "created_at",
    )


@admin.register(IndicatorMeasurement)
class IndicatorMeasurementAdmin(admin.ModelAdmin):
    list_display = (
        "indicator_version",
        "period",
        "responsible_actor",
        "data_state",
        "status",
        "raw_result",
        "traffic_light",
    )
    list_filter = ("status", "data_state", "traffic_light", "period__cycle")
    search_fields = (
        "indicator_version__indicator__code",
        "indicator_version__indicator__name",
        "responsible_actor__name",
    )
    readonly_fields = (
        "raw_result",
        "normalized_score",
        "traffic_light",
        "baseline_measurement",
        "submitted_at",
        "reviewed_at",
    )
    inlines = (IndicatorMeasurementEventInline,)


@admin.register(ScoringPolicy)
class ScoringPolicyAdmin(admin.ModelAdmin):
    list_display = (
        "cycle",
        "version",
        "status",
        "minimum_coverage",
        "green_threshold",
        "yellow_threshold",
    )
    list_filter = ("status", "cycle")

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.status != ScoringPolicy.Status.DRAFT:
            return tuple(
                field_name.removesuffix("_id")
                for field_name in ScoringPolicy.IMMUTABLE_POLICY_FIELDS
            )
        return ()


class DimensionResultInline(admin.TabularInline):
    model = DimensionResultSnapshot
    extra = 0
    can_delete = False
    readonly_fields = (
        "dimension",
        "score",
        "coverage",
        "performance_band",
        "applicable_total",
        "included_total",
        "applicable_weight",
        "included_weight",
    )


@admin.register(GeneralResultSnapshot)
class GeneralResultSnapshotAdmin(admin.ModelAdmin):
    list_display = (
        "cycle",
        "version",
        "score",
        "coverage",
        "performance_band",
        "publication_status",
        "calculated_by",
        "created_at",
    )
    readonly_fields = (
        "cycle",
        "policy",
        "version",
        "score",
        "coverage",
        "performance_band",
        "publication_status",
        "strategic_total",
        "applicable_total",
        "included_total",
        "applicable_weight",
        "included_weight",
        "calculated_by",
        "created_at",
        "updated_at",
    )
    inlines = (DimensionResultInline,)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(IndicatorImportRun)
class IndicatorImportRunAdmin(admin.ModelAdmin):
    list_display = (
        "source_name",
        "effective_year",
        "dry_run",
        "status",
        "created_at",
    )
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

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
