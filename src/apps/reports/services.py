from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, time
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Avg, Count, Max
from django.utils import timezone

from apps.identity.permissions import (
    can_manage_planning,
    is_platform_admin,
    is_th_head,
    user_actor,
)
from apps.indicators.models import (
    GeneralResultSnapshot,
    IndicatorMeasurement,
    IndicatorVersion,
)
from apps.indicators.services import measurement_queryset_for
from apps.planning.models import ActivityExecution, ManagementCycle, ReportingPeriod
from apps.planning.services import execution_queryset_for, frequency_matches

from .models import PeriodicReportSnapshot

STANDARD_PERIOD_TYPES = {
    ReportingPeriod.PeriodType.MONTHLY,
    ReportingPeriod.PeriodType.QUARTERLY,
    ReportingPeriod.PeriodType.SEMIANNUAL,
    ReportingPeriod.PeriodType.ANNUAL,
}
COVERAGE_QUANTUM = Decimal("0.0000000001")
REPORT_FORMAT_VERSION = 2


def _decimal(value):
    return Decimal(str(value or 0))


def _percentage(value):
    return str((_decimal(value) * Decimal("100")).quantize(Decimal("0.01")))


def _cutoff_datetime(cutoff_date):
    return timezone.make_aware(
        datetime.combine(cutoff_date, time.max),
        timezone.get_current_timezone(),
    )


def report_snapshots_for(user):
    queryset = PeriodicReportSnapshot.objects.select_related(
        "cycle",
        "period",
        "subject_actor",
        "created_by",
        "general_result_snapshot",
    )
    if not user.is_authenticated:
        return queryset.none()
    if is_th_head(user) or is_platform_admin(user) or user.is_superuser:
        return queryset
    actor = user_actor(user)
    if actor is None or not actor.is_active:
        return queryset.none()
    return queryset.filter(
        scope=PeriodicReportSnapshot.Scope.PERSONAL,
        subject_actor=actor,
    )


def _validate_generation_access(user, scope, subject_actor):
    if not user.is_authenticated:
        raise PermissionDenied("Debe iniciar sesión.")
    if can_manage_planning(user):
        return
    actor = user_actor(user)
    if (
        actor is None
        or not actor.is_active
        or scope != PeriodicReportSnapshot.Scope.PERSONAL
        or subject_actor is None
        or subject_actor.pk != actor.pk
    ):
        raise PermissionDenied("Solo puede generar su propio informe.")


def _evidence_payload(execution, cutoff_at):
    rows = []
    items = execution.evidence_items.filter(
        is_active=True,
        created_at__lte=cutoff_at,
    ).prefetch_related("versions")
    for item in items:
        version = next(
            (candidate for candidate in item.versions.all() if candidate.created_at <= cutoff_at),
            None,
        )
        if version is None:
            continue
        rows.append(
            {
                "item_id": str(item.pk),
                "version_id": str(version.pk),
                "title": item.title,
                "version": version.version,
                "sha256": version.sha256,
                "original_filename": version.original_filename,
                "external": bool(version.external_url),
                "created_at": version.created_at.isoformat(),
            }
        )
    return rows


def _activity_rows(period, cutoff_at, subject_actor=None):
    queryset = (
        ActivityExecution.objects.filter(period=period, created_at__lte=cutoff_at)
        .select_related("activity__macroprocess", "responsible_actor")
        .prefetch_related(
            "activity__references__reference",
            "progress_reports",
            "workflow_events",
            "evidence_items__versions",
        )
        .order_by("activity__code", "responsible_actor__name")
    )
    if subject_actor is not None:
        queryset = queryset.filter(responsible_actor=subject_actor)

    rows = []
    audit_rows = []
    for execution in queryset:
        latest_report = next(
            (
                report
                for report in execution.progress_reports.all()
                if report.created_at <= cutoff_at
            ),
            None,
        )
        latest_event = next(
            (event for event in execution.workflow_events.all() if event.created_at <= cutoff_at),
            None,
        )
        status = latest_event.to_status if latest_event else ActivityExecution.Status.DRAFT
        status_label = dict(ActivityExecution.Status.choices).get(status, status)
        evidence = _evidence_payload(execution, cutoff_at)
        references = [
            {
                "kind": link.reference.kind,
                "kind_label": link.reference.get_kind_display(),
                "name": link.reference.name,
                "code": link.reference.code,
            }
            for link in execution.activity.references.all()
        ]
        related_indicator_codes = [
            reference["code"]
            for reference in references
            if reference["kind"] == "INDICATOR" and reference["code"]
        ]
        row = {
            "execution_id": str(execution.pk),
            "activity_id": str(execution.activity_id),
            "activity_code": execution.activity.code,
            "activity": execution.activity.description,
            "macroprocess": execution.activity.macroprocess.name,
            "responsible_id": str(execution.responsible_actor_id),
            "responsible": execution.responsible_actor.name,
            "status": status,
            "status_label": status_label,
            "progress": str(latest_report.progress_percentage if latest_report else 0),
            "report_version": latest_report.version if latest_report else None,
            "summary": latest_report.summary if latest_report else "",
            "risks": latest_report.risks if latest_report else "",
            "due_date": period.due_date.isoformat(),
            "evidence": evidence,
            "evidence_count": len(evidence),
            "references": references,
            "related_indicator_codes": related_indicator_codes,
            "decision_date": latest_event.created_at.isoformat() if latest_event else None,
            "decision_date_label": (
                timezone.localtime(latest_event.created_at).strftime("%d/%m/%Y %H:%M")
                if latest_event
                else None
            ),
        }
        rows.append(row)
        for reference in references:
            audit_rows.append(
                {
                    "reference_kind": reference["kind"],
                    "reference_kind_label": reference["kind_label"],
                    "reference_code": reference["code"],
                    "reference": reference["name"],
                    "activity_code": row["activity_code"],
                    "activity": row["activity"],
                    "responsible": row["responsible"],
                    "status": row["status"],
                    "status_label": row["status_label"],
                    "progress": row["progress"],
                    "evidence_count": row["evidence_count"],
                    "evidence_hashes": [item["sha256"] for item in evidence],
                    "decision_date": row["decision_date"],
                    "decision_date_label": row["decision_date_label"],
                    "related_indicator_codes": related_indicator_codes,
                }
            )
    return rows, audit_rows


def _indicator_rows(period, cutoff_at, subject_actor=None):
    versions = (
        IndicatorVersion.objects.filter(
            effective_year=period.cycle.year,
            status=IndicatorVersion.Status.ACTIVE,
            indicator__is_active=True,
        )
        .select_related("indicator__dimension", "indicator__responsible_actor")
        .prefetch_related("measurements__events")
        .order_by("indicator__dimension__position", "indicator__code")
    )
    versions = [
        version
        for version in versions
        if frequency_matches(version.frequency, period.period_type)
        and (subject_actor is None or version.indicator.responsible_actor_id == subject_actor.pk)
    ]

    rows = []
    applicable_weight = Decimal("0")
    included_weight = Decimal("0")
    for version in versions:
        measurement = next(
            (
                candidate
                for candidate in version.measurements.all()
                if candidate.period_id == period.pk and candidate.created_at <= cutoff_at
            ),
            None,
        )
        event = None
        snapshot = {}
        if measurement:
            event = next(
                (
                    candidate
                    for candidate in measurement.events.all()
                    if candidate.created_at <= cutoff_at
                ),
                None,
            )
            snapshot = event.snapshot if event else {}
        status = event.to_status if event else ""
        data_state = snapshot.get(
            "data_state",
            measurement.data_state if measurement else IndicatorMeasurement.DataState.NO_DATA,
        )
        normalized_score = snapshot.get("normalized_score")
        raw_result = snapshot.get("raw_result")
        not_applicable = (
            status == IndicatorMeasurement.Status.APPROVED
            and data_state == IndicatorMeasurement.DataState.NOT_APPLICABLE
        )
        included = (
            status == IndicatorMeasurement.Status.APPROVED
            and data_state == IndicatorMeasurement.DataState.DATA
            and normalized_score is not None
        )
        if not not_applicable:
            applicable_weight += version.weight
        if included:
            included_weight += version.weight

        if measurement is None:
            exclusion_reason = "Sin medición"
        elif status != IndicatorMeasurement.Status.APPROVED:
            status_label = dict(IndicatorMeasurement.Status.choices).get(status, "sin decisión")
            exclusion_reason = f"Medición {status_label.lower()}"
        elif data_state == IndicatorMeasurement.DataState.NOT_APPLICABLE:
            exclusion_reason = "No aplica"
        elif data_state == IndicatorMeasurement.DataState.NO_DATA:
            exclusion_reason = "Sin dato"
        elif normalized_score is None:
            exclusion_reason = "Sin base para normalizar"
        else:
            exclusion_reason = ""

        display_result = None
        if raw_result is not None:
            display_result = Decimal(raw_result)
            if version.unit == "%":
                display_result *= Decimal("100")
        rows.append(
            {
                "indicator_version_id": str(version.pk),
                "indicator_code": version.indicator.code,
                "indicator": version.indicator.name,
                "dimension": version.indicator.dimension.name,
                "level": version.indicator.level,
                "level_label": version.indicator.get_level_display(),
                "macroprocess": version.indicator.macroprocess_name,
                "responsible": (
                    version.indicator.responsible_actor.name
                    if version.indicator.responsible_actor
                    else "Sin asignar"
                ),
                "formula_version": version.version,
                "unit": version.unit,
                "status": status,
                "status_label": dict(IndicatorMeasurement.Status.choices).get(
                    status, "Sin medición"
                ),
                "data_state": data_state,
                "data_state_label": dict(IndicatorMeasurement.DataState.choices).get(
                    data_state, data_state
                ),
                "result": str(display_result) if display_result is not None else None,
                "normalized_score": normalized_score,
                "traffic_light": snapshot.get(
                    "traffic_light",
                    measurement.traffic_light if measurement else "NO_DATA",
                ),
                "traffic_light_label": dict(IndicatorMeasurement.TrafficLight.choices).get(
                    snapshot.get(
                        "traffic_light",
                        measurement.traffic_light if measurement else "NO_DATA",
                    ),
                    "Sin dato",
                ),
                "included": included,
                "exclusion_reason": exclusion_reason,
                "weight": str(version.weight),
            }
        )
    coverage = included_weight / applicable_weight if applicable_weight else Decimal("0")
    return rows, coverage


def _group_activity_rows(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[row[key]].append(row)
    result = []
    for label, entries in sorted(groups.items()):
        approved = sum(
            item["status"] in {ActivityExecution.Status.APPROVED, ActivityExecution.Status.CLOSED}
            for item in entries
        )
        progress = sum((_decimal(item["progress"]) for item in entries), Decimal("0"))
        result.append(
            {
                "label": label,
                "total": len(entries),
                "approved": approved,
                "average_progress": str(
                    (progress / len(entries)).quantize(Decimal("0.01")) if entries else Decimal("0")
                ),
            }
        )
    return result


def _group_indicator_rows(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["dimension"]].append(row)
    result = []
    for label, entries in sorted(groups.items()):
        included = [item for item in entries if item["included"]]
        scores = [_decimal(item["normalized_score"]) for item in included]
        result.append(
            {
                "label": label,
                "total": len(entries),
                "included": len(included),
                "average_score": (
                    str((sum(scores, Decimal("0")) / len(scores)).quantize(Decimal("0.0001")))
                    if scores
                    else None
                ),
            }
        )
    return result


def build_report_payload(period, cutoff_date, *, subject_actor=None):
    if period.period_type not in STANDARD_PERIOD_TYPES:
        raise ValidationError(
            "Solo se generan informes mensuales, trimestrales, semestrales o anuales."
        )
    if cutoff_date < period.start_date or cutoff_date > period.cycle.end_date:
        raise ValidationError("La fecha de corte debe pertenecer al intervalo permitido.")
    cutoff_at = _cutoff_datetime(cutoff_date)
    activity_rows, audit_rows = _activity_rows(period, cutoff_at, subject_actor)
    indicator_rows, indicator_coverage = _indicator_rows(period, cutoff_at, subject_actor)
    indicators_by_code = {row["indicator_code"]: row for row in indicator_rows}
    for audit_row in audit_rows:
        audit_row["indicator_results"] = [
            {
                "code": code,
                "result": indicators_by_code[code]["result"],
                "unit": indicators_by_code[code]["unit"],
                "traffic_light": indicators_by_code[code]["traffic_light"],
                "traffic_light_label": indicators_by_code[code]["traffic_light_label"],
                "status_label": indicators_by_code[code]["status_label"],
            }
            for code in audit_row["related_indicator_codes"]
            if code in indicators_by_code
        ]

    activity_statuses = Counter(row["status"] for row in activity_rows)
    approved_activities = sum(
        activity_statuses[status]
        for status in (ActivityExecution.Status.APPROVED, ActivityExecution.Status.CLOSED)
    )
    activity_coverage = (
        Decimal(approved_activities) / Decimal(len(activity_rows))
        if activity_rows
        else Decimal("0")
    )
    coverage = indicator_coverage if indicator_rows else activity_coverage
    excluded_indicators = [row for row in indicator_rows if not row["included"]]
    excluded_activities = [
        row
        for row in activity_rows
        if row["status"] not in {ActivityExecution.Status.APPROVED, ActivityExecution.Status.CLOSED}
    ]
    latest_general = (
        GeneralResultSnapshot.objects.filter(
            cycle=period.cycle,
            created_at__lte=cutoff_at,
        )
        .prefetch_related("dimension_results__dimension")
        .first()
    )
    general_result = None
    if latest_general:
        general_result = {
            "snapshot_id": str(latest_general.pk),
            "version": latest_general.version,
            "score_percent": (
                str(latest_general.score_percent.quantize(Decimal("0.01")))
                if latest_general.score is not None
                else None
            ),
            "coverage_percent": str(latest_general.coverage_percent.quantize(Decimal("0.01"))),
            "publication_status": latest_general.publication_status,
            "publication_status_label": latest_general.get_publication_status_display(),
            "performance_band": latest_general.performance_band,
            "performance_band_label": latest_general.get_performance_band_display(),
            "dimensions": [
                {
                    "name": result.dimension.name,
                    "score_percent": (
                        str(result.score_percent.quantize(Decimal("0.01")))
                        if result.score is not None
                        else None
                    ),
                    "coverage_percent": str(result.coverage_percent.quantize(Decimal("0.01"))),
                    "performance_band": result.performance_band,
                }
                for result in latest_general.dimension_results.all()
            ],
        }

    progress_total = sum((_decimal(row["progress"]) for row in activity_rows), Decimal("0"))
    average_progress = (
        progress_total / Decimal(len(activity_rows)) if activity_rows else Decimal("0")
    )
    return (
        {
            "format_version": REPORT_FORMAT_VERSION,
            "metadata": {
                "cycle_id": str(period.cycle_id),
                "year": period.cycle.year,
                "period_id": str(period.pk),
                "period": period.name,
                "period_type": period.period_type,
                "period_type_label": period.get_period_type_display(),
                "period_start": period.start_date.isoformat(),
                "period_end": period.end_date.isoformat(),
                "cutoff_date": cutoff_date.isoformat(),
                "scope": (
                    PeriodicReportSnapshot.Scope.PERSONAL
                    if subject_actor
                    else PeriodicReportSnapshot.Scope.ORGANIZATION
                ),
                "subject_actor_id": str(subject_actor.pk) if subject_actor else None,
                "subject_actor": subject_actor.name if subject_actor else None,
            },
            "summary": {
                "activity_total": len(activity_rows),
                "approved_activities": approved_activities,
                "activity_coverage_percent": _percentage(activity_coverage),
                "average_progress": str(average_progress.quantize(Decimal("0.01"))),
                "evidence_total": sum(row["evidence_count"] for row in activity_rows),
                "indicator_total": len(indicator_rows),
                "included_indicators": sum(row["included"] for row in indicator_rows),
                "indicator_coverage_percent": _percentage(indicator_coverage),
                "coverage_percent": _percentage(coverage),
                "excluded_total": len(excluded_activities) + len(excluded_indicators),
                "activity_statuses": dict(activity_statuses),
                "indicator_traffic_lights": dict(
                    Counter(row["traffic_light"] for row in indicator_rows)
                ),
            },
            "activities": activity_rows,
            "indicators": indicator_rows,
            "audit_trail": audit_rows,
            "groupings": {
                "people": _group_activity_rows(activity_rows, "responsible"),
                "macroprocesses": _group_activity_rows(activity_rows, "macroprocess"),
                "dimensions": _group_indicator_rows(indicator_rows),
            },
            "exclusions": {
                "activities": [
                    {
                        "code": row["activity_code"],
                        "reason": row["status_label"],
                    }
                    for row in excluded_activities
                ],
                "indicators": [
                    {
                        "code": row["indicator_code"],
                        "reason": row["exclusion_reason"],
                    }
                    for row in excluded_indicators
                ],
            },
            "general_result": general_result,
        },
        latest_general,
        coverage,
    )


@transaction.atomic
def generate_periodic_report(
    period,
    cutoff_date,
    user,
    *,
    scope=PeriodicReportSnapshot.Scope.ORGANIZATION,
    subject_actor=None,
):
    _validate_generation_access(user, scope, subject_actor)
    if scope == PeriodicReportSnapshot.Scope.ORGANIZATION:
        subject_actor = None
    elif subject_actor is None:
        raise ValidationError("El informe personal requiere una persona.")
    ManagementCycle.objects.select_for_update().get(pk=period.cycle_id)
    payload, general_snapshot, coverage = build_report_payload(
        period,
        cutoff_date,
        subject_actor=subject_actor,
    )
    version_filter = {
        "cycle": period.cycle,
        "period": period,
        "scope": scope,
        "subject_actor": subject_actor,
    }
    version = (
        PeriodicReportSnapshot.objects.filter(**version_filter).aggregate(maximum=Max("version"))[
            "maximum"
        ]
        or 0
    ) + 1
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    report = PeriodicReportSnapshot(
        cycle=period.cycle,
        period=period,
        report_type=period.period_type,
        scope=scope,
        subject_actor=subject_actor,
        cutoff_date=cutoff_date,
        version=version,
        format_version=payload["format_version"],
        coverage=coverage.quantize(COVERAGE_QUANTUM),
        excluded_total=payload["summary"]["excluded_total"],
        activity_total=payload["summary"]["activity_total"],
        indicator_total=payload["summary"]["indicator_total"],
        general_result_snapshot=general_snapshot,
        payload=payload,
        payload_sha256=hashlib.sha256(canonical).hexdigest(),
        created_by=user,
    )
    report.full_clean()
    report.save()
    return report


def build_dashboard(cycle, user):
    executions = execution_queryset_for(user).filter(period__cycle=cycle)
    measurements = measurement_queryset_for(user).filter(period__cycle=cycle)
    status_counts = {
        item["status"]: item["total"]
        for item in executions.values("status").annotate(total=Count("id"))
    }
    execution_total = sum(status_counts.values())
    approved_total = sum(
        status_counts.get(status, 0)
        for status in (ActivityExecution.Status.APPROVED, ActivityExecution.Status.CLOSED)
    )
    today = timezone.localdate()
    overdue = (
        executions.filter(period__due_date__lt=today)
        .exclude(status__in=(ActivityExecution.Status.APPROVED, ActivityExecution.Status.CLOSED))
        .count()
    )
    average = executions.aggregate(value=Avg("progress_percentage"))["value"] or Decimal("0")
    measurement_total = measurements.count()
    approved_measurements = measurements.filter(
        status=IndicatorMeasurement.Status.APPROVED,
        data_state=IndicatorMeasurement.DataState.DATA,
    ).count()
    general = cycle.general_result_snapshots.first() if can_manage_planning(user) else None
    people = []
    if can_manage_planning(user):
        people = list(
            executions.values("responsible_actor__name")
            .annotate(total=Count("id"), average=Avg("progress_percentage"))
            .order_by("responsible_actor__name")
        )
    return {
        "execution_total": execution_total,
        "approved_total": approved_total,
        "overdue_total": overdue,
        "average_progress": average,
        "measurement_total": measurement_total,
        "approved_measurements": approved_measurements,
        "general_result": general,
        "people": people,
    }
