from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.identity.permissions import can_manage_planning
from apps.planning.models import ManagementCycle

from .exports import export_report_xlsx
from .forms import ReportGenerationForm
from .models import ReportAccessEvent
from .services import (
    build_dashboard,
    generate_periodic_report,
    report_snapshots_for,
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
    reports = report_snapshots_for(request.user)
    if cycle is not None:
        reports = reports.filter(cycle=cycle)
        metrics = build_dashboard(cycle, request.user)
    else:
        reports = reports.none()
        metrics = None
    return render(
        request,
        "reports/dashboard.html",
        {
            "cycle": cycle,
            "cycles": cycles,
            "reports": reports[:12],
            "metrics": metrics,
            "can_manage": can_manage_planning(request.user),
        },
    )


@login_required
def generate(request):
    cycle_id = request.GET.get("ciclo") or request.POST.get("cycle_context")
    cycle = (
        get_object_or_404(ManagementCycle, pk=cycle_id)
        if cycle_id
        else ManagementCycle.objects.filter(status=ManagementCycle.Status.ACTIVE).first()
    )
    form = ReportGenerationForm(
        request.POST or None,
        user=request.user,
        cycle=cycle,
        initial={
            "cutoff_date": min(timezone.localdate(), cycle.end_date) if cycle else None,
        },
    )
    if request.method == "POST" and form.is_valid():
        try:
            report = generate_periodic_report(
                form.cleaned_data["period"],
                form.cleaned_data["cutoff_date"],
                request.user,
                scope=form.cleaned_data["scope"],
                subject_actor=form.cleaned_data["subject_actor"],
            )
        except (ValidationError, PermissionDenied) as exc:
            for error in getattr(exc, "messages", [str(exc)]):
                messages.error(request, error)
        else:
            messages.success(
                request,
                f"Informe v{report.version} generado y sellado con SHA-256.",
            )
            return redirect("reports:detail", pk=report.pk)
    return render(
        request,
        "reports/generate.html",
        {"form": form, "cycle": cycle},
    )


@login_required
def detail(request, pk):
    report = get_object_or_404(report_snapshots_for(request.user), pk=pk)
    return render(
        request,
        "reports/detail.html",
        {"report": report, "payload": report.payload},
    )


@login_required
def audit(request, pk):
    report = get_object_or_404(report_snapshots_for(request.user), pk=pk)
    rows = report.payload.get("audit_trail", [])
    kind = request.GET.get("tipo", "")
    query = request.GET.get("q", "").strip().casefold()
    if kind:
        rows = [row for row in rows if row["reference_kind"] == kind]
    if query:
        rows = [
            row
            for row in rows
            if query
            in " ".join(
                (
                    row["reference"],
                    row["activity_code"],
                    row["activity"],
                    row["responsible"],
                )
            ).casefold()
        ]
    kinds = sorted(
        {
            (row["reference_kind"], row["reference_kind_label"])
            for row in report.payload.get("audit_trail", [])
        },
        key=lambda item: item[1],
    )
    return render(
        request,
        "reports/audit.html",
        {
            "report": report,
            "rows": rows,
            "kinds": kinds,
            "selected_kind": kind,
            "query": request.GET.get("q", "").strip(),
        },
    )


@login_required
def export_xlsx(request, pk):
    report = get_object_or_404(report_snapshots_for(request.user), pk=pk)
    content = export_report_xlsx(report)
    ReportAccessEvent.objects.create(
        report=report,
        action=ReportAccessEvent.Action.EXPORTED_XLSX,
        acted_by=request.user,
        metadata={
            "payload_sha256": report.payload_sha256,
            "report_version": report.version,
        },
    )
    filename = (
        f"ALMA_{report.cycle.year}_{report.report_type.lower()}_"
        f"{report.period.sequence}_v{report.version}.xlsx"
    )
    response = HttpResponse(
        content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
def latest_for_cycle(request, pk):
    cycle = get_object_or_404(ManagementCycle, pk=pk)
    latest = report_snapshots_for(request.user).filter(cycle=cycle).first()
    if latest is None:
        return redirect(f"{reverse('reports:generate')}?ciclo={cycle.pk}")
    return redirect("reports:detail", pk=latest.pk)
