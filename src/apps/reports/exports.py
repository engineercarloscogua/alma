from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

FOREST = "00594E"
GOLD = "B5A160"
PALE = "E2F0ED"


def _safe_cell(value):
    if value is None:
        return ""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return f"'{value}"
    return value


def _configure_sheet(sheet, headers):
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for cell in sheet[1]:
        cell.fill = PatternFill("solid", fgColor=FOREST)
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for column, header in enumerate(headers, start=1):
        width = min(52, max(14, len(str(header)) + 3))
        for cell in sheet[get_column_letter(column)]:
            width = min(52, max(width, len(str(cell.value or "")) + 2))
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        sheet.column_dimensions[get_column_letter(column)].width = width


def _append_table(workbook, title, headers, rows):
    sheet = workbook.create_sheet(title)
    sheet.append(headers)
    for row in rows:
        sheet.append([_safe_cell(value) for value in row])
    _configure_sheet(sheet, headers)
    return sheet


def export_report_xlsx(report):
    payload = report.payload
    workbook = Workbook()
    metadata = workbook.active
    metadata.title = "Ficha del informe"
    metadata_rows = [
        ("Campo", "Valor"),
        ("Informe", f"{report.get_report_type_display()} · {report.period.name}"),
        ("Vigencia", report.cycle.year),
        ("Versión del informe", report.version),
        ("Versión del formato", report.format_version),
        ("Alcance", report.get_scope_display()),
        ("Persona", report.subject_actor.name if report.subject_actor else "Toda la oficina"),
        ("Fecha de corte", report.cutoff_date.isoformat()),
        ("Generado", report.created_at.isoformat()),
        ("Generado por", report.created_by.display_name),
        ("Cobertura", f"{report.coverage_percent:.2f}%"),
        ("Datos excluidos", report.excluded_total),
        ("Actividades", report.activity_total),
        ("Indicadores", report.indicator_total),
        (
            "Versión del resultado general",
            (
                report.general_result_snapshot.version
                if report.general_result_snapshot
                else "Sin cálculo"
            ),
        ),
        ("SHA-256 de la instantánea", report.payload_sha256),
    ]
    for row in metadata_rows:
        metadata.append([_safe_cell(value) for value in row])
    metadata["A1"].fill = PatternFill("solid", fgColor=FOREST)
    metadata["B1"].fill = PatternFill("solid", fgColor=FOREST)
    metadata["A1"].font = metadata["B1"].font = Font(color="FFFFFF", bold=True)
    metadata.column_dimensions["A"].width = 34
    metadata.column_dimensions["B"].width = 78
    for row in metadata.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)

    _append_table(
        workbook,
        "Actividades",
        [
            "Código",
            "Actividad",
            "Macroproceso",
            "Responsable",
            "Estado",
            "Avance %",
            "Versión avance",
            "Evidencias",
            "Riesgos",
            "Fecha decisión",
        ],
        [
            (
                row["activity_code"],
                row["activity"],
                row["macroprocess"],
                row["responsible"],
                row["status_label"],
                row["progress"],
                row["report_version"],
                row["evidence_count"],
                row["risks"],
                row.get("decision_date_label", row["decision_date"]),
            )
            for row in payload["activities"]
        ],
    )
    _append_table(
        workbook,
        "Indicadores",
        [
            "Código",
            "Indicador",
            "Dimensión",
            "Nivel",
            "Responsable",
            "Fórmula v.",
            "Resultado",
            "Unidad",
            "Estado",
            "Estado del dato",
            "Semáforo",
            "Incluido",
            "Exclusión",
        ],
        [
            (
                row["indicator_code"],
                row["indicator"],
                row["dimension"],
                row["level_label"],
                row["responsible"],
                row["formula_version"],
                row["result"],
                row["unit"],
                row["status_label"],
                row["data_state_label"],
                row.get("traffic_light_label", row["traffic_light"]),
                "Sí" if row["included"] else "No",
                row["exclusion_reason"],
            )
            for row in payload["indicators"]
        ],
    )
    _append_table(
        workbook,
        "Trazabilidad de auditoría",
        [
            "Tipo de fuente",
            "Código fuente",
            "Fuente o requisito",
            "Actividad",
            "Descripción",
            "Responsable",
            "Estado",
            "Avance %",
            "Evidencias",
            "SHA-256 de evidencias",
            "Fecha decisión",
            "Indicadores relacionados",
            "Resultados",
        ],
        [
            (
                row["reference_kind_label"],
                row["reference_code"],
                row["reference"],
                row["activity_code"],
                row["activity"],
                row["responsible"],
                row["status_label"],
                row["progress"],
                row["evidence_count"],
                "\n".join(row["evidence_hashes"]),
                row.get("decision_date_label", row["decision_date"]),
                "\n".join(result["code"] for result in row.get("indicator_results", [])),
                "\n".join(
                    (
                        f"{result['code']}: {result['result'] or 'Sin dato'} "
                        f"{result['unit']} · {result['traffic_light_label']}"
                    )
                    for result in row.get("indicator_results", [])
                ),
            )
            for row in payload["audit_trail"]
        ],
    )
    _append_table(
        workbook,
        "Datos excluidos",
        ["Clase", "Código", "Razón"],
        [("Actividad", row["code"], row["reason"]) for row in payload["exclusions"]["activities"]]
        + [
            ("Indicador", row["code"], row["reason"]) for row in payload["exclusions"]["indicators"]
        ],
    )
    for sheet in workbook.worksheets:
        sheet.sheet_view.showGridLines = False
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.sheet_properties.tabColor = GOLD if sheet.title == "Ficha del informe" else FOREST

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
