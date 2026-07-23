"""Importador seguro e idempotente de la matriz maestra de responsabilidades."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from django.db import transaction
from openpyxl import load_workbook

from apps.core.text import fingerprint, normalize_key
from apps.governance.models import GovernanceReference, SourceDocument, SourceRequirement
from apps.organization.models import Actor, ActorAlias, Engagement, TeamProfile

from .models import (
    ActivityReference,
    MatrixImportIssue,
    MatrixImportRun,
    ResponsibilityActivity,
    ResponsibilityAssignment,
)


class MatrixValidationError(ValueError):
    """La estructura del libro no cumple el contrato de importación."""


@dataclass(slots=True)
class ImportIssue:
    severity: str
    issue_code: str
    sheet_name: str
    message: str
    row_number: int | None = None
    record_code: str = ""
    field_name: str = ""
    raw_value: str = ""


@dataclass(slots=True)
class ImportReport:
    source_path: str
    source_sha256: str
    effective_year: int
    dry_run: bool
    counters: dict[str, int]
    issues: list[ImportIssue]

    @property
    def committed(self) -> bool:
        return not self.dry_run

    def as_dict(self) -> dict[str, Any]:
        return {
            "source_path": self.source_path,
            "source_sha256": self.source_sha256,
            "effective_year": self.effective_year,
            "dry_run": self.dry_run,
            "committed": self.committed,
            "counters": self.counters,
            "issues": [asdict(issue) for issue in self.issues],
        }

    def as_json(self) -> str:
        return json.dumps(self.as_dict(), ensure_ascii=False, indent=2)


class ResponsibilityMatrixImporter:
    HEADER_ROW = 3
    REQUIRED_HEADERS = {
        "Equipo": [
            "Persona / rol",
            "Responsabilidad macro",
            "Control o restricción clave",
            "Macroproceso principal",
        ],
        "Matriz Responsabilidades": [
            "Código",
            "Macroproceso",
            "Tipo de fuente",
            "Fuente específica",
            "Política aplicable",
            "Función TH aplicable",
            "Función / línea SST aplicable",
            "Procesos y actores transversales",
            "Requisito externo asociado",
            "Responsable formal en fuente",
            "Actividad / punto de control",
            "Responsable titular (R)",
            "Apoyos / consultados",
            "Aprueba / responde (A)",
            "Frecuencia",
            "Evidencia mínima",
            "KPI asociado",
            "Clasificación de información",
            "Control de supervisión",
            "Estado",
            "Enlace de evidencia",
            "Observaciones",
        ],
        "Obligaciones Contratistas": [
            "ID",
            "Contratista",
            "Rol contractual",
            "Estudio previo",
            "Página",
            "Obligación específica verificada",
            "Macroproceso",
            "Papel operativo",
            "Responsabilidad final y reserva institucional",
            "Supervisor / autoridad institucional (A)",
            "KPI o control asociado",
            "Evidencia mínima",
            "Frecuencia preparada",
            "Fuente PDF",
            "Estado de aplicación",
        ],
        "Funciones Planta": [
            "ID",
            "Perfil / empleo",
            "Titular propuesto",
            "Nivel",
            "Código",
            "Grado",
            "Situación",
            "Página",
            "Función esencial",
            "Macroproceso",
            "Papel de la Jefatura",
            "Responsable que valida",
            "KPI/control asociado",
            "Tratamiento de medición",
            "Evidencia mínima",
            "Fuente PDF",
        ],
    }

    REFERENCE_COLUMNS = {
        "Tipo de fuente": GovernanceReference.Kind.SOURCE_TYPE,
        "Fuente específica": GovernanceReference.Kind.SPECIFIC_SOURCE,
        "Política aplicable": GovernanceReference.Kind.POLICY,
        "Función TH aplicable": GovernanceReference.Kind.TH_FUNCTION,
        "Función / línea SST aplicable": GovernanceReference.Kind.SST_FUNCTION,
        "Procesos y actores transversales": GovernanceReference.Kind.TRANSVERSE,
        "Requisito externo asociado": GovernanceReference.Kind.EXTERNAL_REQUIREMENT,
        "Responsable formal en fuente": GovernanceReference.Kind.FORMAL_OWNER,
    }

    def __init__(self, source_path: str | Path, *, effective_year: int, dry_run: bool = True):
        self.source_path = Path(source_path).expanduser().resolve()
        self.effective_year = effective_year
        self.dry_run = dry_run
        self.counters: Counter[str] = Counter()
        self.issues: list[ImportIssue] = []
        self.rows: dict[str, list[tuple[int, dict[str, Any]]]] = {}
        self.contractor_names: set[str] = set()
        self.plant_names: set[str] = set()
        self.head_names: set[str] = set()
        self.alias_cache: list[tuple[str, Actor]] = []

    def execute(self) -> ImportReport:
        if not self.source_path.is_file():
            raise MatrixValidationError(f"No existe el archivo: {self.source_path}")
        if not 2000 <= self.effective_year <= 2100:
            raise MatrixValidationError("La vigencia debe estar entre 2000 y 2100.")

        source_sha256 = self._sha256()
        self._load_and_validate()
        self._prepare_actor_catalogs()

        run: MatrixImportRun | None = None
        if not self.dry_run:
            run = MatrixImportRun.objects.create(
                source_name=self.source_path.name,
                source_path=str(self.source_path),
                source_sha256=source_sha256,
                effective_year=self.effective_year,
                dry_run=False,
                status=MatrixImportRun.Status.RUNNING,
            )

        try:
            with transaction.atomic():
                if self.dry_run:
                    run = MatrixImportRun.objects.create(
                        source_name=self.source_path.name,
                        source_path=str(self.source_path),
                        source_sha256=source_sha256,
                        effective_year=self.effective_year,
                        dry_run=True,
                        status=MatrixImportRun.Status.RUNNING,
                    )

                self._import_team()
                self._refresh_alias_cache()
                self._import_contract_obligations()
                self._import_staff_functions()
                self._import_activities()
                self._validate_auxiliary_coverage()
                self._persist_issues(run)

                run.status = MatrixImportRun.Status.SUCCESS
                run.counters = dict(self.counters)
                run.summary = self._summary()
                run.save(update_fields=["status", "counters", "summary", "updated_at"])

                if self.dry_run:
                    transaction.set_rollback(True)
        except Exception as exc:
            if run is not None and not self.dry_run:
                run.status = MatrixImportRun.Status.FAILED
                run.summary = str(exc)
                run.counters = dict(self.counters)
                run.save(update_fields=["status", "summary", "counters", "updated_at"])
            raise

        return ImportReport(
            source_path=str(self.source_path),
            source_sha256=source_sha256,
            effective_year=self.effective_year,
            dry_run=self.dry_run,
            counters=dict(self.counters),
            issues=list(self.issues),
        )

    def _load_and_validate(self) -> None:
        workbook = load_workbook(self.source_path, read_only=True, data_only=False)
        try:
            missing_sheets = sorted(set(self.REQUIRED_HEADERS) - set(workbook.sheetnames))
            if missing_sheets:
                raise MatrixValidationError(
                    f"Faltan hojas requeridas: {', '.join(missing_sheets)}."
                )

            for sheet_name, expected_headers in self.REQUIRED_HEADERS.items():
                worksheet = workbook[sheet_name]
                actual_headers = [
                    self._clean(cell.value)
                    for cell in worksheet[self.HEADER_ROW][: len(expected_headers)]
                ]
                if actual_headers != expected_headers:
                    raise MatrixValidationError(
                        f"Encabezados inválidos en '{sheet_name}'. "
                        f"Esperados: {expected_headers}. Recibidos: {actual_headers}."
                    )

                sheet_rows: list[tuple[int, dict[str, Any]]] = []
                for row_number, values in enumerate(
                    worksheet.iter_rows(
                        min_row=self.HEADER_ROW + 1,
                        max_col=len(expected_headers),
                        values_only=True,
                    ),
                    start=self.HEADER_ROW + 1,
                ):
                    if not any(self._clean(value) for value in values):
                        continue
                    payload = {
                        header: self._json_safe(value)
                        for header, value in zip(expected_headers, values, strict=True)
                    }
                    sheet_rows.append((row_number, payload))
                self.rows[sheet_name] = sheet_rows
        finally:
            workbook.close()

        self.counters["source_team_rows"] = len(self.rows["Equipo"])
        self.counters["source_activity_rows"] = len(self.rows["Matriz Responsabilidades"])
        self.counters["source_contract_rows"] = len(self.rows["Obligaciones Contratistas"])
        self.counters["source_staff_function_rows"] = len(self.rows["Funciones Planta"])

        self._validate_unique_codes("Matriz Responsabilidades", "Código")
        self._validate_unique_codes("Obligaciones Contratistas", "ID")
        self._validate_unique_codes("Funciones Planta", "ID")

    def _validate_unique_codes(self, sheet_name: str, field_name: str) -> None:
        seen: dict[str, int] = {}
        for row_number, payload in self.rows[sheet_name]:
            code = self._clean(payload[field_name])
            if not code:
                raise MatrixValidationError(
                    f"Falta {field_name} en {sheet_name}, fila {row_number}."
                )
            if code in seen:
                raise MatrixValidationError(
                    f"Código duplicado '{code}' en {sheet_name}, filas {seen[code]} y {row_number}."
                )
            seen[code] = row_number

    def _prepare_actor_catalogs(self) -> None:
        self.contractor_names = {
            normalize_key(self._canonical_actor_name(payload["Contratista"]))
            for _, payload in self.rows["Obligaciones Contratistas"]
        }
        self.plant_names = {
            normalize_key(self._canonical_actor_name(payload["Titular propuesto"]))
            for _, payload in self.rows["Funciones Planta"]
        }
        self.head_names = {
            normalize_key(self._canonical_actor_name(payload["Persona / rol"]))
            for _, payload in self.rows["Equipo"]
            if "jefe de oficina" in normalize_key(payload["Persona / rol"])
        }

    def _import_team(self) -> None:
        for _, payload in self.rows["Equipo"]:
            raw_label = self._clean(payload["Persona / rol"])
            actor = self._ensure_known_actor(raw_label)
            _, created = TeamProfile.objects.update_or_create(
                actor=actor,
                effective_year=self.effective_year,
                defaults={
                    "responsibility_summary": self._clean(payload["Responsabilidad macro"]),
                    "control_restriction": self._clean(payload["Control o restricción clave"]),
                    "primary_macroprocess": self._clean(payload["Macroproceso principal"]),
                },
            )
            self.counters["team_profiles_created" if created else "team_profiles_updated"] += 1

            _, engagement_created = Engagement.objects.update_or_create(
                actor=actor,
                effective_year=self.effective_year,
                relationship=actor.relationship,
                defaults={
                    "role_title": raw_label,
                    "source_reference": "Equipo",
                    "status": Engagement.Status.DRAFT,
                },
            )
            self.counters[
                "engagements_created" if engagement_created else "engagements_updated"
            ] += 1

    def _import_contract_obligations(self) -> None:
        for row_number, payload in self.rows["Obligaciones Contratistas"]:
            code = self._clean(payload["ID"])
            actor = self._resolve_actor(self._clean(payload["Contratista"]))
            document = self._upsert_document(
                kind=SourceDocument.Kind.CONTRACT_STUDY,
                path=self._clean(payload["Fuente PDF"]),
                reference_code=self._clean(payload["Estudio previo"]),
            )
            macroprocess = self._reference(
                GovernanceReference.Kind.MACROPROCESS,
                self._clean(payload["Macroproceso"]),
            )
            _, created = SourceRequirement.objects.update_or_create(
                code=code,
                defaults={
                    "kind": SourceRequirement.Kind.CONTRACT_OBLIGATION,
                    "description": self._clean(payload["Obligación específica verificada"]),
                    "document": document,
                    "page": self._positive_int(payload["Página"]),
                    "responsible_actor": actor,
                    "macroprocess": macroprocess,
                    "effective_year": self.effective_year,
                    "metadata": payload,
                    "is_active": True,
                },
            )
            self.counters[
                "source_requirements_created" if created else "source_requirements_updated"
            ] += 1
            if not code.startswith("PC-"):
                self._issue(
                    issue_code="unexpected_contract_code",
                    sheet_name="Obligaciones Contratistas",
                    row_number=row_number,
                    record_code=code,
                    field_name="ID",
                    message="La obligación contractual no usa el prefijo PC- esperado.",
                    raw_value=code,
                )

    def _import_staff_functions(self) -> None:
        for row_number, payload in self.rows["Funciones Planta"]:
            code = self._clean(payload["ID"])
            actor = self._resolve_actor(self._clean(payload["Titular propuesto"]))
            document = self._upsert_document(
                kind=SourceDocument.Kind.STAFF_FUNCTIONS,
                path=self._clean(payload["Fuente PDF"]),
                reference_code="",
            )
            macroprocess = self._reference(
                GovernanceReference.Kind.MACROPROCESS,
                self._clean(payload["Macroproceso"]),
            )
            _, created = SourceRequirement.objects.update_or_create(
                code=code,
                defaults={
                    "kind": SourceRequirement.Kind.STAFF_FUNCTION,
                    "description": self._clean(payload["Función esencial"]),
                    "document": document,
                    "page": self._positive_int(payload["Página"]),
                    "responsible_actor": actor,
                    "macroprocess": macroprocess,
                    "effective_year": self.effective_year,
                    "metadata": payload,
                    "is_active": True,
                },
            )
            self.counters[
                "source_requirements_created" if created else "source_requirements_updated"
            ] += 1
            if not code.startswith("FP-"):
                self._issue(
                    issue_code="unexpected_staff_code",
                    sheet_name="Funciones Planta",
                    row_number=row_number,
                    record_code=code,
                    field_name="ID",
                    message="La función de planta no usa el prefijo FP- esperado.",
                    raw_value=code,
                )

    def _import_activities(self) -> None:
        source_requirements = {
            requirement.code: requirement for requirement in SourceRequirement.objects.all()
        }
        for row_number, payload in self.rows["Matriz Responsabilidades"]:
            code = self._clean(payload["Código"])
            raw_classification = self._clean(payload["Clasificación de información"])
            classification = self._classify_information(raw_classification)
            evidence_minimum = self._clean(payload["Evidencia mínima"])
            if not evidence_minimum:
                self._issue(
                    issue_code="missing_minimum_evidence",
                    sheet_name="Matriz Responsabilidades",
                    row_number=row_number,
                    record_code=code,
                    field_name="Evidencia mínima",
                    message="La actividad no define evidencia mínima.",
                )
            if classification == ResponsibilityActivity.InformationClassification.UNCLASSIFIED:
                self._issue(
                    issue_code="classification_semantic_mismatch",
                    sheet_name="Matriz Responsabilidades",
                    row_number=row_number,
                    record_code=code,
                    field_name="Clasificación de información",
                    message=(
                        "El valor no corresponde a una clasificación de información reconocible; "
                        "se conserva para revisión."
                    ),
                    raw_value=raw_classification,
                )

            macroprocess = self._reference(
                GovernanceReference.Kind.MACROPROCESS,
                self._clean(payload["Macroproceso"]),
            )
            origin_requirement = source_requirements.get(code)
            activity, created = ResponsibilityActivity.objects.update_or_create(
                code=code,
                defaults={
                    "effective_year": self.effective_year,
                    "macroprocess": macroprocess,
                    "description": self._clean(payload["Actividad / punto de control"]),
                    "frequency": self._clean(payload["Frecuencia"]),
                    "evidence_minimum": evidence_minimum,
                    "information_classification": classification,
                    "raw_information_classification": raw_classification,
                    "supervision_control": self._clean(payload["Control de supervisión"]),
                    "source_status": self._clean(payload["Estado"]),
                    "source_evidence_link": self._clean(payload["Enlace de evidencia"]),
                    "observations": self._clean(payload["Observaciones"]),
                    "lifecycle_status": ResponsibilityActivity.LifecycleStatus.DRAFT,
                    "origin_requirement": origin_requirement,
                    "source_row_number": row_number,
                    "source_payload": payload,
                },
            )
            self.counters["activities_created" if created else "activities_updated"] += 1
            self._sync_activity_references(activity, payload)
            self._sync_assignments(activity, payload)

    def _sync_activity_references(
        self,
        activity: ResponsibilityActivity,
        payload: dict[str, Any],
    ) -> None:
        reference_ids: set[Any] = set()
        position = 0
        for field_name, kind in self.REFERENCE_COLUMNS.items():
            for value in self._split(self._clean(payload[field_name]), semicolon=True):
                reference = self._reference(kind, value)
                link, created = ActivityReference.objects.update_or_create(
                    activity=activity,
                    reference=reference,
                    defaults={"source_label": value, "position": position},
                )
                reference_ids.add(reference.id)
                position += 1
                self.counters[
                    "activity_references_created" if created else "activity_references_updated"
                ] += 1

        indicator_value = self._clean(payload["KPI asociado"])
        indicator_codes = re.findall(r"\b(?:KPI|D)-\d+\b", indicator_value, flags=re.IGNORECASE)
        if indicator_codes:
            for indicator_code in indicator_codes:
                canonical_code = indicator_code.upper()
                reference = self._reference(
                    GovernanceReference.Kind.INDICATOR,
                    canonical_code,
                    code=canonical_code,
                )
                _, created = ActivityReference.objects.update_or_create(
                    activity=activity,
                    reference=reference,
                    defaults={"source_label": indicator_value, "position": position},
                )
                reference_ids.add(reference.id)
                position += 1
                self.counters[
                    "activity_references_created" if created else "activity_references_updated"
                ] += 1
        elif indicator_value:
            reference = self._reference(GovernanceReference.Kind.CONTROL, indicator_value)
            _, created = ActivityReference.objects.update_or_create(
                activity=activity,
                reference=reference,
                defaults={"source_label": indicator_value, "position": position},
            )
            reference_ids.add(reference.id)
            self.counters[
                "activity_references_created" if created else "activity_references_updated"
            ] += 1

        stale_links = activity.references.exclude(reference_id__in=reference_ids)
        deleted, _ = stale_links.delete()
        self.counters["activity_references_deleted"] += deleted

    def _sync_assignments(
        self,
        activity: ResponsibilityActivity,
        payload: dict[str, Any],
    ) -> None:
        role_fields = (
            (
                ResponsibilityAssignment.Role.RESPONSIBLE,
                "Responsable titular (R)",
                True,
                True,
            ),
            (
                ResponsibilityAssignment.Role.CONSULTED,
                "Apoyos / consultados",
                True,
                False,
            ),
            (
                ResponsibilityAssignment.Role.ACCOUNTABLE,
                "Aprueba / responde (A)",
                True,
                True,
            ),
        )
        assignment_ids: set[Any] = set()
        for role, field_name, split_semicolon, split_slash in role_fields:
            labels = self._split(
                self._clean(payload[field_name]),
                semicolon=split_semicolon,
                slash=split_slash,
            )
            for position, label in enumerate(labels):
                actor = self._resolve_actor(label)
                assignment, created = ResponsibilityAssignment.objects.update_or_create(
                    activity=activity,
                    actor=actor,
                    role=role,
                    effective_year=self.effective_year,
                    defaults={
                        "source_label": label,
                        "position": position,
                        "is_primary": role == ResponsibilityAssignment.Role.RESPONSIBLE,
                        "status": ResponsibilityAssignment.Status.DRAFT,
                    },
                )
                assignment_ids.add(assignment.id)
                self.counters["assignments_created" if created else "assignments_updated"] += 1

        stale_assignments = activity.assignments.filter(effective_year=self.effective_year).exclude(
            id__in=assignment_ids
        )
        deleted, _ = stale_assignments.delete()
        self.counters["assignments_deleted"] += deleted

    def _validate_auxiliary_coverage(self) -> None:
        main_codes = {
            self._clean(payload["Código"]) for _, payload in self.rows["Matriz Responsabilidades"]
        }
        for sheet_name, field_name in (
            ("Obligaciones Contratistas", "ID"),
            ("Funciones Planta", "ID"),
        ):
            for row_number, payload in self.rows[sheet_name]:
                code = self._clean(payload[field_name])
                if code not in main_codes:
                    self._issue(
                        severity=MatrixImportIssue.Severity.ERROR,
                        issue_code="auxiliary_record_missing_from_matrix",
                        sheet_name=sheet_name,
                        row_number=row_number,
                        record_code=code,
                        field_name=field_name,
                        message="El registro auxiliar no existe en la matriz principal.",
                        raw_value=code,
                    )

    def _ensure_known_actor(self, raw_label: str) -> Actor:
        canonical_name = self._canonical_actor_name(raw_label)
        normalized_name = normalize_key(canonical_name)
        if "cobertura temporal" in normalize_key(raw_label):
            kind = Actor.Kind.VACANT_POSITION
            relationship = Actor.Relationship.UNASSIGNED
        elif normalized_name in self.contractor_names:
            kind = Actor.Kind.PERSON
            relationship = Actor.Relationship.CONTRACTOR
        elif normalized_name in self.head_names:
            kind = Actor.Kind.PERSON
            relationship = Actor.Relationship.HEAD
        elif normalized_name in self.plant_names:
            kind = Actor.Kind.PERSON
            relationship = Actor.Relationship.STAFF
        else:
            kind = Actor.Kind.ORGANIZATIONAL
            relationship = Actor.Relationship.OTHER

        actor, created = Actor.objects.update_or_create(
            kind=kind,
            normalized_name=normalized_name,
            defaults={
                "name": canonical_name,
                "display_label": raw_label,
                "relationship": relationship,
                "is_active": True,
            },
        )
        self.counters["actors_created" if created else "actors_updated"] += 1
        self._upsert_alias(actor, canonical_name)
        self._upsert_alias(actor, raw_label)
        return actor

    def _resolve_actor(self, raw_label: str) -> Actor:
        normalized_label = normalize_key(raw_label)
        for alias, actor in self.alias_cache:
            if normalized_label == alias or normalized_label.startswith(f"{alias} "):
                self._upsert_alias(actor, raw_label)
                return actor

        canonical_name = self._canonical_actor_name(raw_label)
        normalized_name = normalize_key(canonical_name)
        actor, created = Actor.objects.update_or_create(
            kind=Actor.Kind.ORGANIZATIONAL,
            normalized_name=normalized_name,
            defaults={
                "name": canonical_name,
                "display_label": raw_label,
                "relationship": Actor.Relationship.OTHER,
                "is_active": True,
            },
        )
        self.counters[
            "organizational_actors_created" if created else "organizational_actors_updated"
        ] += 1
        self._upsert_alias(actor, raw_label)
        self.alias_cache.append((normalize_key(raw_label), actor))
        self.alias_cache.sort(key=lambda item: len(item[0]), reverse=True)
        return actor

    def _upsert_alias(self, actor: Actor, label: str) -> None:
        normalized_label = normalize_key(label)
        existing = ActorAlias.objects.filter(normalized_label=normalized_label).first()
        if existing and existing.actor_id != actor.id:
            self._issue(
                issue_code="actor_alias_conflict",
                sheet_name="Equipo",
                message="Un alias ya pertenece a otro actor y no fue reasignado.",
                raw_value=label,
            )
            return
        _, created = ActorAlias.objects.update_or_create(
            normalized_label=normalized_label,
            defaults={"actor": actor, "label": label},
        )
        self.counters["actor_aliases_created" if created else "actor_aliases_updated"] += 1

    def _refresh_alias_cache(self) -> None:
        self.alias_cache = [
            (alias.normalized_label, alias.actor)
            for alias in ActorAlias.objects.select_related("actor")
        ]
        self.alias_cache.sort(key=lambda item: len(item[0]), reverse=True)

    def _upsert_document(self, *, kind: str, path: str, reference_code: str) -> SourceDocument:
        source_fingerprint = fingerprint(path)
        title = Path(path.replace("\\", "/")).name or reference_code or "Fuente sin título"
        document, created = SourceDocument.objects.update_or_create(
            source_fingerprint=source_fingerprint,
            defaults={
                "kind": kind,
                "title": title,
                "reference_code": reference_code,
                "source_path": path,
                "source_year": self.effective_year,
            },
        )
        self.counters["source_documents_created" if created else "source_documents_updated"] += 1
        return document

    def _reference(self, kind: str, name: str, *, code: str = "") -> GovernanceReference:
        value = self._clean(name)
        if not value:
            raise MatrixValidationError(f"No se puede crear una referencia vacía de tipo {kind}.")
        reference, created = GovernanceReference.objects.update_or_create(
            kind=kind,
            fingerprint=fingerprint(value),
            defaults={"name": value, "code": code, "is_active": True},
        )
        self.counters[
            "governance_references_created" if created else "governance_references_updated"
        ] += 1
        return reference

    def _persist_issues(self, run: MatrixImportRun) -> None:
        MatrixImportIssue.objects.bulk_create(
            [
                MatrixImportIssue(
                    run=run,
                    severity=issue.severity,
                    issue_code=issue.issue_code,
                    sheet_name=issue.sheet_name,
                    row_number=issue.row_number,
                    record_code=issue.record_code,
                    field_name=issue.field_name,
                    message=issue.message,
                    raw_value=issue.raw_value,
                )
                for issue in self.issues
            ]
        )
        self.counters["issues"] = len(self.issues)
        self.counters["warnings"] = sum(
            issue.severity == MatrixImportIssue.Severity.WARNING for issue in self.issues
        )
        self.counters["errors"] = sum(
            issue.severity == MatrixImportIssue.Severity.ERROR for issue in self.issues
        )

    def _issue(
        self,
        *,
        issue_code: str,
        sheet_name: str,
        message: str,
        severity: str = MatrixImportIssue.Severity.WARNING,
        row_number: int | None = None,
        record_code: str = "",
        field_name: str = "",
        raw_value: str = "",
    ) -> None:
        self.issues.append(
            ImportIssue(
                severity=severity,
                issue_code=issue_code,
                sheet_name=sheet_name,
                row_number=row_number,
                record_code=record_code,
                field_name=field_name,
                message=message,
                raw_value=raw_value,
            )
        )

    def _classify_information(self, raw_value: str) -> str:
        normalized = normalize_key(raw_value)
        has_internal = normalized.startswith("interna") or normalized.startswith("interno")
        has_restricted = "restring" in normalized
        has_public = normalized.startswith("public")
        if has_public and has_restricted:
            return ResponsibilityActivity.InformationClassification.MIXED
        if has_internal and has_restricted:
            return ResponsibilityActivity.InformationClassification.MIXED
        if has_restricted:
            return ResponsibilityActivity.InformationClassification.RESTRICTED
        if has_public:
            return ResponsibilityActivity.InformationClassification.PUBLIC
        if has_internal:
            return ResponsibilityActivity.InformationClassification.INTERNAL
        return ResponsibilityActivity.InformationClassification.UNCLASSIFIED

    @staticmethod
    def _canonical_actor_name(raw_label: object) -> str:
        label = ResponsibilityMatrixImporter._clean(raw_label)
        normalized = normalize_key(label)
        if "cobertura temporal" in normalized:
            return label
        left, separator, right = label.partition(" - ")
        if separator and (
            "jefe de oficina" in normalize_key(right)
            or "tecnico administrativo" in normalize_key(right)
        ):
            return left.strip()
        return label

    @staticmethod
    def _split(value: str, *, semicolon: bool = False, slash: bool = False) -> list[str]:
        separators: list[str] = []
        if semicolon:
            separators.append(";")
        if slash:
            separators.append("/")
        if not separators:
            return [value] if value else []
        pattern = "|".join(re.escape(separator) for separator in separators)
        return [part.strip() for part in re.split(pattern, value) if part.strip()]

    @staticmethod
    def _clean(value: object) -> str:
        return " ".join(str(value).split()) if value is not None else ""

    @staticmethod
    def _json_safe(value: object) -> Any:
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        return value

    @staticmethod
    def _positive_int(value: object) -> int | None:
        if value in (None, ""):
            return None
        number = int(value)
        return number if number > 0 else None

    def _sha256(self) -> str:
        digest = hashlib.sha256()
        with self.source_path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest().upper()

    def _summary(self) -> str:
        mode = "simulación" if self.dry_run else "importación confirmada"
        return (
            f"{mode}: {self.counters['source_activity_rows']} actividades, "
            f"{self.counters['source_contract_rows']} obligaciones contractuales, "
            f"{self.counters['source_staff_function_rows']} funciones de planta y "
            f"{len(self.issues)} incidencias."
        )
