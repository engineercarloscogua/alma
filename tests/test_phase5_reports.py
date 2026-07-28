from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from apps.approvals.models import WorkflowEvent
from apps.evidence.models import EvidenceItem, EvidenceVersion
from apps.governance.models import GovernanceReference
from apps.indicators.models import (
    GeneralResultSnapshot,
    Indicator,
    IndicatorMeasurement,
    IndicatorMeasurementEvent,
    IndicatorVersion,
    ManagementDimension,
    ScoringPolicy,
)
from apps.organization.models import Actor
from apps.planning.models import (
    ActivityExecution,
    ManagementCycle,
    ProgressReport,
    ReportingPeriod,
)
from apps.reports.models import PeriodicReportSnapshot, ReportAccessEvent
from apps.reports.services import generate_periodic_report
from apps.responsibilities.models import ActivityReference, ResponsibilityActivity


@pytest.fixture
def report_data(db):
    users = get_user_model()
    head = users.objects.create_user(
        username="jefatura.reportes",
        email="jefatura.reportes@example.test",
        password="test-password",
    )
    worker = users.objects.create_user(
        username="responsable.reportes",
        email="responsable.reportes@example.test",
        password="test-password",
    )
    outsider = users.objects.create_user(
        username="sin.acceso.reportes",
        email="sin.acceso.reportes@example.test",
        password="test-password",
    )
    head_actor = Actor.objects.create(
        name="Jefatura sintética",
        kind=Actor.Kind.PERSON,
        relationship=Actor.Relationship.HEAD,
        user=head,
    )
    worker_actor = Actor.objects.create(
        name="Profesional sintético",
        kind=Actor.Kind.PERSON,
        relationship=Actor.Relationship.STAFF,
        user=worker,
    )
    Actor.objects.create(
        name="Persona sin alcance",
        kind=Actor.Kind.PERSON,
        relationship=Actor.Relationship.STAFF,
        user=outsider,
    )

    year = timezone.localdate().year
    cycle = ManagementCycle.objects.create(
        year=year,
        name=f"Gestión sintética {year}",
        start_date=date(year, 1, 1),
        end_date=date(year, 12, 31),
        status=ManagementCycle.Status.ACTIVE,
        created_by=head,
    )
    periods = {
        ReportingPeriod.PeriodType.MONTHLY: ReportingPeriod.objects.create(
            cycle=cycle,
            period_type=ReportingPeriod.PeriodType.MONTHLY,
            sequence=1,
            name="Enero sintético",
            start_date=date(year, 1, 1),
            end_date=date(year, 1, 31),
            due_date=date(year, 2, 5),
        ),
        ReportingPeriod.PeriodType.QUARTERLY: ReportingPeriod.objects.create(
            cycle=cycle,
            period_type=ReportingPeriod.PeriodType.QUARTERLY,
            sequence=1,
            name="Primer trimestre sintético",
            start_date=date(year, 1, 1),
            end_date=date(year, 3, 31),
            due_date=date(year, 4, 10),
        ),
        ReportingPeriod.PeriodType.SEMIANNUAL: ReportingPeriod.objects.create(
            cycle=cycle,
            period_type=ReportingPeriod.PeriodType.SEMIANNUAL,
            sequence=1,
            name="Primer semestre sintético",
            start_date=date(year, 1, 1),
            end_date=date(year, 6, 30),
            due_date=date(year, 7, 10),
        ),
        ReportingPeriod.PeriodType.ANNUAL: ReportingPeriod.objects.create(
            cycle=cycle,
            period_type=ReportingPeriod.PeriodType.ANNUAL,
            sequence=1,
            name="Informe anual sintético",
            start_date=date(year, 1, 1),
            end_date=date(year, 12, 31),
            due_date=date(year, 12, 31),
        ),
    }
    period = periods[ReportingPeriod.PeriodType.QUARTERLY]
    macroprocess = GovernanceReference.objects.create(
        kind=GovernanceReference.Kind.MACROPROCESS,
        name="Desarrollo institucional sintético",
    )
    external = GovernanceReference.objects.create(
        kind=GovernanceReference.Kind.EXTERNAL_REQUIREMENT,
        name="=REQUISITO externo sintético",
        code="EXT-SYN-01",
    )
    activity = ResponsibilityActivity.objects.create(
        code="TH-SYN-RPT-01",
        effective_year=year,
        macroprocess=macroprocess,
        description="Consolidar el informe sintético del periodo",
        frequency="Trimestral",
        evidence_minimum="Informe sintético",
        information_classification=ResponsibilityActivity.InformationClassification.INTERNAL,
        supervision_control="Revisión de jefatura",
        source_status="Validado",
        lifecycle_status=ResponsibilityActivity.LifecycleStatus.ACTIVE,
        source_row_number=1,
        source_payload={},
    )
    ActivityReference.objects.create(
        activity=activity,
        reference=external,
        source_label="Requisito externo sintético",
    )
    execution = ActivityExecution.objects.create(
        activity=activity,
        period=period,
        responsible_actor=worker_actor,
        status=ActivityExecution.Status.APPROVED,
        progress_percentage=Decimal("100"),
        created_by=head,
        updated_by=head,
    )
    ProgressReport.objects.create(
        execution=execution,
        version=1,
        progress_percentage=Decimal("100"),
        summary="Resultado sintético completado.",
        reported_by=worker,
    )
    evidence_item = EvidenceItem.objects.create(
        execution=execution,
        title="Evidencia sintética",
        created_by=worker,
    )
    evidence = EvidenceVersion.objects.create(
        item=evidence_item,
        version=1,
        external_url="https://example.test/evidencia-sintetica",
        sha256="a" * 64,
        uploaded_by=worker,
    )
    WorkflowEvent.objects.create(
        execution=execution,
        action=WorkflowEvent.Action.APPROVED,
        from_status=ActivityExecution.Status.SUBMITTED,
        to_status=ActivityExecution.Status.APPROVED,
        acted_by=head,
        report_version=1,
        evidence_count=1,
    )

    dimension = ManagementDimension.objects.create(
        code="dimension-sintetica",
        name="Dimensión sintética",
        weight=Decimal("1"),
        position=1,
    )
    indicator = Indicator.objects.create(
        code="KPI-SYN-RPT-01",
        name="Indicador sintético de informe",
        dimension=dimension,
        level=Indicator.Level.STRATEGIC,
        macroprocess_name=macroprocess.name,
        responsible_actor=worker_actor,
    )
    indicator_version = IndicatorVersion.objects.create(
        indicator=indicator,
        effective_year=year,
        version=1,
        status=IndicatorVersion.Status.ACTIVE,
        numerator_label="Productos cumplidos",
        denominator_label="Productos programados",
        formula_description="Cumplidos / programados",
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
    measurement = IndicatorMeasurement.objects.create(
        indicator_version=indicator_version,
        period=period,
        responsible_actor=worker_actor,
        data_state=IndicatorMeasurement.DataState.DATA,
        status=IndicatorMeasurement.Status.APPROVED,
        numerator=Decimal("10"),
        denominator=Decimal("10"),
        raw_result=Decimal("1"),
        normalized_score=Decimal("1"),
        traffic_light=IndicatorMeasurement.TrafficLight.GREEN,
        created_by=worker,
        updated_by=head,
        reviewed_by=head,
    )
    IndicatorMeasurementEvent.objects.create(
        measurement=measurement,
        action=IndicatorMeasurementEvent.Action.APPROVED,
        from_status=IndicatorMeasurement.Status.SUBMITTED,
        to_status=IndicatorMeasurement.Status.APPROVED,
        acted_by=head,
        snapshot={
            "data_state": IndicatorMeasurement.DataState.DATA,
            "numerator": "10",
            "denominator": "10",
            "raw_result": "1",
            "normalized_score": "1",
            "traffic_light": IndicatorMeasurement.TrafficLight.GREEN,
            "formula_version": 1,
            "formula_year": year,
        },
    )
    policy = ScoringPolicy.objects.create(
        cycle=cycle,
        version=1,
        status=ScoringPolicy.Status.ACTIVE,
        created_by=head,
    )
    general = GeneralResultSnapshot.objects.create(
        cycle=cycle,
        policy=policy,
        version=1,
        score=Decimal("1"),
        coverage=Decimal("1"),
        publication_status=GeneralResultSnapshot.PublicationStatus.PROVISIONAL,
        performance_band=GeneralResultSnapshot.PerformanceBand.GREEN,
        strategic_total=1,
        applicable_total=1,
        included_total=1,
        applicable_weight=Decimal("1"),
        included_weight=Decimal("1"),
        calculated_by=head,
    )
    indicator_reference = GovernanceReference.objects.create(
        kind=GovernanceReference.Kind.INDICATOR,
        name="Indicador sintético relacionado",
        code=indicator.code,
    )
    ActivityReference.objects.create(
        activity=activity,
        reference=indicator_reference,
        source_label="Indicador sintético relacionado",
    )
    return {
        "head": head,
        "head_actor": head_actor,
        "worker": worker,
        "worker_actor": worker_actor,
        "outsider": outsider,
        "cycle": cycle,
        "periods": periods,
        "period": period,
        "activity": activity,
        "execution": execution,
        "evidence": evidence,
        "indicator_version": indicator_version,
        "general": general,
        "cutoff": timezone.localdate(),
    }


@pytest.mark.django_db
def test_report_snapshot_is_versioned_sealed_and_reproducible(report_data):
    first = generate_periodic_report(
        report_data["period"],
        report_data["cutoff"],
        report_data["head"],
    )
    second = generate_periodic_report(
        report_data["period"],
        report_data["cutoff"],
        report_data["head"],
    )

    assert first.version == 1
    assert second.version == 2
    assert first.format_version == 2
    assert len(first.payload_sha256) == 64
    assert first.payload == second.payload
    assert first.payload_sha256 == second.payload_sha256
    assert first.coverage == Decimal("1")
    assert first.payload["summary"]["approved_activities"] == 1
    assert first.payload["summary"]["included_indicators"] == 1
    assert first.payload["indicators"][0]["traffic_light_label"] == "Verde"
    assert first.payload["general_result"]["performance_band_label"] == "Verde"
    assert first.payload["audit_trail"][0]["indicator_results"][0]["code"] == "KPI-SYN-RPT-01"
    assert first.general_result_snapshot == report_data["general"]

    first.cutoff_date = date(report_data["cycle"].year, 12, 31)
    with pytest.raises(ValidationError, match="inmutables"):
        first.save()


@pytest.mark.django_db
def test_fractional_coverage_is_normalized_to_the_snapshot_precision(report_data):
    second_indicator = Indicator.objects.create(
        code="KPI-SYN-RPT-02",
        name="Indicador sintético pendiente",
        dimension=report_data["indicator_version"].indicator.dimension,
        level=Indicator.Level.STRATEGIC,
        responsible_actor=report_data["worker_actor"],
    )
    IndicatorVersion.objects.create(
        indicator=second_indicator,
        effective_year=report_data["cycle"].year,
        version=1,
        status=IndicatorVersion.Status.ACTIVE,
        numerator_label="Productos cumplidos",
        denominator_label="Productos programados",
        formula_description="Cumplidos / programados",
        unit="%",
        factor=Decimal("1"),
        direction=IndicatorVersion.Direction.HIGHER,
        target=Decimal("0.90"),
        warning_limit=Decimal("0.80"),
        frequency="Trimestral",
        weight=Decimal("2"),
        affects_general=True,
        created_by=report_data["head"],
    )

    report = generate_periodic_report(
        report_data["period"],
        report_data["cutoff"],
        report_data["head"],
    )

    assert report.coverage == Decimal("0.3333333333")


@pytest.mark.django_db
def test_standard_periodicities_share_the_same_report_engine(report_data):
    reports = [
        generate_periodic_report(period, report_data["cutoff"], report_data["head"])
        for period in report_data["periods"].values()
        if period.start_date <= report_data["cutoff"]
    ]

    assert {report.report_type for report in reports} == {
        period_type
        for period_type, period in report_data["periods"].items()
        if period.start_date <= report_data["cutoff"]
    }
    assert all(report.payload["format_version"] == 2 for report in reports)

    custom = ReportingPeriod.objects.create(
        cycle=report_data["cycle"],
        period_type=ReportingPeriod.PeriodType.CUSTOM,
        sequence=1,
        name="Corte no estándar",
        start_date=date(report_data["cycle"].year, 1, 1),
        end_date=date(report_data["cycle"].year, 1, 15),
        due_date=date(report_data["cycle"].year, 1, 20),
    )
    with pytest.raises(ValidationError, match="mensuales"):
        generate_periodic_report(
            custom,
            report_data["cutoff"],
            report_data["head"],
        )


@pytest.mark.django_db
def test_personal_reports_enforce_object_scope(client, report_data):
    personal = generate_periodic_report(
        report_data["period"],
        report_data["cutoff"],
        report_data["worker"],
        scope=PeriodicReportSnapshot.Scope.PERSONAL,
        subject_actor=report_data["worker_actor"],
    )
    assert personal.subject_actor == report_data["worker_actor"]
    assert personal.payload["summary"]["activity_total"] == 1

    with pytest.raises(PermissionDenied):
        generate_periodic_report(
            report_data["period"],
            report_data["cutoff"],
            report_data["outsider"],
            scope=PeriodicReportSnapshot.Scope.PERSONAL,
            subject_actor=report_data["worker_actor"],
        )

    organization = generate_periodic_report(
        report_data["period"],
        report_data["cutoff"],
        report_data["head"],
    )
    client.force_login(report_data["worker"])
    assert client.get(reverse("reports:detail", args=[personal.pk])).status_code == 200
    assert client.get(reverse("reports:detail", args=[organization.pk])).status_code == 404


@pytest.mark.django_db
def test_audit_view_and_xlsx_export_keep_traceability_and_log_download(client, report_data):
    report = generate_periodic_report(
        report_data["period"],
        report_data["cutoff"],
        report_data["head"],
    )
    client.force_login(report_data["head"])

    audit_response = client.get(
        reverse("reports:audit", args=[report.pk]),
        {"tipo": GovernanceReference.Kind.EXTERNAL_REQUIREMENT},
    )
    audit_content = audit_response.content.decode()
    assert audit_response.status_code == 200
    assert report_data["activity"].code in audit_content
    assert report_data["worker_actor"].name in audit_content
    assert "EXT-SYN-01" in audit_content
    assert "KPI-SYN-RPT-01" in audit_content

    response = client.get(reverse("reports:export_xlsx", args=[report.pk]))
    assert response.status_code == 200
    assert response["X-Content-Type-Options"] == "nosniff"
    workbook = load_workbook(BytesIO(response.content), data_only=False)
    assert workbook.sheetnames == [
        "Ficha del informe",
        "Actividades",
        "Indicadores",
        "Trazabilidad de auditoría",
        "Datos excluidos",
    ]
    audit_sheet = workbook["Trazabilidad de auditoría"]
    assert audit_sheet["C2"].value.startswith("'=REQUISITO")
    assert report_data["evidence"].sha256 in audit_sheet["J2"].value
    event = ReportAccessEvent.objects.get(report=report)
    assert event.action == ReportAccessEvent.Action.EXPORTED_XLSX
    assert event.acted_by == report_data["head"]


@pytest.mark.django_db
def test_report_dashboard_is_available_for_head_and_responsible(client, report_data):
    personal = generate_periodic_report(
        report_data["period"],
        report_data["cutoff"],
        report_data["worker"],
        scope=PeriodicReportSnapshot.Scope.PERSONAL,
        subject_actor=report_data["worker_actor"],
    )

    client.force_login(report_data["worker"])
    response = client.get(reverse("reports:dashboard"))
    assert response.status_code == 200
    assert str(personal.version) in response.content.decode()

    client.force_login(report_data["head"])
    response = client.get(reverse("reports:dashboard"))
    assert response.status_code == 200
    assert "Lectura por responsable" in response.content.decode()


@pytest.mark.django_db
def test_seed_report_demo_is_reproducible(report_data):
    call_command(
        "seed_report_demo",
        year=report_data["cycle"].year,
        head_user=report_data["head"].username,
        staff_user=report_data["worker"].username,
    )
    first_total = PeriodicReportSnapshot.objects.count()
    call_command(
        "seed_report_demo",
        year=report_data["cycle"].year,
        head_user=report_data["head"].username,
        staff_user=report_data["worker"].username,
    )

    assert first_total == 5
    assert PeriodicReportSnapshot.objects.count() == first_total
