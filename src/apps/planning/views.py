from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render

from apps.identity.permissions import can_manage_planning, is_th_head

from .forms import ManagementCycleForm, ProgressReportForm, ReportingPeriodForm
from .models import ActivityExecution, ManagementCycle, ReportingPeriod
from .services import (
    can_edit_execution,
    create_progress_report,
    execution_queryset_for,
    schedule_period,
)


@login_required
def dashboard(request):
    executions = execution_queryset_for(request.user)
    selected_status = request.GET.get("estado", "")
    selected_year = request.GET.get("anio", "")
    query = request.GET.get("q", "").strip()
    if selected_status:
        executions = executions.filter(status=selected_status)
    if selected_year:
        executions = executions.filter(period__cycle__year=selected_year)
    if query:
        executions = executions.filter(
            Q(activity__code__icontains=query)
            | Q(activity__description__icontains=query)
            | Q(responsible_actor__name__icontains=query)
        )
    all_accessible = execution_queryset_for(request.user)
    status_counts = {
        row["status"]: row["total"]
        for row in all_accessible.values("status").annotate(total=Count("id"))
    }
    status_summary = [
        {"value": value, "label": label, "count": status_counts.get(value, 0)}
        for value, label in ActivityExecution.Status.choices
    ]
    page = Paginator(executions, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "planning/dashboard.html",
        {
            "page": page,
            "status_summary": status_summary,
            "status_choices": ActivityExecution.Status.choices,
            "years": ManagementCycle.objects.values_list("year", flat=True),
            "selected_status": selected_status,
            "selected_year": selected_year,
            "query": query,
            "can_plan": can_manage_planning(request.user),
            "is_head": is_th_head(request.user),
        },
    )


@login_required
def cycle_list(request):
    if not can_manage_planning(request.user):
        raise PermissionDenied
    cycles = ManagementCycle.objects.prefetch_related("periods")
    return render(request, "planning/cycle_list.html", {"cycles": cycles})


@login_required
def cycle_create(request):
    if not can_manage_planning(request.user):
        raise PermissionDenied
    form = ManagementCycleForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        cycle = form.save(commit=False)
        cycle.created_by = request.user
        cycle.save()
        messages.success(request, "Ciclo de gestión creado.")
        return redirect("planning:cycle_list")
    return render(
        request,
        "planning/form.html",
        {"form": form, "title": "Nuevo ciclo de gestión"},
    )


@login_required
def period_create(request):
    if not can_manage_planning(request.user):
        raise PermissionDenied
    form = ReportingPeriodForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Periodo de reporte creado.")
        return redirect("planning:cycle_list")
    return render(
        request,
        "planning/form.html",
        {"form": form, "title": "Nuevo periodo de reporte"},
    )


@login_required
def period_schedule(request, pk):
    if request.method != "POST":
        raise PermissionDenied
    period = get_object_or_404(ReportingPeriod, pk=pk)
    try:
        created, existing = schedule_period(period, request.user)
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    else:
        messages.success(
            request,
            f"Programación terminada: {created} seguimientos nuevos y {existing} ya existentes.",
        )
    return redirect("planning:cycle_list")


@login_required
def execution_detail(request, pk):
    execution = get_object_or_404(execution_queryset_for(request.user), pk=pk)
    evidence_items = execution.evidence_items.prefetch_related("versions")
    return render(
        request,
        "planning/execution_detail.html",
        {
            "execution": execution,
            "reports": execution.progress_reports.select_related("reported_by"),
            "evidence_items": evidence_items,
            "events": execution.workflow_events.select_related("acted_by"),
            "can_edit": can_edit_execution(request.user, execution),
            "can_decide": is_th_head(request.user),
        },
    )


@login_required
def progress_create(request, pk):
    execution = get_object_or_404(execution_queryset_for(request.user), pk=pk)
    if not can_edit_execution(request.user, execution):
        raise PermissionDenied
    form = ProgressReportForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        create_progress_report(execution, request.user, **form.cleaned_data)
        messages.success(request, "Avance registrado como una nueva versión.")
        return redirect("planning:execution_detail", pk=execution.pk)
    return render(
        request,
        "planning/form.html",
        {"form": form, "title": f"Reportar avance · {execution.activity.code}"},
    )
