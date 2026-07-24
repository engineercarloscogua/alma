from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render

from apps.planning.services import can_edit_execution, execution_queryset_for

from .forms import EvidenceForm, EvidenceVersionForm
from .models import EvidenceItem, EvidenceVersion
from .services import add_evidence_version, create_evidence


@login_required
def evidence_create(request, execution_pk):
    execution = get_object_or_404(
        execution_queryset_for(request.user), pk=execution_pk
    )
    if not can_edit_execution(request.user, execution):
        raise PermissionDenied
    form = EvidenceForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        create_evidence(execution, request.user, **form.cleaned_data)
        messages.success(request, "Evidencia registrada y protegida.")
        return redirect("planning:execution_detail", pk=execution.pk)
    return render(
        request,
        "planning/form.html",
        {"form": form, "title": f"Nueva evidencia · {execution.activity.code}"},
    )


@login_required
def evidence_version_create(request, pk):
    item = get_object_or_404(
        EvidenceItem.objects.select_related("execution"),
        pk=pk,
        execution__in=execution_queryset_for(request.user),
    )
    if not can_edit_execution(request.user, item.execution):
        raise PermissionDenied
    form = EvidenceVersionForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        add_evidence_version(item, request.user, **form.cleaned_data)
        messages.success(request, "Nueva versión de evidencia registrada.")
        return redirect("planning:execution_detail", pk=item.execution_id)
    return render(
        request,
        "planning/form.html",
        {"form": form, "title": f"Nueva versión · {item.title}"},
    )


@login_required
def evidence_download(request, pk):
    version = get_object_or_404(
        EvidenceVersion.objects.select_related("item__execution"),
        pk=pk,
        item__execution__in=execution_queryset_for(request.user),
    )
    if not version.file:
        raise PermissionDenied("Esta evidencia corresponde a un enlace externo.")
    filename = version.original_filename or Path(version.file.name).name
    return FileResponse(
        version.file.open("rb"),
        as_attachment=True,
        filename=filename,
        content_type=version.mime_type or "application/octet-stream",
    )
