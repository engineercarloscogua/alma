import hashlib

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max

from apps.planning.services import can_edit_execution

from .models import EvidenceItem, EvidenceVersion


def _digest_upload(upload):
    hasher = hashlib.sha256()
    for chunk in upload.chunks():
        hasher.update(chunk)
    upload.seek(0)
    return hasher.hexdigest()


def _version_data(file, external_url):
    if file:
        return {
            "file": file,
            "original_filename": file.name,
            "mime_type": getattr(file, "content_type", "") or "",
            "size_bytes": file.size,
            "sha256": _digest_upload(file),
        }
    return {
        "external_url": external_url,
        "sha256": hashlib.sha256(external_url.encode("utf-8")).hexdigest(),
    }


@transaction.atomic
def create_evidence(
    execution, user, *, title, description="", file=None, external_url="", notes=""
):
    if not can_edit_execution(user, execution):
        raise PermissionDenied("No puede cargar evidencia en este seguimiento.")
    item = EvidenceItem.objects.create(
        execution=execution,
        title=title,
        description=description,
        created_by=user,
    )
    version = EvidenceVersion(
        item=item,
        version=1,
        notes=notes,
        uploaded_by=user,
        **_version_data(file, external_url),
    )
    version.full_clean()
    version.save()
    _record_event(execution, user)
    return item, version


@transaction.atomic
def add_evidence_version(item, user, *, file=None, external_url="", notes=""):
    item = (
        EvidenceItem.objects.select_for_update()
        .select_related("execution__period", "execution__responsible_actor")
        .get(pk=item.pk)
    )
    if not can_edit_execution(user, item.execution):
        raise PermissionDenied("No puede versionar esta evidencia.")
    next_version = (item.versions.aggregate(maximum=Max("version"))["maximum"] or 0) + 1
    version = EvidenceVersion(
        item=item,
        version=next_version,
        notes=notes,
        uploaded_by=user,
        **_version_data(file, external_url),
    )
    version.full_clean()
    version.save()
    _record_event(item.execution, user)
    return version


def _record_event(execution, user):
    from apps.approvals.models import WorkflowEvent

    latest_report = execution.progress_reports.first()
    WorkflowEvent.objects.create(
        execution=execution,
        action=WorkflowEvent.Action.EVIDENCE_ADDED,
        from_status=execution.status,
        to_status=execution.status,
        acted_by=user,
        report_version=latest_report.version if latest_report else None,
        evidence_count=execution.evidence_items.filter(is_active=True).count(),
    )
