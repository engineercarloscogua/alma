from __future__ import annotations

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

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
from apps.planning.models import ManagementCycle, ReportingPeriod

from .models import (
    DimensionResultSnapshot,
    GeneralResultSnapshot,
    Indicator,
    IndicatorMeasurement,
    IndicatorMeasurementEvent,
    IndicatorVersion,
    ScoringPolicy,
)

RESULT_QUANTUM = Decimal("0.0000000001")


def _quantize(value):
    return value.quantize(RESULT_QUANTUM, rounding=ROUND_HALF_UP)


def indicator_versions_for(user, *, year=None):
    queryset = IndicatorVersion.objects.select_related(
        "indicator", "indicator__dimension", "indicator__responsible_actor"
    ).filter(indicator__is_active=True)
    if year:
        queryset = queryset.filter(effective_year=year)
    if not user.is_authenticated:
        return queryset.none()
    if is_th_head(user) or is_platform_admin(user) or user.is_superuser:
        return queryset
    actor = user_actor(user)
    if actor is None or not actor.is_active:
        return queryset.none()
    return queryset.filter(indicator__responsible_actor=actor)


def measurement_queryset_for(user):
    queryset = IndicatorMeasurement.objects.select_related(
        "indicator_version",
        "indicator_version__indicator",
        "indicator_version__indicator__dimension",
        "period",
        "period__cycle",
        "responsible_actor",
    )
    if not user.is_authenticated:
        return queryset.none()
    if is_th_head(user) or is_platform_admin(user) or user.is_superuser:
        return queryset
    actor = user_actor(user)
    if actor is None or not actor.is_active:
        return queryset.none()
    return queryset.filter(responsible_actor=actor)


def can_enter_indicator(user, indicator_version):
    actor = user_actor(user)
    return bool(
        user.is_authenticated
        and actor
        and actor.is_active
        and indicator_version.indicator.responsible_actor_id == actor.pk
        and indicator_version.status == IndicatorVersion.Status.ACTIVE
    )


def can_edit_measurement(user, measurement):
    actor = user_actor(user)
    return bool(
        user.is_authenticated
        and actor
        and actor.is_active
        and actor.pk == measurement.responsible_actor_id
        and measurement.status
        in (IndicatorMeasurement.Status.DRAFT, IndicatorMeasurement.Status.RETURNED)
        and measurement.period.status == ReportingPeriod.Status.OPEN
    )


def _find_baseline(indicator_version, period):
    return (
        IndicatorMeasurement.objects.select_related("period__cycle")
        .filter(
            indicator_version__indicator=indicator_version.indicator,
            period__cycle__year__lt=period.cycle.year,
            status=IndicatorMeasurement.Status.APPROVED,
            data_state=IndicatorMeasurement.DataState.DATA,
            raw_result__isnull=False,
        )
        .order_by("-period__cycle__year", "-period__end_date", "-reviewed_at")
        .first()
    )


def calculate_values(
    indicator_version,
    data_state,
    numerator=None,
    denominator=None,
    *,
    baseline_measurement=None,
):
    traffic = IndicatorMeasurement.TrafficLight
    if data_state == IndicatorMeasurement.DataState.NO_DATA:
        return None, None, traffic.NO_DATA
    if data_state == IndicatorMeasurement.DataState.NOT_APPLICABLE:
        return None, None, traffic.NOT_APPLICABLE
    if numerator is None or denominator is None or denominator <= 0:
        raise ValidationError("Con dato exige numerador y denominador mayor que cero.")

    numerator = Decimal(numerator)
    denominator = Decimal(denominator)
    result = _quantize((numerator / denominator) * indicator_version.factor)
    direction = indicator_version.direction
    if direction == IndicatorVersion.Direction.INFORMATIVE:
        return result, None, traffic.INFORMATIVE

    if direction == IndicatorVersion.Direction.NO_INCREASE:
        if baseline_measurement is None or baseline_measurement.raw_result is None:
            return result, None, traffic.NO_BASELINE
        baseline = baseline_measurement.raw_result
        if result <= baseline:
            light = traffic.GREEN
        elif result <= baseline * (Decimal("1") + indicator_version.tolerance):
            light = traffic.YELLOW
        else:
            light = traffic.RED
        if result == 0:
            score = Decimal("1")
        elif baseline == 0:
            score = Decimal("0")
        else:
            score = min(Decimal("1"), baseline / result)
        return result, _quantize(score), light

    target = indicator_version.target
    warning = indicator_version.warning_limit
    if target is None or warning is None:
        return result, None, traffic.NO_BASELINE

    if direction == IndicatorVersion.Direction.HIGHER:
        if result >= target:
            light = traffic.GREEN
        elif result >= warning:
            light = traffic.YELLOW
        else:
            light = traffic.RED
        score = Decimal("1") if target == 0 else min(Decimal("1"), result / target)
        return result, _quantize(max(Decimal("0"), score)), light

    if result <= target:
        light = traffic.GREEN
    elif result <= warning:
        light = traffic.YELLOW
    else:
        light = traffic.RED
    if result == 0:
        score = Decimal("1")
    elif target == 0:
        score = Decimal("0")
    else:
        score = min(Decimal("1"), target / result)
    return result, _quantize(max(Decimal("0"), score)), light


def _measurement_snapshot(measurement):
    return {
        "data_state": measurement.data_state,
        "numerator": str(measurement.numerator) if measurement.numerator is not None else None,
        "denominator": (
            str(measurement.denominator) if measurement.denominator is not None else None
        ),
        "raw_result": (str(measurement.raw_result) if measurement.raw_result is not None else None),
        "normalized_score": (
            str(measurement.normalized_score) if measurement.normalized_score is not None else None
        ),
        "traffic_light": measurement.traffic_light,
        "formula_version": measurement.indicator_version.version,
        "formula_year": measurement.indicator_version.effective_year,
    }


@transaction.atomic
def save_measurement(
    indicator_version,
    period,
    user,
    *,
    data_state,
    numerator=None,
    denominator=None,
    observations="",
    applicability_reason="",
):
    if not can_enter_indicator(user, indicator_version):
        raise PermissionDenied("No puede registrar datos para este indicador.")
    if period.status != ReportingPeriod.Status.OPEN:
        raise ValidationError("El periodo está cerrado.")
    if period.cycle.year != indicator_version.effective_year:
        raise ValidationError("El periodo no corresponde a la versión del indicador.")

    actor = user_actor(user)
    measurement, created = IndicatorMeasurement.objects.select_for_update().get_or_create(
        indicator_version=indicator_version,
        period=period,
        defaults={
            "responsible_actor": actor,
            "created_by": user,
            "updated_by": user,
        },
    )
    if not created and not can_edit_measurement(user, measurement):
        raise PermissionDenied("La medición no está disponible para edición.")

    baseline = None
    if indicator_version.direction == IndicatorVersion.Direction.NO_INCREASE:
        baseline = _find_baseline(indicator_version, period)
    result, score, traffic_light = calculate_values(
        indicator_version,
        data_state,
        numerator,
        denominator,
        baseline_measurement=baseline,
    )
    previous_status = measurement.status
    measurement.data_state = data_state
    measurement.numerator = numerator if data_state == IndicatorMeasurement.DataState.DATA else None
    measurement.denominator = (
        denominator if data_state == IndicatorMeasurement.DataState.DATA else None
    )
    measurement.raw_result = result
    measurement.normalized_score = score
    measurement.traffic_light = traffic_light
    measurement.baseline_measurement = baseline
    measurement.observations = observations
    measurement.applicability_reason = applicability_reason
    measurement.updated_by = user
    measurement.full_clean()
    measurement.save()
    IndicatorMeasurementEvent.objects.create(
        measurement=measurement,
        action=IndicatorMeasurementEvent.Action.DRAFT_SAVED,
        from_status=previous_status,
        to_status=measurement.status,
        acted_by=user,
        snapshot=_measurement_snapshot(measurement),
    )
    return measurement


MEASUREMENT_TRANSITIONS = {
    IndicatorMeasurementEvent.Action.SUBMITTED: (
        {IndicatorMeasurement.Status.DRAFT, IndicatorMeasurement.Status.RETURNED},
        IndicatorMeasurement.Status.SUBMITTED,
    ),
    IndicatorMeasurementEvent.Action.APPROVED: (
        {IndicatorMeasurement.Status.SUBMITTED},
        IndicatorMeasurement.Status.APPROVED,
    ),
    IndicatorMeasurementEvent.Action.RETURNED: (
        {IndicatorMeasurement.Status.SUBMITTED},
        IndicatorMeasurement.Status.RETURNED,
    ),
    IndicatorMeasurementEvent.Action.REJECTED: (
        {IndicatorMeasurement.Status.SUBMITTED},
        IndicatorMeasurement.Status.REJECTED,
    ),
}


@transaction.atomic
def transition_measurement(measurement, user, action, comment=""):
    measurement = (
        IndicatorMeasurement.objects.select_for_update()
        .select_related(
            "indicator_version__indicator",
            "period__cycle",
            "responsible_actor",
        )
        .get(pk=measurement.pk)
    )
    if action not in MEASUREMENT_TRANSITIONS:
        raise ValidationError("Acción no reconocida.")
    allowed, target_status = MEASUREMENT_TRANSITIONS[action]
    if measurement.status not in allowed:
        raise ValidationError("La transición no corresponde al estado actual.")

    if action == IndicatorMeasurementEvent.Action.SUBMITTED:
        if not can_edit_measurement(user, measurement):
            raise PermissionDenied("Solo el responsable puede enviar la medición.")
    else:
        if not is_th_head(user):
            raise PermissionDenied("La decisión corresponde a la jefatura de TH.")
        if (
            action
            in {
                IndicatorMeasurementEvent.Action.RETURNED,
                IndicatorMeasurementEvent.Action.REJECTED,
            }
            and not comment.strip()
        ):
            raise ValidationError("Debe explicar la devolución o el rechazo.")

    previous = measurement.status
    measurement.status = target_status
    measurement.updated_by = user
    now = timezone.now()
    if action == IndicatorMeasurementEvent.Action.SUBMITTED:
        measurement.submitted_at = now
    else:
        measurement.reviewed_at = now
        measurement.reviewed_by = user
        if action == IndicatorMeasurementEvent.Action.APPROVED:
            baseline = None
            if measurement.indicator_version.direction == IndicatorVersion.Direction.NO_INCREASE:
                baseline = _find_baseline(measurement.indicator_version, measurement.period)
            result, score, traffic_light = calculate_values(
                measurement.indicator_version,
                measurement.data_state,
                measurement.numerator,
                measurement.denominator,
                baseline_measurement=baseline,
            )
            measurement.raw_result = result
            measurement.normalized_score = score
            measurement.traffic_light = traffic_light
            measurement.baseline_measurement = baseline
    measurement.save()
    return IndicatorMeasurementEvent.objects.create(
        measurement=measurement,
        action=action,
        from_status=previous,
        to_status=target_status,
        comment=comment.strip(),
        acted_by=user,
        snapshot=_measurement_snapshot(measurement),
    )


def ensure_active_policy(cycle, user):
    policy = cycle.scoring_policies.filter(status=ScoringPolicy.Status.ACTIVE).first()
    if policy:
        return policy
    if not can_manage_planning(user):
        raise PermissionDenied("No tiene permiso para configurar la calificación.")
    return ScoringPolicy.objects.create(
        cycle=cycle,
        version=1,
        status=ScoringPolicy.Status.ACTIVE,
        created_by=user,
    )


def _latest_approved_measurement(indicator_version, cycle):
    return (
        indicator_version.measurements.filter(
            period__cycle=cycle,
            status=IndicatorMeasurement.Status.APPROVED,
        )
        .select_related("period")
        .order_by("-period__end_date", "-reviewed_at")
        .first()
    )


def _performance_band(score, policy):
    bands = GeneralResultSnapshot.PerformanceBand
    if score is None:
        return bands.NO_DATA
    if score >= policy.green_threshold:
        return bands.GREEN
    if score >= policy.yellow_threshold:
        return bands.YELLOW
    return bands.RED


@transaction.atomic
def calculate_general_result(cycle, user):
    if not is_th_head(user):
        raise PermissionDenied("El cálculo general corresponde a la jefatura de TH.")
    policy = ensure_active_policy(cycle, user)
    versions = list(
        IndicatorVersion.objects.select_related("indicator__dimension")
        .filter(
            effective_year=cycle.year,
            status=IndicatorVersion.Status.ACTIVE,
            indicator__is_active=True,
            indicator__level=Indicator.Level.STRATEGIC,
            affects_general=True,
        )
        .order_by("indicator__dimension__position", "indicator__code")
    )
    if not versions:
        raise ValidationError("No existen indicadores estratégicos vigentes para el ciclo.")

    grouped = defaultdict(list)
    for version in versions:
        grouped[version.indicator.dimension].append(
            (version, _latest_approved_measurement(version, cycle))
        )

    dimension_payloads = []
    total_applicable_weight = Decimal("0")
    total_included_weight = Decimal("0")
    total_weighted_score = Decimal("0")
    applicable_total = 0
    included_total = 0

    for dimension, entries in grouped.items():
        applicable = [
            (version, measurement)
            for version, measurement in entries
            if not (
                measurement
                and measurement.data_state == IndicatorMeasurement.DataState.NOT_APPLICABLE
            )
        ]
        if not applicable:
            continue
        applicable_indicator_weight = sum(
            (version.weight for version, _ in applicable), Decimal("0")
        )
        included = [
            (version, measurement)
            for version, measurement in applicable
            if measurement
            and measurement.data_state == IndicatorMeasurement.DataState.DATA
            and measurement.normalized_score is not None
        ]
        included_indicator_weight = sum((version.weight for version, _ in included), Decimal("0"))
        dimension_score = None
        if included_indicator_weight > 0:
            dimension_score = (
                sum(
                    (
                        measurement.normalized_score * version.weight
                        for version, measurement in included
                    ),
                    Decimal("0"),
                )
                / included_indicator_weight
            )
        dimension_coverage = (
            included_indicator_weight / applicable_indicator_weight
            if applicable_indicator_weight > 0
            else Decimal("0")
        )
        included_effective_weight = dimension.weight * dimension_coverage
        total_applicable_weight += dimension.weight
        total_included_weight += included_effective_weight
        if dimension_score is not None:
            total_weighted_score += dimension_score * included_effective_weight
        applicable_total += len(applicable)
        included_total += len(included)
        dimension_payloads.append(
            {
                "dimension": dimension,
                "score": dimension_score,
                "performance_band": _performance_band(dimension_score, policy),
                "coverage": dimension_coverage,
                "applicable_total": len(applicable),
                "included_total": len(included),
                "applicable_weight": dimension.weight,
                "included_weight": included_effective_weight,
            }
        )

    coverage = (
        total_included_weight / total_applicable_weight
        if total_applicable_weight > 0
        else Decimal("0")
    )
    score = total_weighted_score / total_included_weight if total_included_weight > 0 else None
    if score is None:
        publication_status = GeneralResultSnapshot.PublicationStatus.NO_DATA
    elif coverage < policy.minimum_coverage:
        publication_status = GeneralResultSnapshot.PublicationStatus.INSUFFICIENT
    elif cycle.status == ManagementCycle.Status.CLOSED:
        publication_status = GeneralResultSnapshot.PublicationStatus.OFFICIAL
    else:
        publication_status = GeneralResultSnapshot.PublicationStatus.PROVISIONAL

    next_version = (
        cycle.general_result_snapshots.aggregate(maximum=Max("version"))["maximum"] or 0
    ) + 1
    snapshot = GeneralResultSnapshot.objects.create(
        cycle=cycle,
        policy=policy,
        version=next_version,
        score=score,
        coverage=coverage,
        publication_status=publication_status,
        performance_band=_performance_band(score, policy),
        strategic_total=len(versions),
        applicable_total=applicable_total,
        included_total=included_total,
        applicable_weight=total_applicable_weight,
        included_weight=total_included_weight,
        calculated_by=user,
    )
    DimensionResultSnapshot.objects.bulk_create(
        [DimensionResultSnapshot(snapshot=snapshot, **payload) for payload in dimension_payloads]
    )
    return snapshot
