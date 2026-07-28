from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render

from apps.identity.permissions import can_manage_planning, is_th_head

from .forms import (
    AnnualPlanItemForm,
    CloneCycleForm,
    ManagementCycleForm,
    PlanActivityCreateForm,
    PlanInclusionForm,
    PlanReassignmentForm,
    ProgressReportForm,
    ReportingPeriodForm,
)
from .models import ActivityExecution, AnnualActivityPlan, ManagementCycle, ReportingPeriod
from .services import (
    activate_management_cycle,
    can_edit_execution,
    clone_management_cycle,
    configure_plan_item,
    create_activity_in_plan,
    create_progress_report,
    cycle_readiness_issues,
    execution_queryset_for,
    reassign_plan_item,
    schedule_period,
    set_plan_item_inclusion,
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
        cycle.status = ManagementCycle.Status.DRAFT
        cycle.save()
        messages.success(request, "Ciclo de gestión creado.")
        return redirect("planning:cycle_list")
    return render(
        request,
        "planning/form.html",
        {"form": form, "title": "Nuevo ciclo de gestión"},
    )


@login_required
def cycle_update(request, pk):
    if not can_manage_planning(request.user):
        raise PermissionDenied
    cycle = get_object_or_404(ManagementCycle, pk=pk)
    if cycle.status != ManagementCycle.Status.DRAFT:
        raise PermissionDenied("Solo puede editar un ciclo en borrador.")
    form = ManagementCycleForm(request.POST or None, instance=cycle)
    form.fields["year"].disabled = True
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Datos generales del ciclo actualizados.")
        return redirect("planning:annual_plan_detail", pk=cycle.pk)
    return render(
        request,
        "planning/form.html",
        {"form": form, "title": f"Configurar ciclo {cycle.year}"},
    )


@login_required
def cycle_clone(request, pk):
    if not can_manage_planning(request.user):
        raise PermissionDenied
    source_cycle = get_object_or_404(ManagementCycle, pk=pk)
    initial_year = source_cycle.year + 1
    form = CloneCycleForm(
        request.POST or None,
        initial={"target_year": initial_year, "name": f"Gestión {initial_year}"},
    )
    if request.method == "POST" and form.is_valid():
        try:
            target = clone_management_cycle(
                source_cycle,
                target_year=form.cleaned_data["target_year"],
                name=form.cleaned_data["name"],
                user=request.user,
            )
        except ValidationError as exc:
            for error in exc.messages:
                messages.error(request, error)
        else:
            messages.success(
                request,
                "Ciclo clonado como borrador. Complete fechas, responsables y periodicidades.",
            )
            return redirect("planning:annual_plan_detail", pk=target.pk)
    return render(
        request,
        "planning/form.html",
        {
            "form": form,
            "title": f"Clonar estructura de {source_cycle.year}",
        },
    )


@login_required
def annual_plan_detail(request, pk):
    if not can_manage_planning(request.user):
        raise PermissionDenied
    cycle = get_object_or_404(
        ManagementCycle.objects.prefetch_related("periods"),
        pk=pk,
    )
    items = cycle.activity_plans.select_related(
        "activity__macroprocess",
        "responsible_actor",
        "source_plan__cycle",
        "source_plan__responsible_actor",
    ).prefetch_related("changes")
    included_count = items.filter(
        inclusion_status=AnnualActivityPlan.InclusionStatus.INCLUDED
    ).count()
    return render(
        request,
        "planning/annual_plan_detail.html",
        {
            "cycle": cycle,
            "items": items,
            "included_count": included_count,
            "excluded_count": items.count() - included_count,
            "readiness_issues": cycle_readiness_issues(cycle),
            "is_draft": cycle.status == ManagementCycle.Status.DRAFT,
        },
    )


@login_required
def period_create(request):
    if not can_manage_planning(request.user):
        raise PermissionDenied
    initial_cycle = request.GET.get("ciclo")
    form = ReportingPeriodForm(
        request.POST or None,
        initial={"cycle": initial_cycle} if initial_cycle else None,
    )
    if request.method == "POST" and form.is_valid():
        period = form.save(commit=False)
        period.status = ReportingPeriod.Status.DRAFT
        period.save()
        messages.success(request, "Periodo de reporte creado.")
        return redirect("planning:annual_plan_detail", pk=period.cycle_id)
    return render(
        request,
        "planning/form.html",
        {"form": form, "title": "Nuevo periodo de reporte"},
    )


@login_required
def period_update(request, pk):
    if not can_manage_planning(request.user):
        raise PermissionDenied
    period = get_object_or_404(ReportingPeriod.objects.select_related("cycle"), pk=pk)
    if period.cycle.status != ManagementCycle.Status.DRAFT:
        raise PermissionDenied("Solo puede editar periodos de un ciclo en borrador.")
    form = ReportingPeriodForm(request.POST or None, instance=period)
    if request.method == "POST" and form.is_valid():
        configured = form.save(commit=False)
        configured.status = ReportingPeriod.Status.DRAFT
        configured.save()
        messages.success(request, "Periodo actualizado.")
        return redirect("planning:annual_plan_detail", pk=period.cycle_id)
    return render(
        request,
        "planning/form.html",
        {"form": form, "title": f"Configurar periodo · {period.name}"},
    )


@login_required
def plan_item_update(request, pk):
    if not can_manage_planning(request.user):
        raise PermissionDenied
    plan_item = get_object_or_404(
        AnnualActivityPlan.objects.select_related("cycle", "activity"),
        pk=pk,
    )
    form = AnnualPlanItemForm(request.POST or None, instance=plan_item)
    if request.method == "POST" and form.is_valid():
        reason = form.cleaned_data["reason"]
        plan_data = {
            field_name: form.cleaned_data[field_name]
            for field_name in AnnualPlanItemForm.Meta.fields
        }
        plan_item.refresh_from_db()
        try:
            configure_plan_item(
                plan_item,
                request.user,
                reason=reason,
                **plan_data,
            )
        except ValidationError as exc:
            for error in exc.messages:
                messages.error(request, error)
        else:
            messages.success(request, "Actividad del plan actualizada con trazabilidad.")
            return redirect("planning:annual_plan_detail", pk=plan_item.cycle_id)
    return render(
        request,
        "planning/form.html",
        {"form": form, "title": f"Configurar · {plan_item.activity.code}"},
    )


@login_required
def plan_activity_create(request, cycle_pk):
    if not can_manage_planning(request.user):
        raise PermissionDenied
    cycle = get_object_or_404(ManagementCycle, pk=cycle_pk)
    form = PlanActivityCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            create_activity_in_plan(cycle, request.user, **form.cleaned_data)
        except ValidationError as exc:
            for error in exc.messages:
                messages.error(request, error)
        else:
            messages.success(request, "Nueva actividad incorporada al plan anual.")
            return redirect("planning:annual_plan_detail", pk=cycle.pk)
    return render(
        request,
        "planning/form.html",
        {"form": form, "title": f"Nueva actividad · {cycle.year}"},
    )


@login_required
def plan_item_inclusion(request, pk):
    if not can_manage_planning(request.user) or request.method != "POST":
        raise PermissionDenied
    plan_item = get_object_or_404(
        AnnualActivityPlan.objects.select_related("cycle", "activity"),
        pk=pk,
    )
    form = PlanInclusionForm(request.POST)
    if form.is_valid():
        included = request.POST.get("included") == "1"
        try:
            set_plan_item_inclusion(
                plan_item,
                request.user,
                included=included,
                reason=form.cleaned_data["reason"],
            )
        except ValidationError as exc:
            for error in exc.messages:
                messages.error(request, error)
        else:
            messages.success(request, "Aplicabilidad actualizada con trazabilidad.")
    else:
        messages.error(request, "Indique el motivo del cambio.")
    return redirect("planning:annual_plan_detail", pk=plan_item.cycle_id)


@login_required
def plan_item_reassign(request, pk):
    if not can_manage_planning(request.user):
        raise PermissionDenied
    plan_item = get_object_or_404(
        AnnualActivityPlan.objects.select_related("cycle", "activity"),
        pk=pk,
    )
    form = PlanReassignmentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            _, updated = reassign_plan_item(
                plan_item,
                request.user,
                **form.cleaned_data,
            )
        except ValidationError as exc:
            for error in exc.messages:
                messages.error(request, error)
        else:
            messages.success(
                request,
                f"Responsable actualizado; {updated} seguimiento(s) futuro(s) reasignado(s).",
            )
            return redirect("planning:annual_plan_detail", pk=plan_item.cycle_id)
    return render(
        request,
        "planning/form.html",
        {"form": form, "title": f"Reasignar · {plan_item.activity.code}"},
    )


@login_required
def plan_item_history(request, pk):
    if not can_manage_planning(request.user):
        raise PermissionDenied
    plan_item = get_object_or_404(
        AnnualActivityPlan.objects.select_related(
            "cycle",
            "activity",
            "responsible_actor",
        ),
        pk=pk,
    )
    changes = plan_item.changes.select_related("changed_by")
    return render(
        request,
        "planning/plan_item_history.html",
        {"plan_item": plan_item, "changes": changes},
    )


@login_required
def cycle_activate(request, pk):
    if not can_manage_planning(request.user) or request.method != "POST":
        raise PermissionDenied
    cycle = get_object_or_404(ManagementCycle, pk=pk)
    try:
        activate_management_cycle(cycle, request.user)
    except ValidationError as exc:
        for error in exc.messages:
            messages.error(request, error)
    else:
        messages.success(request, "Plan anual activado y periodos abiertos.")
    return redirect("planning:annual_plan_detail", pk=cycle.pk)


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
