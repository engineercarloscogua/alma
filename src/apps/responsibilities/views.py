from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, render

from apps.governance.models import GovernanceReference, SourceRequirement
from apps.identity.permissions import is_platform_admin, is_th_head, user_actor
from apps.organization.models import Actor

from .models import (
    ActivityReference,
    MatrixImportRun,
    ResponsibilityActivity,
    ResponsibilityAssignment,
)
from .services import coverage_targets, duplicate_activity_metadata


def responsibility_activities_for(user):
    queryset = ResponsibilityActivity.objects.all()
    if not user.is_authenticated:
        return queryset.none()
    if user.is_superuser or is_platform_admin(user) or is_th_head(user):
        return queryset
    actor = user_actor(user)
    if actor is None or not actor.is_active:
        return queryset.none()
    return queryset.filter(assignments__actor=actor).distinct()


def _selected_year(request, queryset):
    available_years = list(
        queryset.order_by("-effective_year").values_list("effective_year", flat=True).distinct()
    )
    raw_year = request.GET.get("anio", "").strip()
    selected_year = int(raw_year) if raw_year.isdigit() else None
    if selected_year not in available_years:
        selected_year = available_years[0] if available_years else None
    return selected_year, available_years


@login_required
def catalog(request):
    accessible = responsibility_activities_for(request.user)
    can_manage = (
        request.user.is_superuser or is_platform_admin(request.user) or is_th_head(request.user)
    )
    viewer_actor = None if can_manage else user_actor(request.user)
    selected_year, years = _selected_year(request, accessible)
    base_year_queryset = accessible.filter(effective_year=selected_year)
    activities = base_year_queryset

    query = request.GET.get("q", "").strip()
    actor_id = request.GET.get("responsable", "").strip()
    role = request.GET.get("rol", "").strip()
    macroprocess_id = request.GET.get("macroproceso", "").strip()
    classification = request.GET.get("clasificacion", "").strip()

    if query:
        activities = activities.filter(
            Q(code__icontains=query)
            | Q(description__icontains=query)
            | Q(evidence_minimum__icontains=query)
            | Q(assignments__actor__name__icontains=query)
            | Q(references__reference__name__icontains=query)
        )
    if viewer_actor and role in ResponsibilityAssignment.Role.values:
        activities = activities.filter(
            assignments__actor=viewer_actor,
            assignments__role=role,
        )
    else:
        assignment_filters = {}
        if actor_id:
            assignment_filters["assignments__actor_id"] = actor_id
        if role in ResponsibilityAssignment.Role.values:
            assignment_filters["assignments__role"] = role
        if assignment_filters:
            activities = activities.filter(**assignment_filters)
    if macroprocess_id:
        activities = activities.filter(macroprocess_id=macroprocess_id)
    if classification in ResponsibilityActivity.InformationClassification.values:
        activities = activities.filter(information_classification=classification)

    assignment_queryset = ResponsibilityAssignment.objects.select_related("actor").order_by(
        "role", "position", "actor__name"
    )
    reference_queryset = ActivityReference.objects.select_related("reference").order_by(
        "reference__kind", "position"
    )
    duplicate_counts, duplicate_group_count, duplicate_row_count = duplicate_activity_metadata(
        base_year_queryset.only("id", "description")
    )
    if request.GET.get("repetidas") == "1":
        activities = activities.filter(pk__in=duplicate_counts)
    activities = (
        activities.select_related("macroprocess", "origin_requirement")
        .prefetch_related(
            Prefetch(
                "assignments",
                queryset=assignment_queryset,
                to_attr="raci_assignments",
            ),
            Prefetch(
                "references",
                queryset=reference_queryset,
                to_attr="coverage_references",
            ),
        )
        .annotate(
            responsible_count=Count(
                "assignments",
                filter=Q(assignments__role=ResponsibilityAssignment.Role.RESPONSIBLE),
                distinct=True,
            ),
            reference_count=Count("references", distinct=True),
        )
        .distinct()
        .order_by("code")
    )
    page = Paginator(activities, 25).get_page(request.GET.get("page"))
    for activity in page.object_list:
        activity.responsible_assignments = [
            item
            for item in activity.raci_assignments
            if item.role == ResponsibilityAssignment.Role.RESPONSIBLE
        ]
        activity.accountable_assignments = [
            item
            for item in activity.raci_assignments
            if item.role == ResponsibilityAssignment.Role.ACCOUNTABLE
        ]
        activity.coverage_targets = coverage_targets(activity)
        activity.duplicate_count = duplicate_counts.get(activity.pk, 0)
        activity.viewer_assignments = (
            [item for item in activity.raci_assignments if item.actor_id == viewer_actor.pk]
            if viewer_actor
            else []
        )

    actor_ids = base_year_queryset.values_list("assignments__actor_id", flat=True)
    actors = Actor.objects.filter(id__in=actor_ids, is_active=True).distinct().order_by("name")
    macroprocesses = (
        GovernanceReference.objects.filter(
            kind=GovernanceReference.Kind.MACROPROCESS,
            activities__in=base_year_queryset,
        )
        .distinct()
        .order_by("name")
    )
    latest_import = MatrixImportRun.objects.filter(
        effective_year=selected_year,
        status=MatrixImportRun.Status.SUCCESS,
        dry_run=False,
    ).first()
    summary = {
        "activities": base_year_queryset.count(),
        "actors": actors.count(),
        "requirements": SourceRequirement.objects.filter(
            effective_year=selected_year,
            activity__in=base_year_queryset,
        ).count(),
        "references": ActivityReference.objects.filter(activity__in=base_year_queryset).count(),
    }
    return render(
        request,
        "responsibilities/catalog.html",
        {
            "page": page,
            "years": years,
            "selected_year": selected_year,
            "actors": actors,
            "macroprocesses": macroprocesses,
            "role_choices": ResponsibilityAssignment.Role.choices,
            "classification_choices": (ResponsibilityActivity.InformationClassification.choices),
            "query": query,
            "selected_actor": actor_id,
            "selected_role": role,
            "selected_macroprocess": macroprocess_id,
            "selected_classification": classification,
            "summary": summary,
            "latest_import": latest_import,
            "duplicate_group_count": duplicate_group_count,
            "duplicate_row_count": duplicate_row_count,
            "showing_repeated": request.GET.get("repetidas") == "1",
            "can_manage": can_manage,
            "personal_view": viewer_actor is not None,
        },
    )


@login_required
def activity_detail(request, pk):
    can_manage = (
        request.user.is_superuser or is_platform_admin(request.user) or is_th_head(request.user)
    )
    viewer_actor = None if can_manage else user_actor(request.user)
    activity = get_object_or_404(
        responsibility_activities_for(request.user)
        .select_related("macroprocess", "origin_requirement__document")
        .prefetch_related(
            Prefetch(
                "assignments",
                queryset=ResponsibilityAssignment.objects.select_related("actor").order_by(
                    "role", "position", "actor__name"
                ),
            ),
            Prefetch(
                "references",
                queryset=ActivityReference.objects.select_related("reference").order_by(
                    "reference__kind", "position"
                ),
            ),
        ),
        pk=pk,
    )
    assignments = list(activity.assignments.all())
    references = list(activity.references.all())
    activity.coverage_references = references
    viewer_assignments = (
        [item for item in assignments if item.actor_id == viewer_actor.pk] if viewer_actor else []
    )
    assignments_by_role = [
        {
            "code": value,
            "label": label,
            "items": [item for item in assignments if item.role == value],
        }
        for value, label in ResponsibilityAssignment.Role.choices
    ]
    references_by_kind = []
    for kind, label in GovernanceReference.Kind.choices:
        items = [item for item in references if item.reference.kind == kind]
        if items:
            references_by_kind.append({"code": kind, "label": label, "items": items})
    return render(
        request,
        "responsibilities/activity_detail.html",
        {
            "activity": activity,
            "assignments_by_role": assignments_by_role,
            "references_by_kind": references_by_kind,
            "coverage_targets": coverage_targets(activity),
            "viewer_assignments": viewer_assignments,
            "personal_view": viewer_actor is not None,
        },
    )
