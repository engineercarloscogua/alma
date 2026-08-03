from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.identity.permissions import (
    can_manage_planning,
    is_platform_admin,
    is_th_head,
    user_actor,
)
from apps.responsibilities.models import ResponsibilityActivity, ResponsibilityAssignment

from .models import (
    ActivityExecution,
    AnnualActivityPlan,
    AnnualPlanChange,
    ManagementCycle,
    ProgressReport,
    ReportingPeriod,
)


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


def frequency_matches(frequency: str, period_type: str) -> bool:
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


def infer_execution_frequency(frequency: str) -> str:
    normalized = (frequency or "").strip().lower()
    mappings = (
        (("mensual", "cada mes"), AnnualActivityPlan.ExecutionFrequency.MONTHLY),
        (("trimestral",), AnnualActivityPlan.ExecutionFrequency.QUARTERLY),
        (("semestral",), AnnualActivityPlan.ExecutionFrequency.SEMIANNUAL),
        (("continu", "permanente", "cotidiana"), AnnualActivityPlan.ExecutionFrequency.CONTINUOUS),
        (("demanda", "cuando se requiera"), AnnualActivityPlan.ExecutionFrequency.ON_DEMAND),
        (("una vez", "única", "unica"), AnnualActivityPlan.ExecutionFrequency.ONCE),
        (("anual",), AnnualActivityPlan.ExecutionFrequency.ANNUAL),
    )
    for terms, value in mappings:
        if any(term in normalized for term in terms):
            return value
    return AnnualActivityPlan.ExecutionFrequency.CUSTOM


def infer_monitoring_frequency(frequency: str) -> str:
    execution_frequency = infer_execution_frequency(frequency)
    mappings = {
        AnnualActivityPlan.ExecutionFrequency.MONTHLY: (
            AnnualActivityPlan.MonitoringFrequency.MONTHLY
        ),
        AnnualActivityPlan.ExecutionFrequency.QUARTERLY: (
            AnnualActivityPlan.MonitoringFrequency.QUARTERLY
        ),
        AnnualActivityPlan.ExecutionFrequency.SEMIANNUAL: (
            AnnualActivityPlan.MonitoringFrequency.SEMIANNUAL
        ),
        AnnualActivityPlan.ExecutionFrequency.ANNUAL: (
            AnnualActivityPlan.MonitoringFrequency.ANNUAL
        ),
        AnnualActivityPlan.ExecutionFrequency.ONCE: (
            AnnualActivityPlan.MonitoringFrequency.MILESTONE
        ),
        AnnualActivityPlan.ExecutionFrequency.CONTINUOUS: (
            AnnualActivityPlan.MonitoringFrequency.MONTHLY
        ),
        AnnualActivityPlan.ExecutionFrequency.ON_DEMAND: (
            AnnualActivityPlan.MonitoringFrequency.ON_DEMAND
        ),
        AnnualActivityPlan.ExecutionFrequency.CUSTOM: (
            AnnualActivityPlan.MonitoringFrequency.CUSTOM
        ),
    }
    return mappings[execution_frequency]


def _plan_snapshot(plan_item: AnnualActivityPlan) -> dict:
    return {
        "activity_id": str(plan_item.activity_id),
        "activity_code": plan_item.activity.code,
        "responsible_actor_id": (
            str(plan_item.responsible_actor_id) if plan_item.responsible_actor_id else None
        ),
        "responsible_actor_name": (
            plan_item.responsible_actor.name if plan_item.responsible_actor_id else None
        ),
        "inclusion_status": plan_item.inclusion_status,
        "inclusion_status_label": plan_item.get_inclusion_status_display(),
        "execution_frequency": plan_item.execution_frequency,
        "execution_frequency_label": plan_item.get_execution_frequency_display(),
        "monitoring_frequency": plan_item.monitoring_frequency,
        "monitoring_frequency_label": plan_item.get_monitoring_frequency_display(),
        "planned_start_date": (
            plan_item.planned_start_date.isoformat() if plan_item.planned_start_date else None
        ),
        "planned_end_date": (
            plan_item.planned_end_date.isoformat() if plan_item.planned_end_date else None
        ),
        "target_date": plan_item.target_date.isoformat() if plan_item.target_date else None,
    }


def _record_plan_change(
    plan_item: AnnualActivityPlan,
    user,
    *,
    action: str,
    reason: str,
    before: dict | None = None,
    after_extra: dict | None = None,
):
    after = _plan_snapshot(plan_item)
    if after_extra:
        after.update(after_extra)
    return AnnualPlanChange.objects.create(
        plan_item=plan_item,
        action=action,
        before_snapshot=before or {},
        after_snapshot=after,
        reason=" ".join(reason.split()),
        changed_by=user,
    )


@transaction.atomic
def create_management_cycle_from_catalog(
    *,
    year: int,
    name: str,
    user,
) -> tuple[ManagementCycle, dict[str, int]]:
    if not can_manage_planning(user):
        raise PermissionDenied("No tiene permiso para crear el plan desde el catálogo.")
    if not 2000 <= year <= 2100:
        raise ValidationError("La vigencia debe estar entre 2000 y 2100.")
    if ManagementCycle.objects.filter(year=year).exists():
        raise ValidationError("Ya existe un ciclo para la vigencia indicada.")

    activities = list(
        ResponsibilityActivity.objects.filter(effective_year=year)
        .exclude(lifecycle_status=ResponsibilityActivity.LifecycleStatus.RETIRED)
        .order_by("code")
    )
    if not activities:
        raise ValidationError("No existen actividades importadas para la vigencia.")

    assignments = (
        ResponsibilityAssignment.objects.filter(
            activity__in=activities,
            effective_year=year,
            role=ResponsibilityAssignment.Role.RESPONSIBLE,
            actor__is_active=True,
        )
        .exclude(status=ResponsibilityAssignment.Status.CLOSED)
        .select_related("activity", "actor")
        .order_by("activity__code", "-is_primary", "position", "actor__name")
    )
    responsibles_by_activity = {}
    responsible_counts = {}
    for assignment in assignments:
        responsible_counts[assignment.activity_id] = (
            responsible_counts.get(assignment.activity_id, 0) + 1
        )
        responsibles_by_activity.setdefault(assignment.activity_id, assignment.actor)

    missing_codes = [
        activity.code for activity in activities if activity.pk not in responsibles_by_activity
    ]
    if missing_codes:
        preview = ", ".join(missing_codes[:10])
        raise ValidationError(
            f"Existen {len(missing_codes)} actividades sin responsable R: {preview}."
        )

    cycle = ManagementCycle.objects.create(
        year=year,
        name=name.strip() or f"Gestión TH {year}",
        status=ManagementCycle.Status.DRAFT,
        created_by=user,
    )
    period_templates = [
        (ReportingPeriod.PeriodType.MONTHLY, index, f"Mes {index} · {year}")
        for index in range(1, 13)
    ]
    period_templates += [
        (ReportingPeriod.PeriodType.QUARTERLY, index, f"Trimestre {index} · {year}")
        for index in range(1, 5)
    ]
    period_templates += [
        (ReportingPeriod.PeriodType.SEMIANNUAL, index, f"Semestre {index} · {year}")
        for index in range(1, 3)
    ]
    period_templates += [
        (ReportingPeriod.PeriodType.ANNUAL, 1, f"Anual · {year}"),
        (ReportingPeriod.PeriodType.CUSTOM, 1, f"Hitos y eventos · {year}"),
    ]
    ReportingPeriod.objects.bulk_create(
        [
            ReportingPeriod(
                cycle=cycle,
                period_type=period_type,
                sequence=sequence,
                name=period_name,
                status=ReportingPeriod.Status.DRAFT,
            )
            for period_type, sequence, period_name in period_templates
        ]
    )

    reason = (
        f"Carga inicial del plan {year} desde la matriz institucional validada; "
        "fechas pendientes de concertación."
    )
    for activity in activities:
        plan_item = AnnualActivityPlan.objects.create(
            cycle=cycle,
            activity=activity,
            responsible_actor=responsibles_by_activity[activity.pk],
            execution_frequency=infer_execution_frequency(activity.frequency),
            monitoring_frequency=infer_monitoring_frequency(activity.frequency),
            change_reason=reason,
            created_by=user,
            updated_by=user,
        )
        _record_plan_change(
            plan_item,
            user,
            action=AnnualPlanChange.Action.CREATED,
            reason=reason,
        )
    return cycle, {
        "activities": len(activities),
        "periods": len(period_templates),
        "co_responsible_activities": sum(count > 1 for count in responsible_counts.values()),
    }


def cycle_readiness_issues(cycle: ManagementCycle) -> list[str]:
    issues = []
    try:
        cycle.full_clean()
    except ValidationError as exc:
        issues.extend(exc.messages)
    if not cycle.start_date or not cycle.end_date:
        issues.append("Complete las fechas inicial y final del ciclo.")
    periods = list(cycle.periods.all())
    if not periods:
        issues.append("Defina al menos un periodo de seguimiento.")
    for period in periods:
        if not period.start_date or not period.end_date or not period.due_date:
            issues.append(f"Complete las fechas del periodo «{period.name}».")
            continue
        try:
            period.full_clean()
        except ValidationError as exc:
            issues.extend(f"{period.name}: {message}" for message in exc.messages)
    included = list(
        cycle.activity_plans.filter(
            inclusion_status=AnnualActivityPlan.InclusionStatus.INCLUDED
        ).select_related("activity", "responsible_actor")
    )
    if not included:
        issues.append("Incluya al menos una actividad en el plan anual.")
    for item in included:
        missing = []
        if not item.responsible_actor_id:
            missing.append("responsable")
        if not item.planned_start_date:
            missing.append("inicio")
        if not item.planned_end_date:
            missing.append("fin")
        if not item.target_date:
            missing.append("fecha objetivo")
        if missing:
            issues.append(f"{item.activity.code}: falta {', '.join(missing)}.")
        elif not item.responsible_actor.is_active:
            issues.append(f"{item.activity.code}: el responsable no está activo.")
        if item.activity.lifecycle_status == ResponsibilityActivity.LifecycleStatus.RETIRED:
            issues.append(
                f"{item.activity.code}: la actividad está retirada del catálogo permanente."
            )
        try:
            item.full_clean()
        except ValidationError as exc:
            issues.extend(f"{item.activity.code}: {message}" for message in exc.messages)
        compatible_period_type = {
            AnnualActivityPlan.MonitoringFrequency.MONTHLY: ReportingPeriod.PeriodType.MONTHLY,
            AnnualActivityPlan.MonitoringFrequency.QUARTERLY: (
                ReportingPeriod.PeriodType.QUARTERLY
            ),
            AnnualActivityPlan.MonitoringFrequency.SEMIANNUAL: (
                ReportingPeriod.PeriodType.SEMIANNUAL
            ),
            AnnualActivityPlan.MonitoringFrequency.ANNUAL: ReportingPeriod.PeriodType.ANNUAL,
            AnnualActivityPlan.MonitoringFrequency.MILESTONE: ReportingPeriod.PeriodType.CUSTOM,
            AnnualActivityPlan.MonitoringFrequency.ON_DEMAND: ReportingPeriod.PeriodType.CUSTOM,
            AnnualActivityPlan.MonitoringFrequency.CUSTOM: ReportingPeriod.PeriodType.CUSTOM,
        }[item.monitoring_frequency]
        if not any(period.period_type == compatible_period_type for period in periods):
            issues.append(
                f"{item.activity.code}: no existe un periodo compatible con su "
                f"seguimiento {item.get_monitoring_frequency_display().lower()}."
            )
    return list(dict.fromkeys(issues))


@transaction.atomic
def clone_management_cycle(
    source_cycle: ManagementCycle,
    *,
    target_year: int,
    name: str,
    user,
) -> ManagementCycle:
    if not can_manage_planning(user):
        raise PermissionDenied("No tiene permiso para clonar ciclos.")
    if source_cycle.status == ManagementCycle.Status.DRAFT:
        raise ValidationError("Active o cierre el ciclo de origen antes de clonarlo.")
    if not 2000 <= target_year <= 2100:
        raise ValidationError("La vigencia debe estar entre 2000 y 2100.")
    if ManagementCycle.objects.filter(year=target_year).exists():
        raise ValidationError("Ya existe un ciclo para la vigencia indicada.")
    if target_year <= source_cycle.year:
        raise ValidationError("La nueva vigencia debe ser posterior al ciclo de origen.")

    target = ManagementCycle.objects.create(
        year=target_year,
        name=name.strip() or f"Gestión {target_year}",
        status=ManagementCycle.Status.DRAFT,
        cloned_from=source_cycle,
        created_by=user,
    )
    for period in source_cycle.periods.order_by("start_date", "sequence"):
        ReportingPeriod.objects.create(
            cycle=target,
            period_type=period.period_type,
            sequence=period.sequence,
            name=period.name.replace(str(source_cycle.year), str(target_year)),
            status=ReportingPeriod.Status.DRAFT,
        )

    source_plans = list(source_cycle.activity_plans.select_related("activity", "responsible_actor"))
    if source_plans:
        plan_sources = [
            {
                "activity": item.activity,
                "responsible_actor": item.responsible_actor,
                "inclusion_status": item.inclusion_status,
                "execution_frequency": item.execution_frequency,
                "monitoring_frequency": item.monitoring_frequency,
                "source_plan": item,
            }
            for item in source_plans
        ]
    else:
        by_activity = {}
        executions = (
            ActivityExecution.objects.filter(period__cycle=source_cycle)
            .select_related("activity", "responsible_actor", "period")
            .order_by("period__due_date", "created_at")
        )
        for execution in executions:
            by_activity[execution.activity_id] = {
                "activity": execution.activity,
                "responsible_actor": execution.responsible_actor,
            }
        if not by_activity:
            assignments = (
                ResponsibilityAssignment.objects.filter(
                    effective_year=source_cycle.year,
                    role=ResponsibilityAssignment.Role.RESPONSIBLE,
                )
                .exclude(status=ResponsibilityAssignment.Status.CLOSED)
                .select_related("activity", "actor")
            )
            for assignment in assignments:
                by_activity.setdefault(
                    assignment.activity_id,
                    {
                        "activity": assignment.activity,
                        "responsible_actor": assignment.actor,
                    },
                )
        plan_sources = [
            {
                **source,
                "inclusion_status": AnnualActivityPlan.InclusionStatus.INCLUDED,
                "execution_frequency": infer_execution_frequency(source["activity"].frequency),
                "monitoring_frequency": infer_monitoring_frequency(source["activity"].frequency),
                "source_plan": None,
            }
            for source in by_activity.values()
        ]

    for source in plan_sources:
        plan_item = AnnualActivityPlan.objects.create(
            cycle=target,
            activity=source["activity"],
            responsible_actor=source["responsible_actor"],
            inclusion_status=source["inclusion_status"],
            execution_frequency=source["execution_frequency"],
            monitoring_frequency=source["monitoring_frequency"],
            source_plan=source["source_plan"],
            change_reason=f"Clonada desde la vigencia {source_cycle.year}.",
            created_by=user,
            updated_by=user,
        )
        _record_plan_change(
            plan_item,
            user,
            action=AnnualPlanChange.Action.CLONED,
            reason=f"Clonación del ciclo {source_cycle.year} a {target_year}.",
        )
    return target


@transaction.atomic
def configure_plan_item(plan_item: AnnualActivityPlan, user, *, reason: str, **data):
    if not can_manage_planning(user):
        raise PermissionDenied("No tiene permiso para configurar el plan.")
    plan_item = (
        AnnualActivityPlan.objects.select_for_update()
        .select_related("cycle", "activity", "responsible_actor")
        .get(pk=plan_item.pk)
    )
    if plan_item.cycle.status != ManagementCycle.Status.DRAFT:
        raise ValidationError("La configuración ordinaria solo se modifica en borrador.")
    cleaned_reason = " ".join(reason.split())
    if not cleaned_reason:
        raise ValidationError("Explique el motivo del cambio.")
    before = _plan_snapshot(plan_item)
    previous_responsible = plan_item.responsible_actor_id
    for field_name, value in data.items():
        setattr(plan_item, field_name, value)
    plan_item.change_reason = cleaned_reason
    plan_item.updated_by = user
    plan_item.full_clean()
    plan_item.save()
    action = (
        AnnualPlanChange.Action.REASSIGNED
        if previous_responsible != plan_item.responsible_actor_id
        else AnnualPlanChange.Action.UPDATED
    )
    _record_plan_change(
        plan_item,
        user,
        action=action,
        reason=cleaned_reason,
        before=before,
    )
    return plan_item


@transaction.atomic
def create_activity_in_plan(cycle: ManagementCycle, user, **data):
    if not can_manage_planning(user):
        raise PermissionDenied("No tiene permiso para incorporar actividades.")
    if cycle.status != ManagementCycle.Status.DRAFT:
        raise ValidationError("Solo puede incorporar actividades a un ciclo en borrador.")
    reason = " ".join(data.pop("reason").split())
    if not reason:
        raise ValidationError("Explique el motivo de incorporación.")
    plan_fields = {
        field_name: data.pop(field_name)
        for field_name in (
            "responsible_actor",
            "execution_frequency",
            "monitoring_frequency",
            "planned_start_date",
            "planned_end_date",
            "target_date",
        )
    }
    activity = ResponsibilityActivity(
        code=data.pop("code"),
        effective_year=cycle.year,
        frequency=dict(AnnualActivityPlan.ExecutionFrequency.choices)[
            plan_fields["execution_frequency"]
        ],
        source_status="Creada en ALMA por la jefatura",
        lifecycle_status=ResponsibilityActivity.LifecycleStatus.ACTIVE,
        source_row_number=0,
        source_payload={"origin": "annual_plan", "cycle_year": cycle.year},
        **data,
    )
    activity.full_clean()
    activity.save()
    plan_item = AnnualActivityPlan(
        cycle=cycle,
        activity=activity,
        change_reason=reason,
        created_by=user,
        updated_by=user,
        **plan_fields,
    )
    plan_item.full_clean()
    plan_item.save()
    _record_plan_change(
        plan_item,
        user,
        action=AnnualPlanChange.Action.CREATED,
        reason=reason,
    )
    return plan_item


@transaction.atomic
def set_plan_item_inclusion(
    plan_item: AnnualActivityPlan,
    user,
    *,
    included: bool,
    reason: str,
):
    if not can_manage_planning(user):
        raise PermissionDenied("No tiene permiso para cambiar la aplicabilidad.")
    plan_item = (
        AnnualActivityPlan.objects.select_for_update()
        .select_related("cycle", "activity", "responsible_actor")
        .get(pk=plan_item.pk)
    )
    if plan_item.cycle.status != ManagementCycle.Status.DRAFT:
        raise ValidationError(
            "La aplicabilidad solo se modifica mientras el ciclo está en borrador."
        )
    cleaned_reason = " ".join(reason.split())
    if not cleaned_reason:
        raise ValidationError("Explique el motivo del cambio.")
    before = _plan_snapshot(plan_item)
    plan_item.inclusion_status = (
        AnnualActivityPlan.InclusionStatus.INCLUDED
        if included
        else AnnualActivityPlan.InclusionStatus.EXCLUDED
    )
    plan_item.change_reason = cleaned_reason
    plan_item.updated_by = user
    plan_item.save(update_fields=("inclusion_status", "change_reason", "updated_by", "updated_at"))
    _record_plan_change(
        plan_item,
        user,
        action=(AnnualPlanChange.Action.INCLUDED if included else AnnualPlanChange.Action.EXCLUDED),
        reason=cleaned_reason,
        before=before,
    )
    return plan_item


@transaction.atomic
def reassign_plan_item(
    plan_item: AnnualActivityPlan,
    user,
    *,
    responsible_actor,
    effective_from,
    reason: str,
):
    if not can_manage_planning(user):
        raise PermissionDenied("No tiene permiso para reasignar actividades.")
    plan_item = (
        AnnualActivityPlan.objects.select_for_update()
        .select_related("cycle", "activity", "responsible_actor")
        .get(pk=plan_item.pk)
    )
    if plan_item.cycle.status == ManagementCycle.Status.CLOSED:
        raise ValidationError("Un ciclo cerrado no admite reasignaciones.")
    cleaned_reason = " ".join(reason.split())
    if not cleaned_reason:
        raise ValidationError("Explique el motivo de la reasignación.")
    if not responsible_actor.is_active:
        raise ValidationError("La nueva persona responsable debe estar activa.")
    if plan_item.responsible_actor_id == responsible_actor.pk:
        raise ValidationError("Seleccione una persona responsable diferente.")
    if plan_item.cycle.status != ManagementCycle.Status.DRAFT and not effective_from:
        raise ValidationError("Indique desde cuándo aplica la reasignación.")
    if (
        effective_from
        and plan_item.cycle.start_date
        and plan_item.cycle.end_date
        and not plan_item.cycle.start_date <= effective_from <= plan_item.cycle.end_date
    ):
        raise ValidationError("La fecha de aplicación debe pertenecer al ciclo.")
    before = _plan_snapshot(plan_item)
    plan_item.responsible_actor = responsible_actor
    plan_item.change_reason = cleaned_reason
    plan_item.updated_by = user
    plan_item.save(update_fields=("responsible_actor", "change_reason", "updated_by", "updated_at"))
    updated_executions = 0
    if effective_from:
        pristine = plan_item.executions.filter(
            period__start_date__gte=effective_from,
            status=ActivityExecution.Status.DRAFT,
            progress_reports__isnull=True,
            evidence_items__isnull=True,
            workflow_events__isnull=True,
        ).distinct()
        updated_executions = pristine.update(
            responsible_actor=responsible_actor,
            updated_by=user,
        )
    _record_plan_change(
        plan_item,
        user,
        action=AnnualPlanChange.Action.REASSIGNED,
        reason=cleaned_reason,
        before=before,
        after_extra={"future_executions_reassigned": updated_executions},
    )
    return plan_item, updated_executions


@transaction.atomic
def activate_management_cycle(cycle: ManagementCycle, user):
    if not can_manage_planning(user):
        raise PermissionDenied("No tiene permiso para activar el ciclo.")
    cycle = ManagementCycle.objects.select_for_update().get(pk=cycle.pk)
    if cycle.status != ManagementCycle.Status.DRAFT:
        raise ValidationError("Solo puede activar un ciclo en borrador.")
    issues = cycle_readiness_issues(cycle)
    if issues:
        raise ValidationError(issues)
    for period in cycle.periods.all():
        period.status = ReportingPeriod.Status.OPEN
        period.full_clean()
        period.save(update_fields=("status", "updated_at"))
    cycle.status = ManagementCycle.Status.ACTIVE
    cycle.activated_at = timezone.now()
    cycle.full_clean()
    cycle.save(update_fields=("status", "activated_at", "updated_at"))
    return cycle


def _monitoring_matches(plan_item: AnnualActivityPlan, period: ReportingPeriod) -> bool:
    mapping = {
        AnnualActivityPlan.MonitoringFrequency.MONTHLY: ReportingPeriod.PeriodType.MONTHLY,
        AnnualActivityPlan.MonitoringFrequency.QUARTERLY: (ReportingPeriod.PeriodType.QUARTERLY),
        AnnualActivityPlan.MonitoringFrequency.SEMIANNUAL: (ReportingPeriod.PeriodType.SEMIANNUAL),
        AnnualActivityPlan.MonitoringFrequency.ANNUAL: ReportingPeriod.PeriodType.ANNUAL,
        AnnualActivityPlan.MonitoringFrequency.MILESTONE: ReportingPeriod.PeriodType.CUSTOM,
        AnnualActivityPlan.MonitoringFrequency.ON_DEMAND: ReportingPeriod.PeriodType.CUSTOM,
        AnnualActivityPlan.MonitoringFrequency.CUSTOM: ReportingPeriod.PeriodType.CUSTOM,
    }
    return mapping[plan_item.monitoring_frequency] == period.period_type


@transaction.atomic
def schedule_period(period, user):
    if not can_manage_planning(user):
        raise PermissionDenied("No tiene permiso para programar seguimientos.")
    if period.status != ReportingPeriod.Status.OPEN:
        raise ValidationError("El periodo todavía no está abierto.")
    if period.cycle.status != period.cycle.Status.ACTIVE:
        raise ValidationError("Active el plan anual antes de generar seguimientos.")

    annual_plan_exists = period.cycle.activity_plans.exists()
    plan_items = period.cycle.activity_plans.filter(
        inclusion_status=AnnualActivityPlan.InclusionStatus.INCLUDED,
    ).select_related("activity", "responsible_actor")
    created = 0
    existing = 0
    if annual_plan_exists:
        for plan_item in plan_items:
            if not plan_item.responsible_actor_id:
                raise ValidationError(
                    f"{plan_item.activity.code} no tiene responsable en el plan anual."
                )
            if not _monitoring_matches(plan_item, period):
                continue
            if (
                plan_item.planned_start_date
                and period.end_date
                and period.end_date < plan_item.planned_start_date
            ):
                continue
            if (
                plan_item.planned_end_date
                and period.start_date
                and period.start_date > plan_item.planned_end_date
            ):
                continue
            execution = ActivityExecution.objects.filter(
                plan_item=plan_item,
                period=period,
            ).first()
            if execution is None:
                execution = ActivityExecution.objects.filter(
                    activity=plan_item.activity,
                    period=period,
                ).first()
            was_created = execution is None
            if was_created:
                ActivityExecution.objects.create(
                    activity=plan_item.activity,
                    plan_item=plan_item,
                    period=period,
                    responsible_actor=plan_item.responsible_actor,
                    created_by=user,
                    updated_by=user,
                )
            created += int(was_created)
            existing += int(not was_created)
        return created, existing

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
    for assignment in assignments:
        if frequency_matches(assignment.activity.frequency, period.period_type):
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
