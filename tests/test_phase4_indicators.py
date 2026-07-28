from datetime import date
from decimal import Decimal
from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.urls import reverse
from openpyxl import Workbook

from apps.identity.models import UserRole
from apps.indicators.importers import IndicatorCatalogImporter
from apps.indicators.models import (
    GeneralResultSnapshot,
    Indicator,
    IndicatorMeasurement,
    IndicatorMeasurementEvent,
    IndicatorVersion,
    ManagementDimension,
)
from apps.indicators.services import (
    calculate_general_result,
    save_measurement,
    transition_measurement,
)
from apps.organization.models import Actor
from apps.planning.models import ManagementCycle, ReportingPeriod


@pytest.fixture
def indicator_data(db):
    users = get_user_model()
    head = users.objects.create_user(
        username="jefatura.indicadores",
        email="jefatura.indicadores@example.test",
        password="test-password",
    )
    worker = users.objects.create_user(
        username="responsable.indicador",
        email="responsable.indicador@example.test",
        password="test-password",
    )
    admin = users.objects.create_user(
        username="admin.indicadores",
        email="admin.indicadores@example.test",
        password="test-password",
    )
    head_actor = Actor.objects.create(
        name="Jefatura de Talento Humano",
        kind=Actor.Kind.PERSON,
        relationship=Actor.Relationship.HEAD,
        user=head,
    )
    worker_actor = Actor.objects.create(
        name="Profesional responsable",
        kind=Actor.Kind.PERSON,
        relationship=Actor.Relationship.STAFF,
        user=worker,
    )
    UserRole.objects.create(user=admin, role=UserRole.Role.PLATFORM_ADMIN)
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
    dimension = ManagementDimension.objects.create(
        code="planeacion",
        name="Planeación y cumplimiento",
        weight=Decimal("1"),
        position=1,
    )
    indicator = Indicator.objects.create(
        code="KPI-TEST-01",
        name="Cumplimiento del plan",
        dimension=dimension,
        level=Indicator.Level.STRATEGIC,
        responsible_actor=worker_actor,
    )
    version = IndicatorVersion.objects.create(
        indicator=indicator,
        effective_year=2026,
        version=1,
        status=IndicatorVersion.Status.ACTIVE,
        numerator_label="Actividades cumplidas",
        denominator_label="Actividades programadas",
        formula_description="Numerador / denominador",
        unit="%",
        factor=Decimal("1"),
        direction=IndicatorVersion.Direction.HIGHER,
        target=Decimal("0.90"),
        warning_limit=Decimal("0.80"),
        frequency="Trimestral",
        weight=Decimal("1"),
        affects_general=True,
        created_by=head,
    )
    return {
        "head": head,
        "head_actor": head_actor,
        "worker": worker,
        "worker_actor": worker_actor,
        "admin": admin,
        "cycle": cycle,
        "period": period,
        "dimension": dimension,
        "version": version,
    }


def _save_submit_approve(data, version, numerator, denominator):
    measurement = save_measurement(
        version,
        data["period"],
        data["worker"],
        data_state=IndicatorMeasurement.DataState.DATA,
        numerator=Decimal(numerator),
        denominator=Decimal(denominator),
    )
    transition_measurement(
        measurement,
        data["worker"],
        IndicatorMeasurementEvent.Action.SUBMITTED,
    )
    transition_measurement(
        measurement,
        data["head"],
        IndicatorMeasurementEvent.Action.APPROVED,
    )
    measurement.refresh_from_db()
    return measurement


@pytest.mark.django_db
def test_zero_is_valid_and_different_from_no_data_or_not_applicable(indicator_data):
    measurement = save_measurement(
        indicator_data["version"],
        indicator_data["period"],
        indicator_data["worker"],
        data_state=IndicatorMeasurement.DataState.DATA,
        numerator=Decimal("0"),
        denominator=Decimal("10"),
    )
    assert measurement.raw_result == Decimal("0")
    assert measurement.normalized_score == Decimal("0")
    assert measurement.traffic_light == IndicatorMeasurement.TrafficLight.RED

    measurement = save_measurement(
        indicator_data["version"],
        indicator_data["period"],
        indicator_data["worker"],
        data_state=IndicatorMeasurement.DataState.NO_DATA,
    )
    assert measurement.raw_result is None
    assert measurement.traffic_light == IndicatorMeasurement.TrafficLight.NO_DATA

    measurement = save_measurement(
        indicator_data["version"],
        indicator_data["period"],
        indicator_data["worker"],
        data_state=IndicatorMeasurement.DataState.NOT_APPLICABLE,
        applicability_reason="No hubo población aplicable en el periodo.",
    )
    assert measurement.raw_result is None
    assert measurement.traffic_light == IndicatorMeasurement.TrafficLight.NOT_APPLICABLE


@pytest.mark.django_db
def test_denominator_must_be_positive(indicator_data):
    with pytest.raises(ValidationError, match="denominador"):
        save_measurement(
            indicator_data["version"],
            indicator_data["period"],
            indicator_data["worker"],
            data_state=IndicatorMeasurement.DataState.DATA,
            numerator=Decimal("1"),
            denominator=Decimal("0"),
        )


@pytest.mark.django_db
def test_measurement_requires_responsible_and_head_approval(indicator_data):
    measurement = save_measurement(
        indicator_data["version"],
        indicator_data["period"],
        indicator_data["worker"],
        data_state=IndicatorMeasurement.DataState.DATA,
        numerator=Decimal("9"),
        denominator=Decimal("10"),
    )
    event = transition_measurement(
        measurement,
        indicator_data["worker"],
        IndicatorMeasurementEvent.Action.SUBMITTED,
    )
    assert event.to_status == IndicatorMeasurement.Status.SUBMITTED

    with pytest.raises(PermissionDenied):
        transition_measurement(
            measurement,
            indicator_data["admin"],
            IndicatorMeasurementEvent.Action.APPROVED,
        )

    event = transition_measurement(
        measurement,
        indicator_data["head"],
        IndicatorMeasurementEvent.Action.APPROVED,
    )
    assert event.to_status == IndicatorMeasurement.Status.APPROVED
    assert IndicatorMeasurementEvent.objects.filter(measurement=measurement).count() == 3


@pytest.mark.django_db
def test_general_result_uses_approved_strategic_data_and_coverage(indicator_data):
    versions = [indicator_data["version"]]
    for sequence in range(2, 6):
        indicator = Indicator.objects.create(
            code=f"KPI-TEST-0{sequence}",
            name=f"Indicador estratégico {sequence}",
            dimension=indicator_data["dimension"],
            level=Indicator.Level.STRATEGIC,
            responsible_actor=indicator_data["worker_actor"],
        )
        versions.append(
            IndicatorVersion.objects.create(
                indicator=indicator,
                effective_year=2026,
                version=1,
                status=IndicatorVersion.Status.ACTIVE,
                numerator_label="Cumplidos",
                denominator_label="Programados",
                formula_description="Numerador / denominador",
                unit="%",
                factor=Decimal("1"),
                direction=IndicatorVersion.Direction.HIGHER,
                target=Decimal("0.90"),
                warning_limit=Decimal("0.80"),
                frequency="Trimestral",
                weight=Decimal("1"),
                affects_general=True,
                created_by=indicator_data["head"],
            )
        )

    for version in versions[:4]:
        _save_submit_approve(indicator_data, version, "9", "10")

    snapshot = calculate_general_result(indicator_data["cycle"], indicator_data["head"])
    assert snapshot.coverage == Decimal("0.8")
    assert snapshot.score == Decimal("1")
    assert snapshot.performance_band == GeneralResultSnapshot.PerformanceBand.GREEN
    assert snapshot.publication_status == GeneralResultSnapshot.PublicationStatus.PROVISIONAL
    assert snapshot.included_total == 4

    indicator_data["cycle"].status = ManagementCycle.Status.CLOSED
    indicator_data["cycle"].save()
    official = calculate_general_result(indicator_data["cycle"], indicator_data["head"])
    assert official.version == 2
    assert official.publication_status == GeneralResultSnapshot.PublicationStatus.OFFICIAL


@pytest.mark.django_db
def test_no_increase_without_prior_year_is_not_scored(indicator_data):
    indicator = Indicator.objects.create(
        code="KPI-TEST-NO-INCREASE",
        name="Indicador sin línea base",
        dimension=indicator_data["dimension"],
        level=Indicator.Level.STRATEGIC,
        responsible_actor=indicator_data["worker_actor"],
    )
    version = IndicatorVersion.objects.create(
        indicator=indicator,
        effective_year=2026,
        version=1,
        status=IndicatorVersion.Status.ACTIVE,
        numerator_label="Casos actuales",
        denominator_label="Población",
        formula_description="Numerador / denominador",
        unit="%",
        factor=Decimal("1"),
        direction=IndicatorVersion.Direction.NO_INCREASE,
        target=None,
        warning_limit=None,
        frequency="Anual",
        weight=Decimal("1"),
        affects_general=True,
        created_by=indicator_data["head"],
    )
    measurement = _save_submit_approve(indicator_data, version, "3", "100")
    assert measurement.raw_result == Decimal("0.03")
    assert measurement.normalized_score is None
    assert measurement.traffic_light == IndicatorMeasurement.TrafficLight.NO_BASELINE
    snapshot = calculate_general_result(indicator_data["cycle"], indicator_data["head"])
    assert snapshot.coverage == Decimal("0")
    assert snapshot.publication_status == GeneralResultSnapshot.PublicationStatus.NO_DATA


@pytest.mark.django_db
def test_active_formula_is_immutable(indicator_data):
    indicator_data["version"].target = Decimal("0.95")
    with pytest.raises(ValidationError, match="nueva versión"):
        indicator_data["version"].save()


def _write_indicator_catalog(path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Estándar Indicadores"
    sheet.append(["Catálogo sintético"])
    sheet.append(["Metas provisionales"])
    headers = [
        "Código",
        "Dimensión",
        "Macroproceso",
        "Indicador",
        "Nivel",
        "Tipo técnico",
        "Bloque ejecutivo",
        "Responsable",
        "Apoyos / fuente transversal",
        "Numerador",
        "Denominador",
        "Fórmula estandarizada",
        "Unidad",
        "Factor",
        "Sentido",
        "Meta provisional",
        "Límite amarillo",
        "Frecuencia",
        "Fuente / evidencia",
        "Regla de validez del dato",
        "Control asociado",
        "Tratamiento de no redundancia",
        "Estado de la meta",
    ]
    sheet.append(headers)
    sheet.append(
        [
            "KPI-SYN-01",
            "Planeación y cumplimiento",
            "Planeación",
            "Cumplimiento sintético",
            "Estratégico",
            "Eficacia",
            "Planeación",
            "Profesional responsable",
            "",
            "Cumplidos",
            "Programados",
            "Numerador / denominador",
            "%",
            1,
            "Mayor o igual",
            0.9,
            0.8,
            "Trimestral",
            "Informe",
            "Misma fecha de corte",
            "KPI-SYN-01",
            "Resultado único",
            "Provisional",
        ]
    )
    parameters = workbook.create_sheet("Parámetros Indicadores")
    parameters.append(["Dimensión", "Peso provisional"])
    parameters.append(["Planeación y cumplimiento", 1])
    workbook.save(path)


@pytest.mark.django_db
def test_indicator_import_is_dry_run_by_default(tmp_path, indicator_data):
    source = tmp_path / "catalogo.xlsx"
    _write_indicator_catalog(source)
    report = IndicatorCatalogImporter(
        source,
        effective_year=2026,
        dry_run=True,
        created_by=indicator_data["head"],
    ).execute()

    assert not report.committed
    assert report.counters["indicators_created"] == 1
    assert not Indicator.objects.filter(code="KPI-SYN-01").exists()


@pytest.mark.django_db
def test_committed_import_is_idempotent_and_keeps_version_draft(tmp_path, indicator_data):
    source = tmp_path / "catalogo.xlsx"
    _write_indicator_catalog(source)
    first = IndicatorCatalogImporter(
        source,
        effective_year=2026,
        dry_run=False,
        created_by=indicator_data["head"],
    ).execute()
    second = IndicatorCatalogImporter(
        source,
        effective_year=2026,
        dry_run=False,
        created_by=indicator_data["head"],
    ).execute()

    version = IndicatorVersion.objects.get(indicator__code="KPI-SYN-01")
    assert first.counters["versions_created"] == 1
    assert second.counters["versions_unchanged"] == 1
    assert version.status == IndicatorVersion.Status.DRAFT
    assert version.indicator.responsible_actor == indicator_data["worker_actor"]


@pytest.mark.django_db
def test_indicator_import_command_is_safe_by_default(tmp_path, indicator_data):
    source = tmp_path / "catalogo.xlsx"
    _write_indicator_catalog(source)
    output = StringIO()

    call_command(
        "import_indicator_catalog",
        source,
        year=2026,
        stdout=output,
    )

    assert "SIMULACIÓN" in output.getvalue()
    assert "No se guardaron cambios" in output.getvalue()
    assert not Indicator.objects.filter(code="KPI-SYN-01").exists()


@pytest.mark.django_db
def test_seed_indicator_demo_is_reproducible(indicator_data):
    output = StringIO()
    call_command(
        "seed_indicator_demo",
        year=2026,
        head_user=indicator_data["head"].username,
        staff_user=indicator_data["worker"].username,
        stdout=output,
    )

    assert "Demo sintética lista" in output.getvalue()
    assert Indicator.objects.filter(code__contains="DEMO").count() == 7
    assert indicator_data["cycle"].general_result_snapshots.count() == 1


@pytest.mark.django_db
def test_indicator_dashboard_is_scoped_by_responsible(client, indicator_data):
    outsider = get_user_model().objects.create_user(
        username="sin.indicadores",
        email="sin.indicadores@example.test",
        password="test-password",
    )
    client.force_login(indicator_data["worker"])
    response = client.get(reverse("indicators:dashboard"))
    assert response.status_code == 200
    assert indicator_data["version"].indicator.code in response.content.decode()

    client.force_login(outsider)
    response = client.get(reverse("indicators:dashboard"))
    assert indicator_data["version"].indicator.code not in response.content.decode()
