import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.governance.models import GovernanceReference
from apps.organization.models import Actor
from apps.responsibilities.models import (
    ActivityReference,
    ResponsibilityActivity,
    ResponsibilityAssignment,
)


@pytest.fixture
def responsibility_catalog_data(db):
    users = get_user_model()
    head_user = users.objects.create_user(
        username="jefatura.catalogo",
        email="jefatura.catalogo@example.test",
        password="test-password",
    )
    worker_user = users.objects.create_user(
        username="persona.catalogo",
        email="persona.catalogo@example.test",
        password="test-password",
    )
    outsider = users.objects.create_user(
        username="sin.asignacion",
        email="sin.asignacion@example.test",
        password="test-password",
    )
    Actor.objects.create(
        name="Jefatura sintética",
        kind=Actor.Kind.PERSON,
        relationship=Actor.Relationship.HEAD,
        user=head_user,
    )
    worker = Actor.objects.create(
        name="Responsable sintética",
        kind=Actor.Kind.PERSON,
        relationship=Actor.Relationship.STAFF,
        user=worker_user,
    )
    authority = Actor.objects.create(
        name="Autoridad sintética",
        kind=Actor.Kind.ORGANIZATIONAL,
        relationship=Actor.Relationship.OTHER,
    )
    macroprocess = GovernanceReference.objects.create(
        kind=GovernanceReference.Kind.MACROPROCESS,
        name="Macroproceso sintético",
    )
    policy = GovernanceReference.objects.create(
        kind=GovernanceReference.Kind.POLICY,
        name="Política sintética",
    )
    external = GovernanceReference.objects.create(
        kind=GovernanceReference.Kind.EXTERNAL_REQUIREMENT,
        name="Matriz GETH; FURAG; MIPG; CP-GTH-01.01",
    )
    assigned = ResponsibilityActivity.objects.create(
        code="CAT-001",
        effective_year=2026,
        macroprocess=macroprocess,
        description="Actividad asignada para verificar el catálogo",
        frequency="Mensual",
        evidence_minimum="Informe sintético",
        information_classification=ResponsibilityActivity.InformationClassification.INTERNAL,
        supervision_control="Revisión de jefatura",
        source_status="Preparación",
        source_row_number=1,
        source_payload={},
    )
    other = ResponsibilityActivity.objects.create(
        code="CAT-002",
        effective_year=2026,
        macroprocess=macroprocess,
        description="Actividad no asignada a la persona",
        frequency="Anual",
        evidence_minimum="Acta sintética",
        information_classification=ResponsibilityActivity.InformationClassification.PUBLIC,
        supervision_control="Control institucional",
        source_status="Preparación",
        source_row_number=2,
        source_payload={},
    )
    repeated = ResponsibilityActivity.objects.create(
        code="CAT-003",
        effective_year=2026,
        macroprocess=macroprocess,
        description="Actividad asignada para verificar el catálogo",
        frequency="Mensual",
        evidence_minimum="Informe sintético",
        information_classification=ResponsibilityActivity.InformationClassification.INTERNAL,
        supervision_control="Revisión de jefatura",
        source_status="Preparación",
        source_row_number=3,
        source_payload={},
    )
    supported = ResponsibilityActivity.objects.create(
        code="CAT-004",
        effective_year=2026,
        macroprocess=macroprocess,
        description="Actividad en la que la persona brinda apoyo",
        frequency="Trimestral",
        evidence_minimum="Registro sintético",
        information_classification=ResponsibilityActivity.InformationClassification.INTERNAL,
        supervision_control="Revisión de apoyo",
        source_status="Preparación",
        source_row_number=4,
        source_payload={},
    )
    ResponsibilityAssignment.objects.create(
        activity=assigned,
        actor=worker,
        role=ResponsibilityAssignment.Role.RESPONSIBLE,
        effective_year=2026,
        source_label=worker.name,
        is_primary=True,
    )
    ResponsibilityAssignment.objects.create(
        activity=assigned,
        actor=authority,
        role=ResponsibilityAssignment.Role.ACCOUNTABLE,
        effective_year=2026,
        source_label=authority.name,
    )
    ResponsibilityAssignment.objects.create(
        activity=other,
        actor=authority,
        role=ResponsibilityAssignment.Role.RESPONSIBLE,
        effective_year=2026,
        source_label=authority.name,
        is_primary=True,
    )
    ResponsibilityAssignment.objects.create(
        activity=repeated,
        actor=authority,
        role=ResponsibilityAssignment.Role.RESPONSIBLE,
        effective_year=2026,
        source_label=authority.name,
        is_primary=True,
    )
    ResponsibilityAssignment.objects.create(
        activity=supported,
        actor=authority,
        role=ResponsibilityAssignment.Role.RESPONSIBLE,
        effective_year=2026,
        source_label=authority.name,
        is_primary=True,
    )
    ResponsibilityAssignment.objects.create(
        activity=supported,
        actor=worker,
        role=ResponsibilityAssignment.Role.CONSULTED,
        effective_year=2026,
        source_label=worker.name,
    )
    ActivityReference.objects.create(
        activity=assigned,
        reference=policy,
        source_label=policy.name,
    )
    ActivityReference.objects.create(
        activity=assigned,
        reference=external,
        source_label=external.name,
    )
    return {
        "head": head_user,
        "worker": worker_user,
        "outsider": outsider,
        "worker_actor": worker,
        "authority_actor": authority,
        "assigned": assigned,
        "other": other,
        "repeated": repeated,
        "supported": supported,
    }


@pytest.mark.django_db
def test_head_can_filter_and_open_full_responsibility_catalog(
    client,
    responsibility_catalog_data,
):
    client.force_login(responsibility_catalog_data["head"])
    response = client.get(
        reverse("responsibilities:catalog"),
        {
            "responsable": responsibility_catalog_data["worker_actor"].pk,
            "rol": ResponsibilityAssignment.Role.RESPONSIBLE,
        },
    )

    assert response.status_code == 200
    content = response.content.decode()
    assert "CAT-001" in content
    assert "CAT-002" not in content
    assert "Responsable sintética" in content
    assert "Política" in content
    assert "FURAG" in content
    assert "Autoevaluación GETH" in content

    accountable = client.get(
        reverse("responsibilities:catalog"),
        {
            "responsable": responsibility_catalog_data["authority_actor"].pk,
            "rol": ResponsibilityAssignment.Role.ACCOUNTABLE,
        },
    ).content.decode()
    assert "CAT-001" in accountable
    assert "CAT-002" not in accountable

    detail = client.get(
        reverse(
            "responsibilities:activity_detail",
            kwargs={"pk": responsibility_catalog_data["assigned"].pk},
        )
    )
    assert detail.status_code == 200
    assert "Política sintética" in detail.content.decode()
    assert "Autoridad sintética" in detail.content.decode()
    assert "Caracterización" in detail.content.decode()

    repeated = client.get(
        reverse("responsibilities:catalog"),
        {"anio": 2026, "repetidas": 1},
    ).content.decode()
    assert "1 grupos con texto repetido" in repeated
    assert "CAT-001" in repeated
    assert "CAT-003" in repeated
    assert "CAT-002" not in repeated


@pytest.mark.django_db
def test_personal_only_sees_assigned_responsibilities(client, responsibility_catalog_data):
    client.force_login(responsibility_catalog_data["worker"])
    response = client.get(reverse("responsibilities:catalog"))

    assert response.status_code == 200
    content = response.content.decode()
    assert "CAT-001" in content
    assert "CAT-004" in content
    assert "CAT-002" not in content
    assert "Mi participación: R · Responsable" in content
    assert "Mi participación: C · Apoya o es consultado" in content

    responsible_only = client.get(
        reverse("responsibilities:catalog"),
        {"rol": ResponsibilityAssignment.Role.RESPONSIBLE},
    ).content.decode()
    assert "CAT-001" in responsible_only
    assert "CAT-004" not in responsible_only

    support_only = client.get(
        reverse("responsibilities:catalog"),
        {"rol": ResponsibilityAssignment.Role.CONSULTED},
    ).content.decode()
    assert "CAT-004" in support_only
    assert "CAT-001" not in support_only

    supported_detail = client.get(
        reverse(
            "responsibilities:activity_detail",
            kwargs={"pk": responsibility_catalog_data["supported"].pk},
        )
    )
    assert supported_detail.status_code == 200
    assert "Por qué puede consultar esta actividad" in supported_detail.content.decode()
    assert "C · Apoya o es consultado" in supported_detail.content.decode()

    forbidden_detail = client.get(
        reverse(
            "responsibilities:activity_detail",
            kwargs={"pk": responsibility_catalog_data["other"].pk},
        )
    )
    assert forbidden_detail.status_code == 404

    client.force_login(responsibility_catalog_data["outsider"])
    empty = client.get(reverse("responsibilities:catalog"))
    assert empty.status_code == 200
    assert "CAT-001" not in empty.content.decode()
