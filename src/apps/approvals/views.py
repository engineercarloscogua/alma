from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from apps.identity.permissions import is_th_head, user_actor
from apps.planning.services import execution_queryset_for

from .forms import DecisionForm
from .models import WorkflowEvent
from .services import transition_execution


@login_required
def execution_action(request, pk, action):
    execution = get_object_or_404(execution_queryset_for(request.user), pk=pk)
    try:
        normalized_action = WorkflowEvent.Action(action.upper())
    except ValueError:
        raise Http404("Acción no reconocida.") from None
    if normalized_action == WorkflowEvent.Action.SUBMITTED:
        actor = user_actor(request.user)
        if actor is None or actor.pk != execution.responsible_actor_id:
            raise PermissionDenied
    elif not is_th_head(request.user):
        raise PermissionDenied

    form = DecisionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            transition_execution(
                execution,
                request.user,
                normalized_action,
                form.cleaned_data["comment"],
            )
        except ValidationError as exc:
            for error in exc.messages:
                messages.error(request, error)
        else:
            messages.success(request, "La decisión quedó registrada en la trazabilidad.")
        return redirect("planning:execution_detail", pk=execution.pk)
    return render(
        request,
        "approvals/decision.html",
        {
            "form": form,
            "execution": execution,
            "action": normalized_action,
            "action_label": WorkflowEvent.Action(normalized_action).label,
        },
    )
