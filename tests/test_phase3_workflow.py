from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.approvals.models import WorkflowEvent
from apps.approvals.services import transition_execution
from apps.evidence.services import add_evidence_version, create_evidence
from apps.governance.models import GovernanceReference
from apps.identity.models import UserRole
from apps.identity.permissions import has_active_role
from apps.organization.models import Actor
from apps.planning.models import (
    ActivityExecution,
    ManagementCycle,
    ReportingPeriod,
)
from apps.planning.services import create_progress_report, schedule_period
from apps.responsibilities.models import (
    ResponsibilityActivity,
    ResponsibilityAssignment,
)


@pytest.fixture
def phase3_data(db):
    users = get_user_model()
    head = users.objects.create_user(
        username="jefatura",
        email="jefatura@example.test",
        password="test-password",
    )
    worker = users.objects.create_user(
        username="profesional",
        email="profesional@example.test",
        password="test-password",
    )
    outsider = users.objects.create_user(
        username="otra.persona",
        email="otra@example.test",
        password="test-password",
    )
    admin = users.objects.create_user(
        username="admin.plataforma",
        email="admin@example.test",
        password="test-password",
    )
    head_actor = Actor.objects.create(
        name="Jefatura TH",
        kind=Actor.Kind.PERSON,
        relationship=Actor.Relationship.HEAD,
        user=head,
    )
    worker_actor = Actor.objects.create(
        name="Profesional de apoyo",
        kind=Actor.Kind.PERSON,
        relationship=Actor.Relationship.STAFF,
        user=worker,
    )
    UserRole.objects.create(user=admin, role=UserRole.Role.PLATFORM_ADMIN)
    macroprocess = GovernanceReference.objects.create(
        kind=GovernanceReference.Kind.MACROPROCESS,
        name="Gestión del talento humano",
    )
    activity = ResponsibilityActivity.objects.create(
        code="TH-2026-001",
        effective_year=2026,
        macroprocess=macroprocess,
        description="Ejecutar el plan institucional de capacitación",
        frequency="Trimestral",
        evidence_minimum="Informe y listado de asistencia",
        information_classification=(ResponsibilityActivity.InformationClassification.INTERNAL),
        supervision_control="Revisión de jefatura",
        source_status="Validado",
        lifecycle_status=ResponsibilityActivity.LifecycleStatus.ACTIVE,
        source_row_number=2,
        source_payload={},
    )
    ResponsibilityAssignment.objects.create(
        activity=activity,
        actor=worker_actor,
        role=ResponsibilityAssignment.Role.RESPONSIBLE,
        effective_year=2026,
        source_label="Profesional de apoyo",
        status=ResponsibilityAssignment.Status.ACTIVE,
    )
    cycle = ManagementCycle.objects.create(
        year=2026,
        name="Gestión TH 2026",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        status=ManagementCycle.Status.ACTIVE,
        created_by=head,
    )
    period = ReportingPeriod.objects.create(
        cycle=cycle,
        period_type=ReportingPeriod.PeriodType.QUARTERLY,
        sequence=1,
        name="Primer trimestre",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 3, 31),
        due_date=date(2026, 4, 10),
    )
    created, _ = schedule_period(period, head)
    assert created == 1
    execution = ActivityExecution.objects.get()
    return {
        "head": head,
        "head_actor": head_actor,
        "worker": worker,
        "worker_actor": worker_actor,
        "outsider": outsider,
        "admin": admin,
        "activity": activity,
        "period": period,
        "execution": execution,
    }


@pytest.mark.django_db
def test_one_sided_role_dates_are_supported():
    user = get_user_model().objects.create_user(username="rol.vigente", email="rol@example.test")
    UserRole.objects.create(
        user=user,
        role=UserRole.Role.STAFF,
        valid_from=date(2020, 1, 1),
    )

    assert has_active_role(user, UserRole.Role.STAFF)


@pytest.mark.django_db
def test_dashboard_is_scoped_to_the_responsible_actor(client, phase3_data):
    client.force_login(phase3_data["worker"])
    response = client.get(reverse("planning:dashboard"))

    assert response.status_code == 200
    worker_content = response.content.decode()
    assert phase3_data["activity"].code in worker_content
    assert "Personal · Rol evaluado" in worker_content
    assert "Mis actividades y entregas" in worker_content
    assert "Mi actividad" in worker_content
    assert "Persona evaluada" not in worker_content
    assert "Gestionar planeación" not in worker_content

    client.force_login(phase3_data["head"])
    head_response = client.get(reverse("planning:dashboard"))
    head_content = head_response.content.decode()
    assert head_response.status_code == 200
    assert "Jefatura · Rol evaluador" in head_content
    assert "Panel de evaluación y control" in head_content
    assert "Persona evaluada" in head_content
    assert "Gestionar planeación" in head_content

    client.force_login(phase3_data["outsider"])
    response = client.get(reverse("planning:dashboard"))
    assert phase3_data["activity"].code not in response.content.decode()

    phase3_data["worker_actor"].is_active = False
    phase3_data["worker_actor"].save()
    client.force_login(phase3_data["worker"])
    response = client.get(reverse("planning:dashboard"))
    assert phase3_data["activity"].code not in response.content.decode()


@pytest.mark.django_db
def test_submission_requires_report_and_evidence(tmp_path, settings, phase3_data):
    settings.MEDIA_ROOT = tmp_path
    execution = phase3_data["execution"]
    worker = phase3_data["worker"]

    with pytest.raises(ValidationError, match="avance"):
        transition_execution(execution, worker, WorkflowEvent.Action.SUBMITTED)

    first_report = create_progress_report(
        execution,
        worker,
        progress_percentage=35,
        summary="Se ejecutó la primera jornada.",
        risks="",
        next_steps="Completar el cronograma.",
    )
    assert first_report.version == 1

    with pytest.raises(ValidationError, match="evidencia"):
        transition_execution(execution, worker, WorkflowEvent.Action.SUBMITTED)

    upload = SimpleUploadedFile(
        "informe.pdf",
        b"contenido de prueba",
        content_type="application/pdf",
    )
    item, evidence = create_evidence(
        execution,
        worker,
        title="Informe de capacitación",
        file=upload,
    )
    assert evidence.version == 1
    assert len(evidence.sha256) == 64

    second = add_evidence_version(
        item,
        worker,
        external_url="https://example.test/evidencia-version-2",
    )
    assert second.version == 2

    phase3_data["period"].status = ReportingPeriod.Status.CLOSED
    phase3_data["period"].save()
    with pytest.raises(ValidationError, match="periodo cerrado"):
        transition_execution(execution, worker, WorkflowEvent.Action.SUBMITTED)
    phase3_data["period"].status = ReportingPeriod.Status.OPEN
    phase3_data["period"].save()

    event = transition_execution(execution, worker, WorkflowEvent.Action.SUBMITTED)
    assert event.to_status == ActivityExecution.Status.SUBMITTED
    assert event.report_version == 1
    assert event.evidence_count == 1


@pytest.mark.django_db
def test_only_head_can_decide_and_comment_is_required(tmp_path, settings, phase3_data):
    settings.MEDIA_ROOT = tmp_path
    execution = phase3_data["execution"]
    worker = phase3_data["worker"]
    create_progress_report(
        execution,
        worker,
        progress_percentage=50,
        summary="Avance listo para revisión.",
    )
    create_evidence(
        execution,
        worker,
        title="Informe",
        file=SimpleUploadedFile("informe.pdf", b"demo"),
    )
    transition_execution(execution, worker, WorkflowEvent.Action.SUBMITTED)

    with pytest.raises(PermissionDenied):
        transition_execution(execution, phase3_data["admin"], WorkflowEvent.Action.APPROVED)
    with pytest.raises(PermissionDenied):
        transition_execution(execution, worker, WorkflowEvent.Action.APPROVED)
    with pytest.raises(ValidationError, match="explicar"):
        transition_execution(execution, phase3_data["head"], WorkflowEvent.Action.RETURNED)

    returned = transition_execution(
        execution,
        phase3_data["head"],
        WorkflowEvent.Action.RETURNED,
        "Ajuste el alcance del informe.",
    )
    assert returned.to_status == ActivityExecution.Status.RETURNED
    assert WorkflowEvent.objects.filter(execution=execution).count() == 4


@pytest.mark.django_db
def test_evidence_download_requires_object_access(client, tmp_path, settings, phase3_data):
    settings.MEDIA_ROOT = tmp_path
    item, version = create_evidence(
        phase3_data["execution"],
        phase3_data["worker"],
        title="Soporte reservado",
        file=SimpleUploadedFile("soporte.pdf", b"reservado"),
    )
    assert item.pk
    url = reverse("evidence:download", args=[version.pk])

    client.force_login(phase3_data["worker"])
    assert client.get(url).status_code == 200

    client.force_login(phase3_data["outsider"])
    assert client.get(url).status_code == 404
