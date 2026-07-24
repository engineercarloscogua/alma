from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max

from apps.identity.permissions import (
    can_manage_planning,
    is_platform_admin,
    is_th_head,
    user_actor,
)
from apps.responsibilities.models import ResponsibilityActivity, ResponsibilityAssignment

from .models import ActivityExecution, ProgressReport, ReportingPeriod


def execution_queryset_for(user):
    queryset = ActivityExecution.objects.select_related(
        "activity", "period", "period__cycle", "responsible_actor"
    )
    if not user.is_authenticated:
        return queryset.none()
    if is_th_head(user) or is_platform_admin(user) or user.is_superuser:
        return queryset
    actor = user_actor(user)
    return (
        queryset.filter(responsible_actor=actor)
        if actor is not None and actor.is_active
        else queryset.none()
    )


def can_edit_execution(user, execution):
    actor = user_actor(user)
    return bool(
        user.is_authenticated
        and actor
        and actor.is_active
        and actor.pk == execution.responsible_actor_id
        and execution.status in (ActivityExecution.Status.DRAFT, ActivityExecution.Status.RETURNED)
        and execution.period.status == ReportingPeriod.Status.OPEN
    )


def _frequency_matches(frequency: str, period_type: str) -> bool:
    normalized = (frequency or "").strip().lower()
    if period_type == ReportingPeriod.PeriodType.CUSTOM:
        return True
    terms = {
        ReportingPeriod.PeriodType.MONTHLY: ("mensual", "mes"),
        ReportingPeriod.PeriodType.QUARTERLY: ("trimestral", "trimestre"),
        ReportingPeriod.PeriodType.SEMIANNUAL: ("semestral", "semestre"),
        ReportingPeriod.PeriodType.ANNUAL: ("anual", "año"),
    }
    return any(term in normalized for term in terms.get(period_type, ()))


@transaction.atomic
def schedule_period(period, user):
    if not can_manage_planning(user):
        raise PermissionDenied("No tiene permiso para programar seguimientos.")
    if period.status != ReportingPeriod.Status.OPEN:
        raise ValidationError("El periodo está cerrado.")
    if period.cycle.status == period.cycle.Status.CLOSED:
        raise ValidationError("El ciclo de gestión está cerrado.")

    assignments = (
        ResponsibilityAssignment.objects.select_related("activity", "actor")
        .filter(
            activity__effective_year=period.cycle.year,
            effective_year=period.cycle.year,
            role=ResponsibilityAssignment.Role.RESPONSIBLE,
            actor__is_active=True,
        )
        .exclude(activity__lifecycle_status=ResponsibilityActivity.LifecycleStatus.RETIRED)
        .exclude(status=ResponsibilityAssignment.Status.CLOSED)
    )
    created = 0
    existing = 0
    for assignment in assignments:
        if not _frequency_matches(assignment.activity.frequency, period.period_type):
            continue
        _, was_created = ActivityExecution.objects.get_or_create(
            activity=assignment.activity,
            period=period,
            responsible_actor=assignment.actor,
            defaults={"created_by": user, "updated_by": user},
        )
        created += int(was_created)
        existing += int(not was_created)
    return created, existing


@transaction.atomic
def create_progress_report(execution, user, **data):
    execution = (
        ActivityExecution.objects.select_for_update()
        .select_related("period", "responsible_actor")
        .get(pk=execution.pk)
    )
    if not can_edit_execution(user, execution):
        raise PermissionDenied("No puede reportar avance en este seguimiento.")

    next_version = (
        execution.progress_reports.aggregate(maximum=Max("version"))["maximum"] or 0
    ) + 1
    report = ProgressReport(
        execution=execution,
        version=next_version,
        reported_by=user,
        **data,
    )
    report.full_clean()
    report.save()
    execution.progress_percentage = report.progress_percentage
    execution.updated_by = user
    execution.save(update_fields=("progress_percentage", "updated_by", "updated_at"))

    from apps.approvals.models import WorkflowEvent

    WorkflowEvent.objects.create(
        execution=execution,
        action=WorkflowEvent.Action.DRAFT_SAVED,
        from_status=execution.status,
        to_status=execution.status,
        acted_by=user,
        report_version=report.version,
        evidence_count=execution.evidence_items.filter(is_active=True).count(),
    )
    return report
