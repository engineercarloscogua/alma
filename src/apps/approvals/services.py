from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.identity.permissions import is_th_head, user_actor
from apps.planning.models import ActivityExecution

from .models import WorkflowEvent

TRANSITIONS = {
    WorkflowEvent.Action.SUBMITTED: (
        {ActivityExecution.Status.DRAFT, ActivityExecution.Status.RETURNED},
        ActivityExecution.Status.SUBMITTED,
    ),
    WorkflowEvent.Action.APPROVED: (
        {ActivityExecution.Status.SUBMITTED},
        ActivityExecution.Status.APPROVED,
    ),
    WorkflowEvent.Action.RETURNED: (
        {ActivityExecution.Status.SUBMITTED},
        ActivityExecution.Status.RETURNED,
    ),
    WorkflowEvent.Action.REJECTED: (
        {ActivityExecution.Status.SUBMITTED},
        ActivityExecution.Status.REJECTED,
    ),
    WorkflowEvent.Action.CLOSED: (
        {ActivityExecution.Status.APPROVED},
        ActivityExecution.Status.CLOSED,
    ),
}


@transaction.atomic
def transition_execution(execution, user, action, comment=""):
    execution = (
        ActivityExecution.objects.select_for_update()
        .select_related("responsible_actor", "period")
        .get(pk=execution.pk)
    )
    if action not in TRANSITIONS:
        raise ValidationError("Acción no reconocida.")
    allowed_from, to_status = TRANSITIONS[action]
    if execution.status not in allowed_from:
        raise ValidationError("La transición no corresponde al estado actual.")

    if action == WorkflowEvent.Action.SUBMITTED:
        actor = user_actor(user)
        if actor is None or not actor.is_active or actor.pk != execution.responsible_actor_id:
            raise PermissionDenied("Solo la persona responsable puede enviar el avance.")
        if execution.period.status != execution.period.Status.OPEN:
            raise ValidationError("No puede enviar avances de un periodo cerrado.")
        latest_report = execution.progress_reports.first()
        evidence_count = (
            execution.evidence_items.filter(is_active=True, versions__isnull=False)
            .distinct()
            .count()
        )
        if latest_report is None:
            raise ValidationError("Registre un avance antes de enviarlo.")
        if evidence_count == 0:
            raise ValidationError("Adjunte al menos una evidencia antes de enviarlo.")
    else:
        if not is_th_head(user):
            raise PermissionDenied("La decisión corresponde a la jefatura de TH.")
        latest_report = execution.progress_reports.first()
        evidence_count = (
            execution.evidence_items.filter(is_active=True, versions__isnull=False)
            .distinct()
            .count()
        )
        if (
            action
            in {
                WorkflowEvent.Action.RETURNED,
                WorkflowEvent.Action.REJECTED,
            }
            and not comment.strip()
        ):
            raise ValidationError("Debe explicar la devolución o el rechazo.")

    previous = execution.status
    execution.status = to_status
    execution.updated_by = user
    now = timezone.now()
    if action == WorkflowEvent.Action.SUBMITTED:
        execution.submitted_at = now
    else:
        execution.reviewed_at = now
    execution.save()

    return WorkflowEvent.objects.create(
        execution=execution,
        action=action,
        from_status=previous,
        to_status=to_status,
        comment=comment.strip(),
        acted_by=user,
        report_version=latest_report.version if latest_report else None,
        evidence_count=evidence_count,
    )
