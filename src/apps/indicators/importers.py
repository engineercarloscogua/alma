from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils.text import slugify
from openpyxl import load_workbook

from apps.core.text import normalize_key
from apps.organization.models import Actor, ActorAlias

from .models import (
    Indicator,
    IndicatorImportRun,
    IndicatorVersion,
    ManagementDimension,
)


class IndicatorCatalogValidationError(ValueError):
    pass


@dataclass(frozen=True)
class ImportIssue:
    code: str
    message: str
    row: int | None = None
    indicator_code: str = ""


@dataclass
class IndicatorImportReport:
    source_path: str
    source_sha256: str
    effective_year: int
    committed: bool
    counters: dict[str, int] = field(default_factory=dict)
    issues: list[ImportIssue] = field(default_factory=list)

    def as_json(self) -> str:
        payload = asdict(self)
        payload["issues"] = [asdict(issue) for issue in self.issues]
        return json.dumps(payload, ensure_ascii=False, indent=2)


class IndicatorCatalogImporter:
    CATALOG_SHEET = "Estándar Indicadores"
    PARAMETERS_SHEET = "Parámetros Indicadores"
    HEADER_ROW = 3
    REQUIRED_HEADERS = {
        "Código",
        "Dimensión",
        "Macroproceso",
        "Indicador",
        "Nivel",
        "Responsable",
        "Numerador",
        "Denominador",
        "Fórmula estandarizada",
        "Unidad",
        "Factor",
        "Sentido",
        "Frecuencia",
    }
    LEVELS = {
        "estrategico": Indicator.Level.STRATEGIC,
        "operativo": Indicator.Level.OPERATIONAL,
        "diagnostico": Indicator.Level.DIAGNOSTIC,
    }
    DIRECTIONS = {
        "mayor o igual": IndicatorVersion.Direction.HIGHER,
        "menor o igual": IndicatorVersion.Direction.LOWER,
        "no aumentar": IndicatorVersion.Direction.NO_INCREASE,
        "informativo": IndicatorVersion.Direction.INFORMATIVE,
    }

    def __init__(
        self,
        source: Path | str,
        *,
        effective_year: int,
        dry_run: bool = True,
        created_by=None,
    ):
        self.source = Path(source).resolve()
        self.effective_year = effective_year
        self.dry_run = dry_run
        self.created_by = created_by
        self.issues: list[ImportIssue] = []
        self.counters = {
            "dimensions_created": 0,
            "dimensions_updated": 0,
            "indicators_created": 0,
            "indicators_updated": 0,
            "versions_created": 0,
            "versions_unchanged": 0,
            "responsibles_linked": 0,
            "responsibles_unresolved": 0,
            "strategic": 0,
            "operational": 0,
            "diagnostic": 0,
        }

    def execute(self) -> IndicatorImportReport:
        if not self.source.is_file():
            raise IndicatorCatalogValidationError(
                f"No existe el archivo de indicadores: {self.source}"
            )
        source_sha256 = self._sha256()
        workbook = load_workbook(self.source, read_only=True, data_only=True)
        try:
            rows, dimension_weights = self._read_workbook(workbook)
        finally:
            workbook.close()

        with transaction.atomic():
            self._import_dimensions(rows, dimension_weights)
            self._import_indicators(rows)
            if self.dry_run:
                transaction.set_rollback(True)
            else:
                IndicatorImportRun.objects.create(
                    source_name=self.source.name,
                    source_path=str(self.source),
                    source_sha256=source_sha256,
                    effective_year=self.effective_year,
                    dry_run=False,
                    status=IndicatorImportRun.Status.SUCCESS,
                    counters=self.counters,
                    summary=(
                        "Catálogo importado con versionamiento. Las nuevas definiciones "
                        "permanecen en borrador hasta su aprobación."
                    ),
                )
        return IndicatorImportReport(
            source_path=str(self.source),
            source_sha256=source_sha256,
            effective_year=self.effective_year,
            committed=not self.dry_run,
            counters=dict(self.counters),
            issues=list(self.issues),
        )

    def _sha256(self) -> str:
        digest = hashlib.sha256()
        with self.source.open("rb") as source_file:
            for chunk in iter(lambda: source_file.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def _read_workbook(self, workbook) -> tuple[list[dict[str, Any]], dict[str, Decimal]]:
        if self.CATALOG_SHEET not in workbook.sheetnames:
            raise IndicatorCatalogValidationError(
                f"Falta la hoja obligatoria «{self.CATALOG_SHEET}»."
            )
        worksheet = workbook[self.CATALOG_SHEET]
        headers = [
            str(cell.value).strip() if cell.value is not None else ""
            for cell in worksheet[self.HEADER_ROW]
        ]
        missing = self.REQUIRED_HEADERS.difference(headers)
        if missing:
            raise IndicatorCatalogValidationError(
                "Faltan columnas obligatorias: " + ", ".join(sorted(missing))
            )
        rows = []
        for row_number, values in enumerate(
            worksheet.iter_rows(min_row=self.HEADER_ROW + 1, values_only=True),
            start=self.HEADER_ROW + 1,
        ):
            row = dict(zip(headers, values, strict=False))
            if not self._text(row.get("Código")):
                continue
            row["_row_number"] = row_number
            self._validate_row(row)
            rows.append(row)
        if not rows:
            raise IndicatorCatalogValidationError("El catálogo no contiene indicadores.")

        dimension_weights = {}
        if self.PARAMETERS_SHEET in workbook.sheetnames:
            parameters = workbook[self.PARAMETERS_SHEET]
            for values in parameters.iter_rows(values_only=True):
                name = self._text(values[0] if values else None)
                if not name or len(values) < 2:
                    continue
                try:
                    weight = self._decimal(values[1], allow_none=True)
                except IndicatorCatalogValidationError:
                    continue
                if weight is not None and Decimal("0") < weight <= Decimal("1"):
                    dimension_weights[normalize_key(name)] = weight
        return rows, dimension_weights

    def _validate_row(self, row: dict[str, Any]) -> None:
        row_number = row["_row_number"]
        code = self._text(row.get("Código"))
        level = normalize_key(self._text(row.get("Nivel")))
        direction = normalize_key(self._text(row.get("Sentido")))
        if level not in self.LEVELS:
            raise IndicatorCatalogValidationError(
                f"Nivel no admitido en {self.CATALOG_SHEET}:{row_number} ({code})."
            )
        if direction not in self.DIRECTIONS:
            raise IndicatorCatalogValidationError(
                f"Sentido no admitido en {self.CATALOG_SHEET}:{row_number} ({code})."
            )
        for header in (
            "Dimensión",
            "Indicador",
            "Numerador",
            "Denominador",
            "Fórmula estandarizada",
            "Unidad",
            "Frecuencia",
        ):
            if not self._text(row.get(header)):
                raise IndicatorCatalogValidationError(
                    f"El campo «{header}» está vacío en la fila {row_number} ({code})."
                )
        factor = self._decimal(row.get("Factor"))
        if factor <= 0:
            raise IndicatorCatalogValidationError(
                f"El factor debe ser positivo en la fila {row_number} ({code})."
            )
        if direction in {"mayor o igual", "menor o igual"}:
            if self._decimal(row.get("Meta provisional"), allow_none=True) is None:
                raise IndicatorCatalogValidationError(
                    f"Falta la meta provisional en la fila {row_number} ({code})."
                )
            if self._decimal(row.get("Límite amarillo"), allow_none=True) is None:
                raise IndicatorCatalogValidationError(
                    f"Falta el límite amarillo en la fila {row_number} ({code})."
                )

    def _import_dimensions(
        self,
        rows: list[dict[str, Any]],
        dimension_weights: dict[str, Decimal],
    ) -> None:
        names = list(dict.fromkeys(self._text(row["Dimensión"]) for row in rows))
        for position, name in enumerate(names, start=1):
            weight = dimension_weights.get(normalize_key(name), Decimal("0.200000"))
            dimension = ManagementDimension.objects.filter(code=slugify(name)).first()
            if dimension is None:
                dimension = ManagementDimension.objects.filter(name=name).first()
            created = dimension is None
            if created:
                dimension = ManagementDimension.objects.create(
                    code=slugify(name),
                    name=name,
                    weight=weight,
                    position=position,
                )
            if created:
                self.counters["dimensions_created"] += 1
                continue
            changed = False
            for field_name, value in (
                ("name", name),
                ("weight", weight),
                ("position", position),
                ("is_active", True),
            ):
                if getattr(dimension, field_name) != value:
                    setattr(dimension, field_name, value)
                    changed = True
            if changed:
                dimension.full_clean()
                dimension.save()
                self.counters["dimensions_updated"] += 1

    def _import_indicators(self, rows: list[dict[str, Any]]) -> None:
        for row in rows:
            code = self._text(row["Código"])
            level = self.LEVELS[normalize_key(self._text(row["Nivel"]))]
            counter_key = {
                Indicator.Level.STRATEGIC: "strategic",
                Indicator.Level.OPERATIONAL: "operational",
                Indicator.Level.DIAGNOSTIC: "diagnostic",
            }[level]
            self.counters[counter_key] += 1
            dimension = ManagementDimension.objects.get(name=self._text(row["Dimensión"]))
            actor = self._resolve_actor(self._text(row.get("Responsable")))
            if actor:
                self.counters["responsibles_linked"] += 1
            else:
                self.counters["responsibles_unresolved"] += 1
                self.issues.append(
                    ImportIssue(
                        code="RESPONSIBLE_UNRESOLVED",
                        row=row["_row_number"],
                        indicator_code=code,
                        message=(
                            "El responsable quedó como texto de fuente; debe vincularse "
                            "a un actor antes de activar la definición."
                        ),
                    )
                )
            defaults = {
                "name": self._text(row["Indicador"]),
                "dimension": dimension,
                "level": level,
                "macroprocess_name": self._text(row.get("Macroproceso")),
                "technical_type": self._text(row.get("Tipo técnico")),
                "executive_block": self._text(row.get("Bloque ejecutivo")),
                "responsible_actor": actor,
                "responsible_source_text": self._text(row.get("Responsable")),
                "support_source_text": self._text(row.get("Apoyos / fuente transversal")),
                "is_active": True,
            }
            indicator, created = Indicator.objects.get_or_create(code=code, defaults=defaults)
            if created:
                self.counters["indicators_created"] += 1
            else:
                changed = False
                for field_name, value in defaults.items():
                    if getattr(indicator, field_name) != value:
                        setattr(indicator, field_name, value)
                        changed = True
                if changed:
                    indicator.full_clean()
                    indicator.save()
                    self.counters["indicators_updated"] += 1
            self._import_version(indicator, row)

    def _import_version(self, indicator: Indicator, row: dict[str, Any]) -> None:
        payload = {
            "formula_type": IndicatorVersion.FormulaType.RATIO,
            "numerator_label": self._text(row["Numerador"]),
            "denominator_label": self._text(row["Denominador"]),
            "formula_description": self._text(row["Fórmula estandarizada"]),
            "unit": self._text(row["Unidad"]),
            "factor": self._decimal(row["Factor"]),
            "direction": self.DIRECTIONS[normalize_key(self._text(row["Sentido"]))],
            "target": self._decimal(row.get("Meta provisional"), allow_none=True),
            "warning_limit": self._decimal(row.get("Límite amarillo"), allow_none=True),
            "tolerance": Decimal("0.100000"),
            "frequency": self._text(row["Frecuencia"]),
            "weight": Decimal("1"),
            "affects_general": indicator.level == Indicator.Level.STRATEGIC,
            "evidence_source": self._text(row.get("Fuente / evidencia")),
            "validity_rule": self._text(row.get("Regla de validez del dato")),
            "control_code": self._text(row.get("Control asociado")),
            "non_redundancy_rule": self._text(row.get("Tratamiento de no redundancia")),
            "target_status": self._text(row.get("Estado de la meta")),
        }
        fingerprint_payload = {
            key: str(value) if isinstance(value, Decimal) else value
            for key, value in payload.items()
        }
        fingerprint = hashlib.sha256(
            json.dumps(
                fingerprint_payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        existing = indicator.versions.filter(
            effective_year=self.effective_year,
            source_fingerprint=fingerprint,
        ).first()
        if existing:
            self.counters["versions_unchanged"] += 1
            return
        latest_version = (
            indicator.versions.filter(effective_year=self.effective_year).aggregate(
                maximum=Max("version")
            )["maximum"]
            or 0
        )
        version = IndicatorVersion(
            indicator=indicator,
            effective_year=self.effective_year,
            version=latest_version + 1,
            status=IndicatorVersion.Status.DRAFT,
            source_fingerprint=fingerprint,
            created_by=self.created_by,
            **payload,
        )
        try:
            version.full_clean()
        except ValidationError as exc:
            raise IndicatorCatalogValidationError(
                f"Definición inválida para {indicator.code}: {exc}"
            ) from exc
        version.save()
        self.counters["versions_created"] += 1

    def _resolve_actor(self, label: str) -> Actor | None:
        if not label:
            return None
        normalized = normalize_key(label)
        alias = (
            ActorAlias.objects.select_related("actor")
            .filter(
                normalized_label=normalized,
                actor__is_active=True,
            )
            .first()
        )
        if alias:
            return alias.actor
        exact = Actor.objects.filter(
            normalized_name=normalized,
            is_active=True,
        ).first()
        if exact:
            return exact
        candidates = [
            actor
            for actor in Actor.objects.filter(is_active=True)
            if normalized.startswith(actor.normalized_name)
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda actor: len(actor.normalized_name), reverse=True)
        longest = len(candidates[0].normalized_name)
        finalists = [actor for actor in candidates if len(actor.normalized_name) == longest]
        return finalists[0] if len(finalists) == 1 else None

    @staticmethod
    def _text(value: Any) -> str:
        return str(value).strip() if value is not None else ""

    @staticmethod
    def _decimal(value: Any, *, allow_none: bool = False) -> Decimal | None:
        if value is None or str(value).strip() == "":
            if allow_none:
                return None
            raise IndicatorCatalogValidationError("Se esperaba un valor numérico.")
        try:
            parsed = Decimal(str(value))
            if parsed.as_tuple().exponent < -8:
                return parsed.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
            return parsed
        except (InvalidOperation, ValueError) as exc:
            raise IndicatorCatalogValidationError(f"El valor «{value}» no es numérico.") from exc
