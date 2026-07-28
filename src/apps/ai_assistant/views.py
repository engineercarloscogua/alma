from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render

from apps.planning.services import execution_queryset_for

from .forms import AssistantFeedbackForm, AssistantQuestionForm
from .services import (
    ask_assistant,
    documents_for_user,
    queries_for_user,
    submit_feedback,
)


@login_required
def dashboard(request):
    form = AssistantQuestionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            query = ask_assistant(form.cleaned_data["question"], request.user)
        except ValidationError as exc:
            for error in exc.messages:
                messages.error(request, error)
        else:
            return redirect("ai_assistant:detail", pk=query.pk)
    return render(
        request,
        "ai_assistant/dashboard.html",
        {
            "form": form,
            "recent_queries": queries_for_user(request.user)[:10],
            "authorized_documents": documents_for_user(request.user).count(),
            "visible_activities": execution_queryset_for(request.user).count(),
        },
    )


@login_required
def detail(request, pk):
    query = get_object_or_404(queries_for_user(request.user), pk=pk)
    feedback_form = None
    if query.asked_by_id == request.user.id and not hasattr(query, "feedback"):
        feedback_form = AssistantFeedbackForm()
    return render(
        request,
        "ai_assistant/detail.html",
        {
            "query": query,
            "feedback_form": feedback_form,
        },
    )


@login_required
def feedback(request, pk):
    query = get_object_or_404(queries_for_user(request.user), pk=pk, asked_by=request.user)
    if request.method != "POST":
        return redirect("ai_assistant:detail", pk=query.pk)
    form = AssistantFeedbackForm(request.POST)
    if form.is_valid():
        try:
            submit_feedback(
                query,
                request.user,
                rating=form.cleaned_data["rating"],
                comment=form.cleaned_data["comment"],
            )
        except ValidationError as exc:
            for error in exc.messages:
                messages.error(request, error)
        else:
            messages.success(request, "Gracias. La evaluación quedó registrada.")
    else:
        messages.error(request, "Revisa la valoración enviada.")
    return redirect("ai_assistant:detail", pk=query.pk)


@login_required
def corpus(request):
    documents = documents_for_user(request.user).prefetch_related("chunks")
    return render(
        request,
        "ai_assistant/corpus.html",
        {"documents": documents},
    )
