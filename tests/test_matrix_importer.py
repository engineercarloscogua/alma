from pathlib import Path

import pytest
from openpyxl import Workbook

from apps.governance.models import SourceRequirement
from apps.organization.models import Actor, TeamProfile
from apps.responsibilities.importers import ResponsibilityMatrixImporter
from apps.responsibilities.models import (
    MatrixImportIssue,
    MatrixImportRun,
    ResponsibilityActivity,
    ResponsibilityAssignment,
)


@pytest.fixture
def synthetic_matrix(tmp_path: Path) -> Path:
    workbook = Workbook()
    workbook.remove(workbook.active)
    headers = ResponsibilityMatrixImporter.REQUIRED_HEADERS

    team = workbook.create_sheet("Equipo")
    team.append(["Equipo"])
    team.append(["Fuente sintética"])
    team.append(headers["Equipo"])
    team.append(
        [
            "Ana Jefe - Jefe de Oficina de Talento Humano",
            "Dirección y control",
            "Aprueba sin sustituir la ejecución",
            "Gobierno integral",
        ]
    )
    team.append(
        [
            "Carla Contratista",
            "Entrega productos contractuales",
            "Sujeto a contrato vigente",
            "Apoyo contractual",
        ]
    )

    obligations = workbook.create_sheet("Obligaciones Contratistas")
    obligations.append(["Obligaciones"])
    obligations.append(["Fuente sintética"])
    obligations.append(headers["Obligaciones Contratistas"])
    obligations.append(
        [
            "PC-TEST-01",
            "Carla Contratista",
            "Contratista profesional",
            "No. TEST-001",
            5,
            "Entregar el producto contractual verificable.",
            "Actos administrativos",
            "R final",
            "Responde por el producto; la autoridad conserva la decisión.",
            "Ana Jefe",
            "KPI-03/KPI-26",
            "Producto y aprobación",
            "Mensual",
            "C:/fuentes/contrato-test.pdf",
            "Aplicar sujeto a contrato vigente",
        ]
    )

    functions = workbook.create_sheet("Funciones Planta")
    functions.append(["Funciones"])
    functions.append(["Fuente sintética"])
    functions.append(headers["Funciones Planta"])
    functions.append(
        [
            "FP-JEF-01",
            "Jefe de Oficina",
            "Ana Jefe - Jefe de Oficina de Talento Humano",
            "Directivo",
            "006",
            "04",
            "Libre nombramiento",
            10,
            "Dirigir y verificar el proceso.",
            "Gobierno y planeación",
            "R",
            "Autoridad competente",
            "KPI-01",
            "Se mide mediante KPI existente; no crear indicador redundante",
            "Acta e informe",
            "C:/fuentes/funciones-test.pdf",
        ]
    )

    matrix = workbook.create_sheet("Matriz Responsabilidades")
    matrix.append(["Matriz"])
    matrix.append(["Fuente sintética"])
    matrix.append(headers["Matriz Responsabilidades"])
    matrix.append(
        [
            "PC-TEST-01",
            "Actos administrativos",
            "Estudio previo contractual",
            "No. TEST-001",
            "Política GETH",
            "Función 13",
            "No aplica",
            "Jurídica; archivo",
            "FURAG; control interno",
            "Oficina TH",
            "Entregar el producto contractual verificable.",
            "Carla Contratista",
            "Archivo",
            "Ana Jefe",
            "Mensual",
            "Producto y aprobación",
            "KPI-03/KPI-26",
            "Interna",
            "Validación del supervisor",
            "Preparación 2026",
            "",
            "Dato sintético",
        ]
    )
    matrix.append(
        [
            "FP-JEF-01",
            "Gobierno y planeación",
            "Manual de funciones de planta",
            "Manual TEST",
            "Política GETH",
            "Función esencial del empleo",
            "No aplica",
            "Planeación",
            "FURAG",
            "Jefatura TH",
            "Dirigir y verificar el proceso.",
            "Ana Jefe - Jefe de Oficina de Talento Humano",
            "Equipo TH",
            "Autoridad competente",
            "Anual",
            "",
            "Sin KPI autónomo",
            "Se mide mediante KPI existente; no crear indicador redundante",
            "Acta de revisión",
            "Preparación 2026",
            "",
            "",
        ]
    )

    path = tmp_path / "matriz_sintetica.xlsx"
    workbook.save(path)
    return path


@pytest.mark.django_db
def test_importer_dry_run_rolls_back_everything(synthetic_matrix):
    report = ResponsibilityMatrixImporter(
        synthetic_matrix,
        effective_year=2026,
        dry_run=True,
    ).execute()

    assert report.dry_run is True
    assert report.counters["source_activity_rows"] == 2
    assert ResponsibilityActivity.objects.count() == 0
    assert Actor.objects.count() == 0
    assert MatrixImportRun.objects.count() == 0


@pytest.mark.django_db
def test_importer_commits_linked_catalogs_and_reports_quality_issues(synthetic_matrix):
    report = ResponsibilityMatrixImporter(
        synthetic_matrix,
        effective_year=2026,
        dry_run=False,
    ).execute()

    assert report.committed is True
    assert ResponsibilityActivity.objects.count() == 2
    assert SourceRequirement.objects.count() == 2
    assert TeamProfile.objects.count() == 2
    assert ResponsibilityAssignment.objects.filter(role="R").count() == 2
    assert MatrixImportRun.objects.filter(status="SUCCESS").count() == 1
    assert MatrixImportIssue.objects.filter(issue_code="missing_minimum_evidence").count() == 1
    assert (
        MatrixImportIssue.objects.filter(issue_code="classification_semantic_mismatch").count() == 1
    )

    activity = ResponsibilityActivity.objects.get(code="PC-TEST-01")
    assert activity.origin_requirement.code == "PC-TEST-01"
    assert activity.references.filter(reference__code="KPI-03").exists()
    assert activity.references.filter(reference__code="KPI-26").exists()


@pytest.mark.django_db
def test_importer_is_idempotent_for_business_records(synthetic_matrix):
    for _ in range(2):
        ResponsibilityMatrixImporter(
            synthetic_matrix,
            effective_year=2026,
            dry_run=False,
        ).execute()

    assert ResponsibilityActivity.objects.count() == 2
    assert SourceRequirement.objects.count() == 2
    assert TeamProfile.objects.count() == 2
    assert MatrixImportRun.objects.count() == 2
