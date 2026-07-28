from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.identity.permissions import is_th_head, user_actor
from apps.planning.models import ManagementCycle

from .forms import IndicatorDecisionForm, MeasurementForm
from .models import Indicator, IndicatorMeasurementEvent, IndicatorVersion
from .services import (
    calculate_general_result,
    can_enter_indicator,
    indicator_versions_for,
    measurement_queryset_for,
    save_measurement,
    transition_measurement,
)


def _selected_cycle(request):
    cycles = ManagementCycle.objects.all()
    selected = request.GET.get("ciclo")
    if selected:
        return get_object_or_404(cycles, pk=selected), cycles
    cycle = cycles.filter(status=ManagementCycle.Status.ACTIVE).first() or cycles.first()
    return cycle, cycles


@login_required
def dashboard(request):
    cycle, cycles = _selected_cycle(request)
    if cycle is None:
        return render(
            request,
            "indicators/dashboard.html",
            {"cycles": cycles, "cycle": None, "rows": []},
        )
    versions = list(
        indicator_versions_for(request.user, year=cycle.year)
        .filter(status=IndicatorVersion.Status.ACTIVE)
        .order_by("indicator__dimension__position", "indicator__code")
    )
    rows = []
    for version in versions:
        measurement = (
            version.measurements.filter(period__cycle=cycle)
            .select_related("period")
            .order_by("-period__end_date", "-updated_at")
            .first()
        )
        rows.append({"version": version, "measurement": measurement})

    latest_snapshot = cycle.general_result_snapshots.prefetch_related(
        "dimension_results__dimension"
    ).first()
    counts = {
        row["level"]: row["total"]
        for row in Indicator.objects.filter(
            versions__effective_year=cycle.year,
            versions__status=IndicatorVersion.Status.ACTIVE,
        )
        .values("level")
        .annotate(total=Count("id", distinct=True))
    }
    return render(
        request,
        "indicators/dashboard.html",
        {
            "cycle": cycle,
            "cycles": cycles,
            "rows": rows,
            "latest_snapshot": latest_snapshot,
            "strategic_count": counts.get(Indicator.Level.STRATEGIC, 0),
            "operational_count": counts.get(Indicator.Level.OPERATIONAL, 0),
            "diagnostic_count": counts.get(Indicator.Level.DIAGNOSTIC, 0),
            "is_head": is_th_head(request.user),
        },
    )


@login_required
def indicator_detail(request, pk):
    version = get_object_or_404(indicator_versions_for(request.user), pk=pk)
    measurements = measurement_queryset_for(request.user).filter(indicator_version=version)
    return render(
        request,
        "indicators/detail.html",
        {
            "version": version,
            "measurements": measurements,
            "can_enter": can_enter_indicator(request.user, version),
            "is_head": is_th_head(request.user),
        },
    )


@login_required
def measurement_create(request, pk):
    version = get_object_or_404(indicator_versions_for(request.user), pk=pk)
    if not can_enter_indicator(request.user, version):
        raise PermissionDenied
    form = MeasurementForm(
        request.POST or None,
        indicator_version=version,
    )
    if request.method == "POST" and form.is_valid():
        try:
            measurement = save_measurement(version, user=request.user, **form.cleaned_data)
        except ValidationError as exc:
            for error in exc.messages:
                messages.error(request, error)
        else:
            messages.success(
                request,
                "Medición guardada. El resultado aún no es oficial hasta su aprobación.",
            )
            return redirect("indicators:detail", pk=measurement.indicator_version_id)
    return render(
        request,
        "indicators/measurement_form.html",
        {"form": form, "version": version},
    )


@login_required
def measurement_action(request, pk, action):
    measurement = get_object_or_404(measurement_queryset_for(request.user), pk=pk)
    try:
        normalized_action = IndicatorMeasurementEvent.Action(action.upper())
    except ValueError:
        raise Http404("Acción no reconocida.") from None
    if normalized_action == IndicatorMeasurementEvent.Action.SUBMITTED:
        actor = user_actor(request.user)
        if actor is None or actor.pk != measurement.responsible_actor_id:
            raise PermissionDenied
    elif not is_th_head(request.user):
        raise PermissionDenied

    form = IndicatorDecisionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            transition_measurement(
                measurement,
                request.user,
                normalized_action,
                form.cleaned_data["comment"],
            )
        except ValidationError as exc:
            for error in exc.messages:
                messages.error(request, error)
        else:
            messages.success(request, "La decisión quedó registrada.")
            return redirect("indicators:detail", pk=measurement.indicator_version_id)
    return render(
        request,
        "indicators/decision.html",
        {
            "measurement": measurement,
            "form": form,
            "action": normalized_action,
            "action_label": normalized_action.label,
        },
    )


@login_required
def calculate_cycle(request, pk):
    if request.method != "POST":
        raise PermissionDenied
    cycle = get_object_or_404(ManagementCycle, pk=pk)
    try:
        snapshot = calculate_general_result(cycle, request.user)
    except ValidationError as exc:
        for error in exc.messages:
            messages.error(request, error)
    else:
        messages.success(
            request,
            f"Resultado general v{snapshot.version} calculado con "
            f"{snapshot.coverage_percent:.2f}% de cobertura.",
        )
    return redirect(f"{reverse('indicators:dashboard')}?ciclo={cycle.pk}")
