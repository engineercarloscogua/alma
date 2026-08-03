from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.governance.models import GovernanceReference
from apps.organization.models import Actor
from apps.planning.models import (
    ActivityExecution,
    AnnualActivityPlan,
    AnnualPlanChange,
    ManagementCycle,
    ProgressReport,
    ReportingPeriod,
)
from apps.planning.services import (
    activate_management_cycle,
    clone_management_cycle,
    configure_plan_item,
    create_activity_in_plan,
    create_management_cycle_from_catalog,
    cycle_readiness_issues,
    reassign_plan_item,
    schedule_period,
    set_plan_item_inclusion,
)
from apps.responsibilities.models import ResponsibilityActivity, ResponsibilityAssignment


@pytest.fixture
def annual_plan_data(db):
    users = get_user_model()
    head = users.objects.create_user(
        username="jefatura.anual",
        email="jefatura.anual@example.test",
        password="test-password",
    )
    outsider = users.objects.create_user(
        username="sin.permiso.anual",
        email="sin.permiso.anual@example.test",
        password="test-password",
    )
    worker_user = users.objects.create_user(
        username="responsable.2026",
        email="responsable.2026@example.test",
        password="test-password",
    )
    head_actor = Actor.objects.create(
        name="Jefatura TH anual",
        kind=Actor.Kind.PERSON,
        relationship=Actor.Relationship.HEAD,
        user=head,
    )
    worker = Actor.objects.create(
        name="Responsable original",
        kind=Actor.Kind.PERSON,
        relationship=Actor.Relationship.CONTRACTOR,
        user=worker_user,
    )
    replacement = Actor.objects.create(
        name="Responsable de reemplazo",
        kind=Actor.Kind.PERSON,
        relationship=Actor.Relationship.STAFF,
    )
    macroprocess = GovernanceReference.objects.create(
        kind=GovernanceReference.Kind.MACROPROCESS,
        name="Gestión del talento humano 7A",
    )
    activity = ResponsibilityActivity.objects.create(
        code="TH-PLAN-001",
        effective_year=2026,
        macroprocess=macroprocess,
        description="Ejecutar una actividad continua con seguimiento mensual",
        frequency="Continua",
        evidence_minimum="Informe mensual",
        information_classification=ResponsibilityActivity.InformationClassification.INTERNAL,
        supervision_control="Revisión de jefatura",
        source_status="Validado",
        lifecycle_status=ResponsibilityActivity.LifecycleStatus.ACTIVE,
        source_row_number=1,
        source_payload={},
    )
    source_cycle = ManagementCycle.objects.create(
        year=2026,
        name="Gestión TH 2026",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        status=ManagementCycle.Status.ACTIVE,
        created_by=head,
    )
    source_period = ReportingPeriod.objects.create(
        cycle=source_cycle,
        period_type=ReportingPeriod.PeriodType.MONTHLY,
        sequence=1,
        name="Enero 2026",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
        due_date=date(2026, 2, 10),
    )
    source_plan = AnnualActivityPlan.objects.create(
        cycle=source_cycle,
        activity=activity,
        responsible_actor=worker,
        execution_frequency=AnnualActivityPlan.ExecutionFrequency.CONTINUOUS,
        monitoring_frequency=AnnualActivityPlan.MonitoringFrequency.MONTHLY,
        planned_start_date=date(2026, 1, 1),
        planned_end_date=date(2026, 12, 31),
        target_date=date(2026, 12, 31),
        change_reason="Planeación inicial",
        created_by=head,
        updated_by=head,
    )
    source_execution = ActivityExecution.objects.create(
        activity=activity,
        plan_item=source_plan,
        period=source_period,
        responsible_actor=worker,
        progress_percentage=Decimal("45"),
        created_by=head,
        updated_by=head,
    )
    return {
        "head": head,
        "head_actor": head_actor,
        "outsider": outsider,
        "worker": worker,
        "replacement": replacement,
        "macroprocess": macroprocess,
        "activity": activity,
        "source_cycle": source_cycle,
        "source_period": source_period,
        "source_plan": source_plan,
        "source_execution": source_execution,
    }


@pytest.mark.django_db
def test_clone_copies_structure_without_dates_or_results(annual_plan_data):
    target = clone_management_cycle(
        annual_plan_data["source_cycle"],
        target_year=2027,
        name="Gestión TH 2027",
        user=annual_plan_data["head"],
    )

    assert target.status == ManagementCycle.Status.DRAFT
    assert target.cloned_from == annual_plan_data["source_cycle"]
    assert target.start_date is None
    assert target.end_date is None

    cloned_period = target.periods.get()
    assert cloned_period.name == "Enero 2027"
    assert cloned_period.status == ReportingPeriod.Status.DRAFT
    assert cloned_period.start_date is None
    assert cloned_period.due_date is None

    cloned_plan = target.activity_plans.get()
    assert cloned_plan.source_plan == annual_plan_data["source_plan"]
    assert cloned_plan.activity == annual_plan_data["activity"]
    assert cloned_plan.responsible_actor == annual_plan_data["worker"]
    assert cloned_plan.planned_start_date is None
    assert cloned_plan.target_date is None
    assert cloned_plan.executions.count() == 0
    assert (
        AnnualPlanChange.objects.filter(
            plan_item=cloned_plan,
            action=AnnualPlanChange.Action.CLONED,
        ).count()
        == 1
    )
    assert annual_plan_data["source_execution"].progress_percentage == Decimal("45")


@pytest.mark.django_db
def test_evaluated_user_can_preview_pending_delivery_without_creating_results(
    client,
    annual_plan_data,
):
    target = clone_management_cycle(
        annual_plan_data["source_cycle"],
        target_year=2027,
        name="Gestión TH 2027",
        user=annual_plan_data["head"],
    )
    cloned_plan = target.activity_plans.get()

    client.force_login(annual_plan_data["worker"].user)
    dashboard = client.get(reverse("planning:dashboard"))
    dashboard_content = dashboard.content.decode()
    assert dashboard.status_code == 200
    assert "1 actividades asignadas están en preparación" in dashboard_content
    assert "Ver cómo reportaré" in dashboard_content

    preview_url = reverse(
        "planning:plan_item_submission_preview",
        kwargs={"pk": cloned_plan.pk},
    )
    preview = client.get(preview_url)
    preview_content = preview.content.decode()
    assert preview.status_code == 200
    assert "Así responderá el profesional" in preview_content
    assert "Archivo físico digitalizado" in preview_content
    assert "Enviar a revisión" in preview_content
    assert "disabled" in preview_content
    assert ActivityExecution.objects.filter(period__cycle=target).count() == 0

    client.force_login(annual_plan_data["outsider"])
    assert client.get(preview_url).status_code == 403

    client.force_login(annual_plan_data["head"])
    head_preview = client.get(preview_url)
    assert head_preview.status_code == 200
    assert "Vista previa del rol evaluado" in head_preview.content.decode()


@pytest.mark.django_db
def test_clone_rejects_duplicate_past_year_and_unauthorized_user(annual_plan_data):
    with pytest.raises(ValidationError, match="posterior"):
        clone_management_cycle(
            annual_plan_data["source_cycle"],
            target_year=2025,
            name="Gestión 2025",
            user=annual_plan_data["head"],
        )
    with pytest.raises(PermissionDenied):
        clone_management_cycle(
            annual_plan_data["source_cycle"],
            target_year=2027,
            name="Gestión 2027",
            user=annual_plan_data["outsider"],
        )

    clone_management_cycle(
        annual_plan_data["source_cycle"],
        target_year=2027,
        name="Gestión 2027",
        user=annual_plan_data["head"],
    )
    with pytest.raises(ValidationError, match="Ya existe"):
        clone_management_cycle(
            annual_plan_data["source_cycle"],
            target_year=2027,
            name="Gestión 2027 duplicada",
            user=annual_plan_data["head"],
        )

    annual_plan_data["source_cycle"].status = ManagementCycle.Status.DRAFT
    annual_plan_data["source_cycle"].save()
    with pytest.raises(ValidationError, match="ciclo de origen"):
        clone_management_cycle(
            annual_plan_data["source_cycle"],
            target_year=2028,
            name="Gestión 2028",
            user=annual_plan_data["head"],
        )


@pytest.mark.django_db
def test_draft_cycle_must_be_complete_before_activation(annual_plan_data):
    target = clone_management_cycle(
        annual_plan_data["source_cycle"],
        target_year=2027,
        name="Gestión TH 2027",
        user=annual_plan_data["head"],
    )
    assert cycle_readiness_issues(target)
    with pytest.raises(ValidationError):
        activate_management_cycle(target, annual_plan_data["head"])

    target.start_date = date(2027, 1, 1)
    target.end_date = date(2027, 12, 31)
    target.save()
    period = target.periods.get()
    period.start_date = date(2027, 1, 1)
    period.end_date = date(2027, 1, 31)
    period.due_date = date(2027, 2, 10)
    period.save()
    plan_item = target.activity_plans.get()
    configure_plan_item(
        plan_item,
        annual_plan_data["head"],
        reason="Concertación de fechas para 2027",
        responsible_actor=annual_plan_data["worker"],
        execution_frequency=AnnualActivityPlan.ExecutionFrequency.CONTINUOUS,
        monitoring_frequency=AnnualActivityPlan.MonitoringFrequency.MONTHLY,
        planned_start_date=date(2027, 1, 1),
        planned_end_date=date(2027, 12, 31),
        target_date=date(2027, 12, 31),
    )

    assert cycle_readiness_issues(target) == []
    activate_management_cycle(target, annual_plan_data["head"])
    target.refresh_from_db()
    period.refresh_from_db()
    assert target.status == ManagementCycle.Status.ACTIVE
    assert target.activated_at is not None
    assert period.status == ReportingPeriod.Status.OPEN


@pytest.mark.django_db
def test_schedule_uses_monitoring_frequency_and_skips_excluded_items(annual_plan_data):
    cycle = annual_plan_data["source_cycle"]
    second_activity = ResponsibilityActivity.objects.create(
        code="TH-PLAN-002",
        effective_year=2026,
        macroprocess=annual_plan_data["macroprocess"],
        description="Actividad anual que no aplica",
        frequency="Anual",
        evidence_minimum="Acta",
        information_classification=ResponsibilityActivity.InformationClassification.PUBLIC,
        supervision_control="Verificación anual",
        source_status="Validado",
        lifecycle_status=ResponsibilityActivity.LifecycleStatus.ACTIVE,
        source_row_number=2,
        source_payload={},
    )
    AnnualActivityPlan.objects.create(
        cycle=cycle,
        activity=second_activity,
        responsible_actor=annual_plan_data["worker"],
        inclusion_status=AnnualActivityPlan.InclusionStatus.EXCLUDED,
        execution_frequency=AnnualActivityPlan.ExecutionFrequency.ANNUAL,
        monitoring_frequency=AnnualActivityPlan.MonitoringFrequency.MONTHLY,
        planned_start_date=date(2026, 1, 1),
        planned_end_date=date(2026, 12, 31),
        target_date=date(2026, 12, 31),
        created_by=annual_plan_data["head"],
        updated_by=annual_plan_data["head"],
    )

    created, existing = schedule_period(
        annual_plan_data["source_period"],
        annual_plan_data["head"],
    )
    assert created == 0
    assert existing == 1
    assert ActivityExecution.objects.filter(activity=second_activity).count() == 0


@pytest.mark.django_db
def test_reassignment_preserves_history_and_updates_only_pristine_future_work(
    annual_plan_data,
):
    cycle = annual_plan_data["source_cycle"]
    plan_item = annual_plan_data["source_plan"]
    ProgressReport.objects.create(
        execution=annual_plan_data["source_execution"],
        version=1,
        progress_percentage=Decimal("45"),
        summary="Avance histórico",
        reported_by=annual_plan_data["head"],
    )
    february = ReportingPeriod.objects.create(
        cycle=cycle,
        period_type=ReportingPeriod.PeriodType.MONTHLY,
        sequence=2,
        name="Febrero 2026",
        start_date=date(2026, 2, 1),
        end_date=date(2026, 2, 28),
        due_date=date(2026, 3, 10),
    )
    schedule_period(february, annual_plan_data["head"])
    future_execution = ActivityExecution.objects.get(period=february)

    _, updated = reassign_plan_item(
        plan_item,
        annual_plan_data["head"],
        responsible_actor=annual_plan_data["replacement"],
        effective_from=date(2026, 2, 1),
        reason="Redistribución aprobada por la jefatura",
    )

    annual_plan_data["source_execution"].refresh_from_db()
    future_execution.refresh_from_db()
    plan_item.refresh_from_db()
    assert updated == 1
    assert annual_plan_data["source_execution"].responsible_actor == annual_plan_data["worker"]
    assert future_execution.responsible_actor == annual_plan_data["replacement"]
    assert plan_item.responsible_actor == annual_plan_data["replacement"]
    change = plan_item.changes.get(action=AnnualPlanChange.Action.REASSIGNED)
    assert change.after_snapshot["future_executions_reassigned"] == 1


@pytest.mark.django_db
def test_inclusion_changes_are_audited_without_deleting_activity(annual_plan_data):
    plan_item = annual_plan_data["source_plan"]
    annual_plan_data["source_cycle"].status = ManagementCycle.Status.DRAFT
    annual_plan_data["source_cycle"].save()

    set_plan_item_inclusion(
        plan_item,
        annual_plan_data["head"],
        included=False,
        reason="No aplica por suspensión temporal del programa",
    )
    plan_item.refresh_from_db()
    assert plan_item.inclusion_status == AnnualActivityPlan.InclusionStatus.EXCLUDED
    assert ResponsibilityActivity.objects.filter(pk=annual_plan_data["activity"].pk).exists()
    assert plan_item.changes.get().action == AnnualPlanChange.Action.EXCLUDED


@pytest.mark.django_db
def test_head_can_manage_plan_views_and_outsider_cannot(client, annual_plan_data):
    client.force_login(annual_plan_data["head"])
    response = client.get(
        reverse(
            "planning:annual_plan_detail",
            kwargs={"pk": annual_plan_data["source_cycle"].pk},
        )
    )
    assert response.status_code == 200
    assert "TH-PLAN-001" in response.content.decode()

    client.force_login(annual_plan_data["outsider"])
    response = client.get(
        reverse(
            "planning:annual_plan_detail",
            kwargs={"pk": annual_plan_data["source_cycle"].pk},
        )
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_head_can_add_a_new_activity_to_a_draft_plan(annual_plan_data):
    cycle = annual_plan_data["source_cycle"]
    cycle.status = ManagementCycle.Status.DRAFT
    cycle.save()

    plan_item = create_activity_in_plan(
        cycle,
        annual_plan_data["head"],
        code="TH-PLAN-NUEVA",
        description="Nueva actividad acordada para la vigencia",
        macroprocess=annual_plan_data["macroprocess"],
        evidence_minimum="Acta de cumplimiento",
        information_classification=ResponsibilityActivity.InformationClassification.INTERNAL,
        supervision_control="Aprobación de jefatura",
        responsible_actor=annual_plan_data["replacement"],
        execution_frequency=AnnualActivityPlan.ExecutionFrequency.ONCE,
        monitoring_frequency=AnnualActivityPlan.MonitoringFrequency.MILESTONE,
        planned_start_date=date(2026, 4, 1),
        planned_end_date=date(2026, 6, 30),
        target_date=date(2026, 6, 30),
        reason="Nuevo requerimiento institucional",
    )

    assert plan_item.activity.code == "TH-PLAN-NUEVA"
    assert plan_item.activity.effective_year == 2026
    assert plan_item.changes.get().action == AnnualPlanChange.Action.CREATED


@pytest.mark.django_db
def test_catalog_creates_an_audited_draft_plan_without_results(annual_plan_data):
    activity = ResponsibilityActivity.objects.create(
        code="TH-CATALOG-2028",
        effective_year=2028,
        macroprocess=annual_plan_data["macroprocess"],
        description="Actividad proveniente del catálogo validado",
        frequency="Mensual",
        evidence_minimum="Informe mensual",
        information_classification=ResponsibilityActivity.InformationClassification.INTERNAL,
        supervision_control="Revisión de jefatura",
        source_status="Preparación",
        source_row_number=3,
        source_payload={},
    )
    ResponsibilityAssignment.objects.create(
        activity=activity,
        actor=annual_plan_data["worker"],
        role=ResponsibilityAssignment.Role.RESPONSIBLE,
        effective_year=2028,
        source_label=annual_plan_data["worker"].name,
        is_primary=True,
    )

    cycle, summary = create_management_cycle_from_catalog(
        year=2028,
        name="Gestión TH 2028",
        user=annual_plan_data["head"],
    )

    assert cycle.status == ManagementCycle.Status.DRAFT
    assert cycle.start_date is None
    assert summary == {
        "activities": 1,
        "periods": 20,
        "co_responsible_activities": 0,
    }
    plan_item = cycle.activity_plans.get()
    assert plan_item.responsible_actor == annual_plan_data["worker"]
    assert plan_item.execution_frequency == AnnualActivityPlan.ExecutionFrequency.MONTHLY
    assert plan_item.planned_start_date is None
    assert plan_item.changes.get().action == AnnualPlanChange.Action.CREATED
    assert ActivityExecution.objects.filter(period__cycle=cycle).count() == 0
